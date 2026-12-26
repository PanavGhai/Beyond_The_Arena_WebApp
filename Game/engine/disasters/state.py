"""Runtime map overlay state and tag-file persistence."""

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from engine.parsing.tag_parser import parse_file


@dataclass
class OverlayState:
    overlay_id: str
    source_disaster: str
    started_turn: int
    expires_turn: int | None = None

    def is_active(self, turn):
        return self.expires_turn is None or turn < self.expires_turn


@dataclass
class WorldTile:
    row: int
    column: int
    tile_id: str
    terrain_type: str = ""
    region_type: str = ""
    elevation: int = 0
    movement_difficulty: int = 0
    properties: dict[str, str] = field(default_factory=dict)
    overlays: list[OverlayState] = field(default_factory=list)


@dataclass
class WorldState:
    map_id: str
    rows: int
    columns: int
    tiles: dict[tuple[int, int], WorldTile]
    seed: str = ""
    occupants: dict[tuple[int, int], list] = field(default_factory=dict)
    pending_occupant_effects: list[dict] = field(default_factory=list)

    @classmethod
    def from_rendered_map(cls, rendered_map, registries, overlays=None):
        tiles = {}
        overlays = overlays or {}
        for row in rendered_map.get("grid", []):
            for cell in row:
                if not cell.get("playable"):
                    continue
                coordinate = (int(cell["row"]), int(cell["column"]))
                definition = registries.get_definition("tiles", cell["terrain_tile_id"])
                tile = WorldTile(
                    *coordinate,
                    tile_id=cell["terrain_tile_id"],
                    terrain_type=definition.get("tile.terrain_type", "") if definition else "",
                    region_type=cell.get("region_type", ""),
                    elevation=int(cell.get("elevation", 0)),
                    movement_difficulty=int(cell.get("movement_difficulty", 0)),
                    properties={entry.tag.removeprefix("tile."): entry.value
                                for entry in definition.entries if entry.tag.startswith("tile.")} if definition else {},
                    overlays=list(overlays.get(coordinate, ())),
                )
                tiles[coordinate] = tile
        return cls(rendered_map["id"], rendered_map["rows"], rendered_map["columns"], tiles,
                   str(rendered_map.get("seed", "")))

    def occupants_at(self, coordinate):
        return list(self.occupants.get(coordinate, ()))


class MapStateStore:
    """Persist active tile overlays as a tag-value map-state file."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self, map_id=None, seed=None, turn=None):
        if not self.path.is_file():
            return {}
        document = parse_file(self.path)
        stored_map = document.get("map_state.map_id", "")
        if map_id and stored_map and stored_map != map_id:
            raise ValueError(f"Map-state file is for {stored_map}, not {map_id}")
        stored_seed = document.get("map_state.seed", "")
        if seed is not None and stored_seed and str(seed) != stored_seed:
            raise ValueError("Map-state file seed does not match the generated arena")
        grouped = {}
        pattern = re.compile(r"map_state\.tile\.(\d+)\.(\d+)\.overlay\.(\d+)\.(.+)")
        for entry in document.entries:
            match = pattern.fullmatch(entry.tag)
            if not match:
                continue
            row, column, index, field_name = match.groups()
            grouped.setdefault((int(row), int(column), int(index)), {})[field_name] = entry.value
        result = {}
        for (row, column, _), fields in sorted(grouped.items()):
            if not fields.get("id"):
                continue
            expires = fields.get("expires_turn", "")
            overlay = OverlayState(fields["id"], fields.get("source_disaster", ""),
                                   int(fields.get("started_turn", "0")), int(expires) if expires else None)
            if turn is not None and not overlay.is_active(turn):
                continue
            result.setdefault((row, column), []).append(overlay)
        return result

    def build_world(self, rendered_map, registries, turn=None):
        overlays = self.load(rendered_map["id"], rendered_map.get("seed"), turn)
        return WorldState.from_rendered_map(rendered_map, registries, overlays)

    def save(self, world):
        records = [
            ("object.type", "map_runtime_state"),
            ("object.id", f"instance.map_state.{world.map_id}"),
            ("object.version", "1"),
            ("map_state.map_id", world.map_id),
            ("map_state.rows", world.rows),
            ("map_state.columns", world.columns),
            ("map_state.seed", world.seed),
        ]
        for (row, column), tile in sorted(world.tiles.items()):
            if not (1 <= row <= world.rows and 1 <= column <= world.columns):
                raise ValueError(f"Cannot persist overlay outside map bounds: ({row}, {column})")
            for index, overlay in enumerate(sorted(tile.overlays, key=lambda item: (item.started_turn, item.overlay_id)), start=1):
                prefix = f"map_state.tile.{row:03d}.{column:03d}.overlay.{index:03d}"
                records.extend([
                    (f"{prefix}.id", overlay.overlay_id),
                    (f"{prefix}.source_disaster", overlay.source_disaster),
                    (f"{prefix}.started_turn", overlay.started_turn),
                    (f"{prefix}.expires_turn", "" if overlay.expires_turn is None else overlay.expires_turn),
                ])
        output = io.StringIO(newline="")
        csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(records)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(output.getvalue(), encoding="utf-8")
        temporary.replace(self.path)
