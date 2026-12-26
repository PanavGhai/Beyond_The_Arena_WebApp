"""Append-only disaster history stored in the project tag-value format."""

import csv
import io
import re
from pathlib import Path

from engine.parsing.tag_parser import parse_file


class DisasterHistoryStore:
    def __init__(self, path):
        self.path = Path(path)

    def append(self, result, map_id=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existing = parse_file(self.path).entries if self.path.is_file() else []
        indices = [int(match.group(1)) for entry in existing
                   if (match := re.match(r"history\.disaster\.(\d+)\.", entry.tag))]
        index = max(indices, default=0) + 1
        prefix = f"history.disaster.{index:06d}"
        records = [
            (f"{prefix}.id", result.disaster_id),
            (f"{prefix}.map_id", map_id or ""),
            (f"{prefix}.turn", result.turn),
            (f"{prefix}.origin.row", result.origin[0]),
            (f"{prefix}.origin.column", result.origin[1]),
            (f"{prefix}.affected_count", len(result.affected_coordinates)),
        ]
        records.extend((f"{prefix}.affected_tile", f"{row},{column}")
                       for row, column in result.affected_coordinates)
        for effect_index, effect in enumerate(result.effects, start=1):
            effect_prefix = f"{prefix}.effect.{effect_index:03d}"
            records.extend((f"{effect_prefix}.{key}", value)
                           for key, value in effect.items())
        output = io.StringIO(newline="")
        csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(records)
        with self.path.open("a", encoding="utf-8", newline="") as file:
            if existing:
                file.write(output.getvalue())
            else:
                file.write('"object.type","disaster_history"\n')
                file.write('"object.id","instance.disaster_history"\n')
                file.write('"object.version","1"\n')
                file.write(output.getvalue())
