"""Apply explicitly assigned trait modifiers to one saved tribute."""

import csv
import io
import re
from datetime import datetime, timezone
from pathlib import Path

from engine.parsing.tag_parser import parse_file
from engine.registries.registry_manager import RegistryManager


ASSIGNMENT_TAG = re.compile(r"^entity\.traits\.(\d+)\.id$")
MODIFIER_TAG = re.compile(
    r"^personality\.(facet|value)\.([a-zA-Z0-9_-]+)\.modifier$"
)


def _write_tags(path, entries):
    output = io.StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerows((str(tag), str(value)) for tag, value in entries)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(output.getvalue(), encoding="utf-8", newline="")
    temporary.replace(path)


def _entity_folder(project_root, game_id, tribute_id):
    if not re.fullmatch(r"game_\d+", str(game_id)):
        raise ValueError("game_id must identify a save such as 'game_001'.")
    save_root = (project_root / "data" / "saves" / game_id).resolve()
    saves_root = (project_root / "data" / "saves").resolve()
    if saves_root not in save_root.parents or not save_root.is_dir():
        raise ValueError(f"Save not found: {game_id}")

    tribute_root = save_root / "entities" / "tributes"
    if not tribute_root.is_dir():
        raise ValueError(f"Save {game_id} has no saved tributes.")
    for folder in sorted(tribute_root.iterdir()):
        if not folder.is_dir() or (folder.name != tribute_id and not tribute_id.startswith("entity.")):
            continue
        for snapshot in folder.glob("*.txt"):
            if snapshot.name in {"traits.txt", "skills.txt", "statuses.txt"}:
                continue
            try:
                document = parse_file(snapshot)
            except (OSError, ValueError):
                continue
            if (folder.name == tribute_id or document.get("object.id") == tribute_id) and document.get("object.type") == "entity":
                return folder
    raise ValueError(f"Tribute not found in {game_id}: {tribute_id}")


def _assignments(path, registries):
    document = parse_file(path)
    assignments = []
    for entry in document.entries:
        match = ASSIGNMENT_TAG.fullmatch(entry.tag)
        if not match:
            continue
        definition_id = entry.value.strip()
        registered = any(
            value == definition_id
            for value in registries.get_registered_entries("traits").values()
        )
        if not registered:
            raise ValueError(f"Unregistered trait assignment: {definition_id}")
        definition = registries.resolve_definition(definition_id)
        if definition is None or definition.get("object.type") != "trait":
            raise ValueError(f"Trait definition is missing or invalid: {definition_id}")
        if definition.get("trait.enabled", "true").strip().lower() not in ("true", "1", "yes"):
            raise ValueError(f"Disabled trait cannot be assigned: {definition_id}")
        assignments.append((int(match.group(1)), definition_id, definition))
    assignments.sort(key=lambda item: item[0])
    ids = [definition_id for _, definition_id, _ in assignments]
    if not assignments:
        raise ValueError("No traits are assigned in traits.txt.")
    if len(ids) != len(set(ids)):
        raise ValueError("A tribute cannot have the same trait assigned more than once.")
    return assignments


def _load_base_values(path, prefix, base_prefix, registered):
    document = parse_file(path)
    base_values = {}
    effective_tags = {}
    for name in registered:
        tag = prefix + name
        base_tag = base_prefix + name
        raw_base = document.get(base_tag)
        raw_value = document.get(tag)
        if raw_base is None:
            raw_base = raw_value
        if raw_base is None:
            raise ValueError(f"Missing base personality value {tag} in {path}.")
        try:
            base_values[name] = float(raw_base)
        except ValueError as error:
            raise ValueError(f"Invalid numeric personality value {tag}: {raw_base}") from error
        effective_tags[name] = tag
    return document, base_values, effective_tags


def _bounded(value, definition, label):
    try:
        minimum = float(definition.get("facet.minimum", definition.get("value.minimum", "0")))
        maximum = float(definition.get("facet.maximum", definition.get("value.maximum", "100")))
    except ValueError as error:
        raise ValueError(f"Invalid bounds in {label} definition.") from error
    return min(maximum, max(minimum, value))


def _format_number(value):
    return str(int(value)) if value.is_integer() else f"{value:.6f}".rstrip("0").rstrip(".")


