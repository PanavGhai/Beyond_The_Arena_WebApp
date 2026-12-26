"""Validate disaster data against registered arenas, tiles and overlays."""

import re
import math

from engine.disasters.patterns import AreaPatternResolver


class DisasterDataValidator:
    SUPPORTED_EFFECTS = {"tile_overlay", "occupant_damage"}

    def __init__(self, registries):
        self.registries = registries
        self.patterns = AreaPatternResolver(registries)

    def validate(self):
        errors = []
        for family in ("disasters", "area_patterns", "overlays"):
            for name, definition_id in self.registries.get_registered_entries(family).items():
                definition = self.registries.resolve_definition(definition_id)
                if definition is None:
                    errors.append(f"{family}:{name} references missing definition {definition_id}")
                    continue
                expected_type = {"disasters": "disaster", "area_patterns": "area_pattern",
                                 "overlays": "map_overlay"}[family]
                if definition.get("object.type") != expected_type:
                    errors.append(f"{family}:{name} definition must have object.type {expected_type}")
                if definition.get("object.id") != definition_id:
                    errors.append(f"{family}:{name} definition ID does not match registry reference")
                if family == "overlays":
                    try:
                        int(definition.get("overlay.z_index", "1"))
                    except ValueError:
                        errors.append(f"Overlay {name} z-index must be an integer")
        for pattern_id in self.registries.get_registered_entries("area_patterns"):
            try:
                self.patterns.offsets(pattern_id)
            except (ValueError, TypeError) as error:
                errors.append(str(error))
        for disaster_id in self.registries.get_registered_entries("disasters"):
            definition = self.registries.get_definition("disasters", disaster_id)
            if definition is None:
                continue
            pattern_ref = definition.get("disaster.area_pattern", "")
            if self.registries.get_definition_id("area_patterns", pattern_ref.rsplit(".", 1)[-1]) != pattern_ref:
                errors.append(f"Disaster {disaster_id} references missing area pattern {pattern_ref}")
            for tile_id in definition.get_all("disaster.origin.tile_id"):
                if not self.registries.contains("tiles", tile_id):
                    errors.append(f"Disaster {disaster_id} requires unregistered origin tile {tile_id}")
            for entry in definition.entries:
                if entry.tag.startswith("disaster.origin.tile_property."):
                    property_name = entry.tag.removeprefix("disaster.origin.tile_property.")
                    if not property_name:
                        errors.append(f"Disaster {disaster_id} has an empty tile-property requirement")
            errors.extend(self._validate_effects(disaster_id, definition))
        for arena_id in self.registries.get_registered_entries("arenas"):
            arena = self.registries.get_definition("arenas", arena_id)
            if arena is None:
                continue
            try:
                chance = float(arena.get("arena.disaster.chance", ""))
                if not math.isfinite(chance) or not 0 <= chance <= 1:
                    errors.append(f"Arena {arena_id} disaster chance must be between 0 and 1")
            except ValueError:
                errors.append(f"Arena {arena_id} must define numeric arena.disaster.chance in [0,1]")
            seen = set()
            for reference in arena.get_all("arena.disaster"):
                disaster_id = reference.rsplit(".", 1)[-1]
                if disaster_id in seen:
                    errors.append(f"Arena {arena_id} repeats disaster {disaster_id}")
                seen.add(disaster_id)
                if self.registries.get_definition_id("disasters", disaster_id) != reference:
                    errors.append(f"Arena {arena_id} references unregistered disaster {reference}")
                    continue
                try:
                    weight = float(arena.get(f"arena.disaster.{disaster_id}.weight", ""))
                    if not math.isfinite(weight) or weight < 0:
                        errors.append(f"Arena {arena_id} has negative weight for {disaster_id}")
                except ValueError:
                    errors.append(f"Arena {arena_id} must define numeric weight for {disaster_id}")
                for tile_id in arena.get_all(f"arena.disaster.{disaster_id}.origin.tile_id"):
                    if not self.registries.contains("tiles", tile_id):
                        errors.append(f"Arena {arena_id} overrides {disaster_id} with unknown tile {tile_id}")
        return errors

    def _validate_effects(self, disaster_id, definition):
        errors = []
        effects = {}
        for entry in definition.entries:
            match = re.fullmatch(r"disaster\.effect\.(\d+)\.(.+)", entry.tag)
            if match:
                effects.setdefault(match.group(1), {})[match.group(2)] = entry.value
        for index, fields in effects.items():
            effect_type = fields.get("type", "")
            if effect_type not in self.SUPPORTED_EFFECTS:
                errors.append(f"Disaster {disaster_id} effect {index} has unsupported type {effect_type!r}")
                continue
            if effect_type == "tile_overlay":
                overlay_id = fields.get("overlay", "")
                overlay_key = overlay_id.rsplit(".", 1)[-1]
                if self.registries.get_definition_id("overlays", overlay_key) != overlay_id:
                    errors.append(f"Disaster {disaster_id} effect {index} references unknown overlay {overlay_id}")
                try:
                    if int(fields.get("duration_turns", "0")) < 0:
                        errors.append(f"Disaster {disaster_id} effect {index} has negative duration")
                except ValueError:
                    errors.append(f"Disaster {disaster_id} effect {index} duration must be an integer")
                if fields.get("stack_policy", "refresh").lower() not in {"refresh", "stack", "ignore"}:
                    errors.append(f"Disaster {disaster_id} effect {index} has invalid stack policy")
            elif effect_type == "occupant_damage":
                try:
                    amount = float(fields.get("amount", ""))
                    if not math.isfinite(amount) or amount < 0:
                        errors.append(f"Disaster {disaster_id} effect {index} has negative damage")
                except ValueError:
                    errors.append(f"Disaster {disaster_id} effect {index} damage amount must be numeric")
        return errors
