"""Apply disaster effects through engine-owned world interfaces."""

from engine.disasters.state import OverlayState


class DisasterEffectApplier:
    def __init__(self, registries, occupant_effect_handler=None):
        self.registries = registries
        self.occupant_effect_handler = occupant_effect_handler

    def apply(self, disaster_id, definition, world, coordinates, turn):
        grouped = {}
        for entry in definition.entries:
            parts = entry.tag.split(".")
            if len(parts) == 4 and parts[:2] == ["disaster", "effect"]:
                grouped.setdefault(parts[2], {})[parts[3]] = entry.value
        results = []
        for index in sorted(grouped, key=int):
            fields = grouped[index]
            effect_type = fields.get("type", "").strip()
            if effect_type == "tile_overlay":
                overlay_id = fields.get("overlay", "")
                overlay_key = overlay_id.rsplit(".", 1)[-1]
                overlay = self.registries.resolve_definition(overlay_id)
                if self.registries.get_definition_id("overlays", overlay_key) != overlay_id or overlay is None:
                    raise ValueError(f"Disaster {disaster_id} references an unavailable overlay: {overlay_id}")
                duration = int(fields.get("duration_turns", "0"))
                if duration < 0:
                    raise ValueError(f"Disaster {disaster_id} has a negative overlay duration")
                expiry = turn + duration if duration else None
                source_id = definition.get("object.id", f"definition.disaster.{disaster_id}")
                stack_policy = fields.get("stack_policy", "refresh").strip().lower()
                if stack_policy not in {"refresh", "stack", "ignore"}:
                    raise ValueError(f"Disaster {disaster_id} has invalid overlay stack policy {stack_policy!r}")
                for coordinate in coordinates:
                    tile = world.tiles[coordinate]
                    existing = next((item for item in tile.overlays if item.overlay_id == overlay_id), None)
                    if existing and stack_policy == "ignore":
                        continue
                    if existing and stack_policy == "refresh":
                        existing.source_disaster = source_id
                        existing.started_turn = turn
                        existing.expires_turn = expiry
                    else:
                        tile.overlays.append(OverlayState(overlay_id, source_id, turn, expiry))
                results.append({"type": effect_type, "overlay": overlay_id,
                                "tile_count": len(coordinates), "duration_turns": duration})
            elif effect_type == "occupant_damage":
                amount = float(fields.get("amount", "0"))
                damage_type = fields.get("damage_type", "environmental")
                if amount < 0 or amount == float("inf") or amount != amount:
                    raise ValueError(f"Disaster {disaster_id} has negative occupant damage")
                targeted = applied = deferred = 0
                for coordinate in coordinates:
                    for occupant in world.occupants_at(coordinate):
                        targeted += 1
                        payload = {"amount": amount, "damage_type": damage_type,
                                   "source_disaster": definition.get("object.id", f"definition.disaster.{disaster_id}"), "turn": turn,
                                   "coordinate": coordinate}
                        if self.occupant_effect_handler:
                            self.occupant_effect_handler(occupant, payload)
                            applied += 1
                        else:
                            world.pending_occupant_effects.append(payload)
                            deferred += 1
                results.append({"type": effect_type, "amount": amount,
                                "damage_type": damage_type, "occupants": targeted,
                                "applied": applied, "deferred": deferred})
            else:
                raise ValueError(f"Unsupported disaster effect type: {effect_type!r}")
        return results