def apply_trait_effects(project_root, game_id, tribute_id, trigger_id):
    """Recompute effective personality from base values and assigned traits.

    The call itself is the explicit trigger. It is scoped to one save and one
    tribute; merely placing assignments in traits.txt does not apply them.
    """
    trigger_id = str(trigger_id or "").strip()
    if not trigger_id:
        raise ValueError("trigger_id is required to explicitly trigger trait application.")
    project_root = Path(project_root).resolve()
    registries = RegistryManager(project_root)
    folder = _entity_folder(project_root, game_id, str(tribute_id))
    trait_path = folder / "traits.txt"
    assignments = _assignments(trait_path, registries)

    modifier_totals = {"facet": {}, "value": {}}
    for _, definition_id, definition in assignments:
        for entry in definition.entries:
            match = MODIFIER_TAG.fullmatch(entry.tag)
            if not match:
                continue
            target_type, target_id = match.groups()
            family = "facets" if target_type == "facet" else "values"
            target_definition = registries.get_definition(family, target_id)
            if target_definition is None:
                raise ValueError(f"Trait {definition_id} targets unregistered {target_type}: {target_id}")
            try:
                modifier = float(entry.value)
            except ValueError as error:
                raise ValueError(f"Non-numeric modifier in {definition_id}: {entry.tag}") from error
            modifier_totals[target_type][target_id] = modifier_totals[target_type].get(target_id, 0.0) + modifier

    facet_registry = registries.get_registered_entries("facets")
    value_registry = registries.get_registered_entries("values")
    facets_path = folder / "personality" / "facets.txt"
    values_path = folder / "personality" / "values.txt"
    facets_doc, facet_base, facet_tags = _load_base_values(
        facets_path, "entity.personality.facets.", "entity.personality.base.facets.", facet_registry
    )
    values_doc, value_base, value_tags = _load_base_values(
        values_path, "entity.personality.values.", "entity.personality.base.values.", value_registry
    )

    facet_effective = {}
    visited = set()
    for facet_id in facet_registry:
        if facet_id in visited:
            continue
        definition = registries.get_definition("facets", facet_id)
        opposite = (definition.get("facet.opposite", "") or "").strip()
        if opposite:
            if opposite not in facet_registry:
                raise ValueError(f"Facet {facet_id} references unregistered opposite {opposite}.")
            opposite_definition = registries.get_definition("facets", opposite)
            if opposite_definition.get("facet.opposite") != facet_id:
                raise ValueError(f"Facet pair is not reciprocal: {facet_id} / {opposite}.")
            canonical, other = sorted((facet_id, opposite))
            canonical_definition = registries.get_definition("facets", canonical)
            delta = modifier_totals["facet"].get(canonical, 0.0) - modifier_totals["facet"].get(other, 0.0)
            canonical_value = _bounded(facet_base[canonical] + delta, canonical_definition, canonical)
            other_definition = registries.get_definition("facets", other)
            other_value = _bounded(100.0 - canonical_value, other_definition, other)
            # Keep the pair exactly complementary even if definitions have narrower bounds.
            if abs((canonical_value + other_value) - 100.0) > 1e-9:
                raise ValueError(f"Opposite facet bounds cannot preserve a 100-point pair: {canonical}/{other}.")
            facet_effective[canonical] = canonical_value
            facet_effective[other] = other_value
            visited.update((canonical, other))
        else:
            delta = modifier_totals["facet"].get(facet_id, 0.0)
            facet_effective[facet_id] = _bounded(facet_base[facet_id] + delta, definition, facet_id)
            visited.add(facet_id)

    value_effective = {}
    for value_id in value_registry:
        definition = registries.get_definition("values", value_id)
        delta = modifier_totals["value"].get(value_id, 0.0)
        value_effective[value_id] = _bounded(value_base[value_id] + delta, definition, value_id)

    def update_personality(document, tag_prefix, base_prefix, bases, effective):
        records = []
        for entry in document.entries:
            if entry.tag.startswith(base_prefix):
                continue
            records.append((entry.tag, entry.value))
        existing = {tag for tag, _ in records}
        for name, value in bases.items():
            base_tag = base_prefix + name
            if base_tag not in existing:
                records.append((base_tag, _format_number(value)))
            target_tag = tag_prefix + name
            for index in range(len(records) - 1, -1, -1):
                if records[index][0] == target_tag:
                    records[index] = (target_tag, _format_number(effective[name]))
                    break
            else:
                records.append((target_tag, _format_number(effective[name])))
        return records

    facet_records = update_personality(
        facets_doc, "entity.personality.facets.", "entity.personality.base.facets.", facet_base, facet_effective
    )
    value_records = update_personality(
        values_doc, "entity.personality.values.", "entity.personality.base.values.", value_base, value_effective
    )

    bonuses_path = folder / "effective" / "bonuses.txt"
    bonuses_doc = parse_file(bonuses_path)
    records = [
        (entry.tag, entry.value) for entry in bonuses_doc.entries
        if not entry.tag.startswith("trait.application.")
        and not entry.tag.startswith("personality.facet.")
        and not entry.tag.startswith("personality.value.")
    ]
    records.extend([
        ("trait.application.trigger_id", trigger_id),
        ("trait.application.save_id", game_id),
        ("trait.application.tribute_id", str(tribute_id)),
        ("trait.application.applied_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ("trait.application.count", str(len(assignments))),
    ])
    for index, (_, definition_id, _) in enumerate(assignments, start=1):
        records.append((f"trait.application.{index:03d}.id", definition_id))
    for target_type, base, effective in (
        ("facet", facet_base, facet_effective), ("value", value_base, value_effective)
    ):
        for target_id in sorted(base):
            delta = effective[target_id] - base[target_id]
            records.append((f"personality.{target_type}.{target_id}.base", _format_number(base[target_id])))
            records.append((f"personality.{target_type}.{target_id}.modifier", _format_number(delta)))
            records.append((f"personality.{target_type}.{target_id}.effective", _format_number(effective[target_id])))

    _write_tags(facets_path, facet_records)
    _write_tags(values_path, value_records)
    _write_tags(bonuses_path, records)
    return {
        "game_id": game_id,
        "tribute_id": str(tribute_id),
        "trigger_id": trigger_id,
        "traits": [definition_id for _, definition_id, _ in assignments],
        "effective_facets": facet_effective,
        "effective_values": value_effective,
    }
