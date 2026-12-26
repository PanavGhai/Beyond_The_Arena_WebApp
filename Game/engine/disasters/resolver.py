"""Map-scoped, deterministic disaster selection and resolution."""

from dataclasses import dataclass, field
import random
import math
from pathlib import Path

from engine.disasters.effects import DisasterEffectApplier
from engine.disasters.history import DisasterHistoryStore
from engine.disasters.patterns import AreaPatternResolver
from engine.disasters.state import MapStateStore
from engine.parsing.tag_parser import parse_file
from engine.registries.registry_manager import RegistryManager


@dataclass
class DisasterResult:
    occurred: bool
    turn: int
    disaster_id: str | None = None
    origin: tuple[int, int] | None = None
    affected_coordinates: list[tuple[int, int]] = field(default_factory=list)
    effects: list[dict] = field(default_factory=list)
    reason: str = ""


class DisasterResolver:
    """Resolve one map disaster roll per caller-supplied simulation turn."""

    def __init__(self, project_root, rng=None, *, save_directory=None,
                 occupant_effect_handler=None, registry_manager=None):
        self.project_root = project_root
        self.registries = registry_manager or RegistryManager(project_root)
        self.config = parse_file(Path(project_root) / "data" / "config" / "disasters.txt")
        self.rng = rng or random.Random()
        self.patterns = AreaPatternResolver(self.registries)
        self.effects = DisasterEffectApplier(self.registries, occupant_effect_handler)
        self.map_state_store = MapStateStore(Path(save_directory) / "world" / "map_state.txt") if save_directory else None
        self.history_store = DisasterHistoryStore(Path(save_directory) / "history" / "disasters.txt") if save_directory else None

    def resolve_turn(self, world, turn):
        arena = self.registries.get_definition("arenas", world.map_id)
        if arena is None:
            raise ValueError(f"Unregistered arena: {world.map_id}")
        expected_rows = int(arena.get("arena.dimensions.height", arena.get("arena.generation.rows", "15")))
        expected_columns = int(arena.get("arena.dimensions.width", arena.get("arena.generation.columns", "15")))
        if (world.rows, world.columns) != (expected_rows, expected_columns):
            raise ValueError(f"World bounds for {world.map_id} do not match its arena definition")
        if any(not (1 <= row <= world.rows and 1 <= column <= world.columns)
               for row, column in world.tiles):
            raise ValueError("World state contains tiles outside its map bounds")
        chance = self._number(
            arena.get("arena.disaster.chance", self.config.get("disasters.default_occurrence_chance", "0")),
            "arena.disaster.chance",
        )
        if not 0 <= chance <= 1:
            raise ValueError(f"Arena {world.map_id} disaster chance must be between 0 and 1")
        if self.rng.random() >= chance:
            self._expire_overlays(world, turn)
            self._save_state(world)
            return DisasterResult(False, turn, reason="chance_roll_failed")

        eligible = []
        for reference in arena.get_all("arena.disaster"):
            disaster_id = reference.rsplit(".", 1)[-1]
            registered = self.registries.get_definition_id("disasters", disaster_id)
            if registered != reference:
                raise ValueError(f"Arena {world.map_id} references an unregistered disaster: {reference}")
            weight = self._number(arena.get(f"arena.disaster.{disaster_id}.weight", "0"),
                                  f"arena.disaster.{disaster_id}.weight")
            enabled = arena.get(f"arena.disaster.{disaster_id}.enabled", "true").lower() in {"true", "1", "yes"}
            definition = self.registries.resolve_definition(reference)
            if definition is None or definition.get("object.type") != "disaster":
                raise ValueError(f"Invalid disaster definition: {reference}")
            if not enabled or definition.get("disaster.enabled", "true").lower() not in {"true", "1", "yes"} or weight <= 0:
                continue
            origins = self._eligible_origins(world, arena, disaster_id, definition)
            if origins:
                eligible.append({"id": disaster_id, "definition": definition,
                                 "weight": weight, "origins": origins})

        if not eligible:
            self._expire_overlays(world, turn)
            self._save_state(world)
            return DisasterResult(False, turn, reason="no_eligible_disasters")

        selected = self.rng.choices(eligible, weights=[item["weight"] for item in eligible], k=1)[0]
        origin = self.rng.choice(selected["origins"])
        pattern_ref = selected["definition"].get("disaster.area_pattern", "")
        pattern_id = pattern_ref.rsplit(".", 1)[-1]
        if self.registries.get_definition_id("area_patterns", pattern_id) != pattern_ref:
            raise ValueError(f"Disaster {selected['id']} references an unregistered area pattern: {pattern_ref}")
        offsets = self.patterns.offsets(pattern_id, self.rng)
        affected = sorted({(origin[0] + dr, origin[1] + dc) for dr, dc in offsets
                           if 1 <= origin[0] + dr <= world.rows
                           and 1 <= origin[1] + dc <= world.columns
                           and (origin[0] + dr, origin[1] + dc) in world.tiles})
        result = DisasterResult(True, turn, selected["id"], origin, affected)
        result.effects = self.effects.apply(selected["id"], selected["definition"], world, affected, turn)
        self._expire_overlays(world, turn)
        self._save_state(world)
        if self.history_store:
            self.history_store.append(result, world.map_id)
        return result

    def _eligible_origins(self, world, arena, disaster_id, definition):
        prefix = f"arena.disaster.{disaster_id}.origin."
        generic_tiles = definition.get_all("disaster.origin.tile_id")
        map_tiles = arena.get_all(prefix + "tile_id")
        allowed_tiles = set(map_tiles or generic_tiles)
        generic_terrain = definition.get_all("disaster.origin.terrain_type")
        map_terrain = arena.get_all(prefix + "terrain_type")
        allowed_terrain = set(map_terrain or generic_terrain)
        generic_regions = definition.get_all("disaster.origin.region_type")
        map_regions = arena.get_all(prefix + "region_type")
        allowed_regions = set(map_regions or generic_regions)
        min_elevation = self._optional_number(arena, prefix + "elevation_min", definition, "disaster.origin.elevation_min")
        max_elevation = self._optional_number(arena, prefix + "elevation_max", definition, "disaster.origin.elevation_max")
        generic_properties = {}
        for entry in definition.entries:
            if entry.tag.startswith("disaster.origin.tile_property."):
                property_name = entry.tag.removeprefix("disaster.origin.tile_property.")
                generic_properties.setdefault(property_name, set()).add(entry.value)
        map_properties = {}
        for entry in arena.entries:
            if entry.tag.startswith(prefix + "tile_property."):
                property_name = entry.tag.removeprefix(prefix + "tile_property.")
                map_properties.setdefault(property_name, set()).add(entry.value)
        property_requirements = {**generic_properties, **map_properties}
        origins = []
        for coordinate, tile in world.tiles.items():
            if not (1 <= coordinate[0] <= world.rows and 1 <= coordinate[1] <= world.columns):
                continue
            if allowed_tiles and tile.tile_id not in allowed_tiles:
                continue
            if allowed_terrain and tile.terrain_type not in allowed_terrain:
                continue
            if allowed_regions and tile.region_type not in allowed_regions:
                continue
            if min_elevation is not None and tile.elevation < min_elevation:
                continue
            if max_elevation is not None and tile.elevation > max_elevation:
                continue
            if any(tile.properties.get(name) not in allowed for name, allowed in property_requirements.items()):
                continue
            origins.append(coordinate)
        return sorted(origins)

    @staticmethod
    def _optional_number(arena, map_tag, definition, definition_tag):
        value = arena.get(map_tag)
        if value is None:
            value = definition.get(definition_tag)
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{map_tag} must be numeric") from error
        if not math.isfinite(number):
            raise ValueError(f"{map_tag} must be finite")
        return number

    @staticmethod
    def _number(value, tag):
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{tag} must be numeric") from error
        if not math.isfinite(number):
            raise ValueError(f"{tag} must be finite")
        return number

    @staticmethod
    def _expire_overlays(world, turn):
        for tile in world.tiles.values():
            tile.overlays[:] = [overlay for overlay in tile.overlays if overlay.is_active(turn)]

    def _save_state(self, world):
        if self.map_state_store:
            self.map_state_store.save(world)
