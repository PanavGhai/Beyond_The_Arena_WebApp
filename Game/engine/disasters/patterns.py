"""Reusable, deterministic area-pattern calculations."""

import random
from pathlib import Path

from engine.parsing.tag_parser import parse_file


class AreaPatternResolver:
    def __init__(self, registries):
        self.registries = registries
        self.config = parse_file(Path(registries.project_root) / "data" / "config" / "disasters.txt")

    def offsets(self, pattern_id, rng=None):
        definition = self.registries.get_definition("area_patterns", pattern_id)
        if definition is None:
            raise ValueError(f"Unregistered area pattern: {pattern_id}")
        shape = definition.get("area_pattern.shape", "").strip().lower()
        radius = self._integer(definition, "area_pattern.radius", 0)
        maximum_radius = int(self.config.get("disasters.pattern_max_radius", "100"))
        maximum_cluster = int(self.config.get("disasters.pattern_max_cluster_size", "10000"))
        if radius < 0 or radius > maximum_radius:
            raise ValueError(f"Area pattern {pattern_id} radius must be between 0 and {maximum_radius}")
        offsets = set()
        if shape in {"circle", "square", "diamond", "cross"}:
            for row in range(-radius, radius + 1):
                for column in range(-radius, radius + 1):
                    distance = abs(row) + abs(column)
                    if (shape == "square" or
                        (shape == "circle" and row * row + column * column <= radius * radius) or
                        (shape == "diamond" and distance <= radius) or
                        (shape == "cross" and (row == 0 or column == 0) and distance <= radius)):
                        offsets.add((row, column))
        elif shape in {"horizontal_line", "vertical_line"}:
            length = self._integer(definition, "area_pattern.length", 0)
            if length < 1 or length > (maximum_radius * 2 + 1):
                raise ValueError(f"Area pattern {pattern_id} line length is outside the supported range")
            start = -(length // 2)
            values = range(start, start + length)
            offsets = ({(0, value) for value in values} if shape == "horizontal_line"
                       else {(value, 0) for value in values})
        elif shape == "random_cluster":
            size = self._integer(definition, "area_pattern.size", 0)
            if size < 1 or size > maximum_cluster:
                raise ValueError(f"Area pattern {pattern_id} cluster size is outside the supported range")
            rng = rng or random.Random(0)
            offsets = {(0, 0)}
            frontier = [(0, 0)]
            while frontier and len(offsets) < size:
                index = rng.randrange(len(frontier))
                row, column = frontier.pop(index)
                neighbours = [(row + dr, column + dc) for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
                              if abs(row + dr) <= radius and abs(column + dc) <= radius
                              and (row + dr, column + dc) not in offsets]
                rng.shuffle(neighbours)
                for neighbour in neighbours:
                    if len(offsets) >= size:
                        break
                    offsets.add(neighbour)
                    frontier.append(neighbour)
            if len(offsets) != size:
                raise ValueError(f"Could not grow requested random cluster for {pattern_id}")
        elif shape == "custom_offsets":
            for raw in definition.get_all("area_pattern.offset"):
                try:
                    row, column = (int(value.strip()) for value in raw.split(",", 1))
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Invalid coordinate offset {raw!r} in {pattern_id}") from error
                offsets.add((row, column))
        else:
            raise ValueError(f"Unsupported area-pattern shape {shape!r} in {pattern_id}")
        if not offsets:
            raise ValueError(f"Area pattern {pattern_id} has no coordinate offsets")
        return tuple(sorted(offsets))

    @staticmethod
    def _integer(document, tag, default):
        try:
            return int(document.get(tag, str(default)))
        except (TypeError, ValueError) as error:
            raise ValueError(f"{tag} must be an integer") from error
