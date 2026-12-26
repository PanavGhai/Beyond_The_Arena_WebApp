"""Seeded, tag-backed preparation rolls for game setup phases 2 through 6."""

import csv
import hashlib
import io
import math
import random
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from engine.parsing.tag_parser import parse_file
from engine.traits.runtime import apply_trait_effects


class SetupPhaseManager:
    PHASES = (2, 3, 4, 5, 6)
    TITLES = {2: "Wildlife and NPCs", 3: "Loot", 4: "Mentors", 5: "Sponsors", 6: "Traits"}

    def __init__(self, project_root, saves, renderer):
        self.root = Path(project_root).resolve()
        self.saves = saves
        self.renderer = renderer
        self.config = parse_file(self.root / "data" / "config" / "setup_phases.txt")
        self.registries = saves.registries
        phase_definitions = []
        for definition_id in self.registries.get_registered_entries("setup_phases").values():
            definition = self.registries.resolve_definition(definition_id)
            if definition and definition.get("object.type") == "setup_phase":
                phase_definitions.append((int(definition.get("phase.number", "0")), definition))
        if phase_definitions:
            phase_definitions.sort(key=lambda item: item[0])
            self.PHASES = tuple(number for number, _ in phase_definitions)
            self.TITLES = {number: definition.get("phase.name", f"Phase {number}") for number, definition in phase_definitions}
        else:
            self.PHASES = type(self).PHASES
            self.TITLES = dict(type(self).TITLES)

    def _save_dir(self, game_id):
        path = self.saves._save_directory(game_id)
        if not path or not self.saves.load_save(game_id):
            raise ValueError("That save could not be found.")
        return path

    def turn_order(self):
        ordered = []
        for entry in self.config.entries:
            match = re.fullmatch(r"setup\.turn\.order\.(\d+)", entry.tag)
            if match:
                ordered.append((int(match.group(1)), entry.value))
        return [value for _, value in sorted(ordered)]

    def _phase_dir(self, game_id):
        path = self._save_dir(game_id) / "phases"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _path(self, game_id, phase, preview=False):
        suffix = "_preview" if preview else ""
        return self._phase_dir(game_id) / f"phase_{phase:02d}{suffix}.txt"

    def _state_path(self, game_id):
        return self._phase_dir(game_id) / "progress.txt"

    @staticmethod
    def _write(path, records):
        path.parent.mkdir(parents=True, exist_ok=True)
        out = io.StringIO(newline="")
        csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(records)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(out.getvalue(), encoding="utf-8", newline="")
        temp.replace(path)

    def _state(self, game_id):
        path = self._state_path(game_id)
        try:
            return parse_file(path)
        except (OSError, ValueError):
            return None

    def _confirmed(self, game_id):
        doc = self._state(game_id)
        return [phase for phase in self.PHASES if doc and doc.get(f"setup.phase.{phase}.status") == "confirmed"]

    def progress(self, game_id):
        self._save_dir(game_id)
        confirmed = self._confirmed(game_id)
        sectors = self.saves.load_sectors(game_id)
        available = bool(sectors)
        result = []
        for phase in self.PHASES:
            unlocked = available and (phase == 2 or phase - 1 in confirmed)
            final_path = self._path(game_id, phase)
            preview_path = self._path(game_id, phase, True)
            doc = parse_file(final_path) if final_path.is_file() else None
            preview = parse_file(preview_path) if preview_path.is_file() else None
            result.append({
                "id": phase, "title": self.TITLES[phase], "unlocked": unlocked,
                "confirmed": phase in confirmed, "preview": self._views(preview) if preview else [],
                "results": self._views(doc) if doc else [],
                "message": doc.get("phase.message", "") if doc else "",
                "repeat_mentors": (preview.get("phase.data.repeat", self.config.get("setup.phase4.repeat_mentors_default", "false")).lower() in ("true", "1", "yes")) if preview else self.config.get("setup.phase4.repeat_mentors_default", "false").lower() in ("true", "1", "yes"),
            })
        return result

    @staticmethod
    def _views(document):
        if not document:
            return []
        count = int(document.get("phase.entries.count", "0"))
        views = []
        for index in range(1, count + 1):
            prefix = f"phase.entry.{index:03d}"
            views.append({
                "name": document.get(prefix + ".name", ""),
                "detail": document.get(prefix + ".detail", ""),
                "coordinate": document.get(prefix + ".coordinate", ""),
                "kind": document.get(prefix + ".kind", ""),
                "id": document.get(prefix + ".id", ""),
                "sector": document.get(prefix + ".sector", ""),
                "species": document.get(prefix + ".species", ""),
                "population": document.get(prefix + ".population", "1"),
                "traits": document.get(prefix + ".traits", ""),
                "attribute": document.get(prefix + ".attribute", ""),
                "gold": document.get(prefix + ".gold", ""),
            })
        return views

    def _rng(self, game_id, phase, generation):
        save = self.saves.load_save(game_id)
        raw = f"{game_id}|{save['map_id']}|{save['map_seed']}|phase:{phase}|roll:{generation}"
        return random.Random(int.from_bytes(hashlib.sha256(raw.encode()).digest()[:8], "big"))

    def _roll_number(self, game_id, phase):
        state = self._state(game_id)
        try:
            previous = int(state.get(f"setup.phase.{phase}.rolls", "0")) if state else 0
        except ValueError:
            previous = 0
        return previous + 1

    def roll(self, game_id, phase, options=None):
        phase = int(phase)
        if phase not in self.PHASES:
            raise ValueError("Unknown setup phase.")
        current = self.progress(game_id)
        if not current[phase - 2]["unlocked"]:
            raise ValueError("Finish the previous setup phase first.")
        if phase == 2 and not self.saves.load_save(game_id)["map_locked"]:
            raise ValueError("Lock the arena and seed before rolling wildlife and NPCs.")
        if phase in self._confirmed(game_id):
            self.reset_from(game_id, phase)
        generation = self._roll_number(game_id, phase)
        rng = self._rng(game_id, phase, generation)
        save = self.saves.load_save(game_id)
        if phase == 2:
            entries, message, extras = self._roll_spawns(save, rng)
        elif phase == 3:
            entries, message, extras = self._roll_loot(save, rng)
        elif phase == 4:
            entries, message, extras = self._roll_mentors(game_id, rng, (options or {}).get("repeatMentors") == "true")
        elif phase == 5:
            entries, message, extras = self._roll_sponsors(game_id, rng)
        else:
            entries, message, extras = self._roll_traits(game_id, rng)
        records = [
            ("object.type", "setup_phase_preview"),
            ("object.id", f"save.{game_id}.phase.{phase}.preview"),
            ("object.version", "1"), ("phase.id", str(phase)),
            ("phase.roll", str(generation)), ("phase.message", message),
            ("phase.entries.count", str(len(entries))),
        ]
        for index, item in enumerate(entries, 1):
            prefix = f"phase.entry.{index:03d}"
            records.extend((prefix + "." + key, str(value)) for key, value in item.items())
        records.extend(("phase.data." + key, str(value)) for key, value in extras.items())
        self._write(self._path(game_id, phase, True), records)
        state = self._state(game_id)
        state_records = [(entry.tag, entry.value) for entry in state.entries] if state else [
            ("object.type", "setup_phase_progress"), ("object.id", f"save.{game_id}.phases"), ("object.version", "1")]
        state_records = [(tag, value) for tag, value in state_records if tag != f"setup.phase.{phase}.rolls"]
        state_records.append((f"setup.phase.{phase}.rolls", str(generation)))
        self._write(self._state_path(game_id), state_records)
        return {"phase": phase, "title": self.TITLES[phase], "entries": entries, "message": message, "roll": generation, "phases": self.progress(game_id)}

    def confirm(self, game_id, phase):
        phase = int(phase)
        current = self.progress(game_id)
        if phase not in self.PHASES or not current[phase - 2]["unlocked"]:
            raise ValueError("That phase is not available yet.")
        preview = self._path(game_id, phase, True)
        if not preview.is_file():
            raise ValueError("Roll this phase before confirming it.")
        document = parse_file(preview)
        if phase == 2:
            self._save_spawn_entities(game_id, document)
        elif phase == 6:
            self._apply_traits(game_id, document)
        elif phase == 4:
            self._snapshot_mentors(game_id, document)
            self._apply_mentor_bonuses(game_id, document)
        elif phase == 5:
            self._save_sponsors(game_id, document)
        shutil.copy2(preview, self._path(game_id, phase))
        self._set_status(game_id, phase, "confirmed")
        if phase == 6:
            self.saves._replace_save_tags(game_id, {"save.status": "ready_to_start", "save.updated_at": self.saves._timestamp()})
        return self.progress(game_id)

    def reset_from(self, game_id, phase):
        phase = int(phase)
        for later in self.PHASES:
            if later >= phase:
                for path in (self._path(game_id, later), self._path(game_id, later, True)):
                    path.unlink(missing_ok=True)
        state = self._state(game_id)
        if state:
            invalidated = {f"setup.phase.{later}.status" for later in self.PHASES if later >= phase}
            records = [(entry.tag, entry.value) for entry in state.entries if entry.tag not in invalidated]
            self._write(self._state_path(game_id), records)
        if phase <= 4:
            self._clear_mentor_bonuses(game_id)
        if phase <= 2:
            self._clear_generated_entities(game_id, 2)
        if phase <= 4:
            self._clear_generated_entities(game_id, 4)
        self._clear_trait_effects(game_id)
        if phase <= 5:
            self._clear_generated_entities(game_id, 5)
        if phase <= max(self.PHASES, default=6):
            self.saves._replace_save_tags(game_id, {"save.status": "setup_complete", "save.updated_at": self.saves._timestamp()})
        return self.progress(game_id)

    def _clear_generated_entities(self, game_id, phase):
        save_root = self._save_dir(game_id)
        roles = {2: ("wildlife", "npcs"), 4: ("mentors",), 5: ("sponsors",)}.get(phase, ())
        for role in roles:
            directory = save_root / "entities" / role
            if not directory.is_dir():
                continue
            for folder in directory.iterdir():
                if not folder.is_dir():
                    continue
                for snapshot in folder.glob("*.txt"):
                    if snapshot.name in {"skills.txt", "traits.txt", "statuses.txt"}:
                        continue
                    try: doc = parse_file(snapshot)
                    except (OSError, ValueError): continue
                    if doc.get("entity.setup_phase") == str(phase):
                        shutil.rmtree(folder, ignore_errors=True)
                        break

    def _save_spawn_entities(self, game_id, document):
        save_root = self._save_dir(game_id)
        counters = {"wildlife": 0, "npc": 0}
        for index in range(1, int(document.get("phase.entries.count", "0")) + 1):
            prefix = f"phase.entry.{index:03d}"
            role = document.get(prefix + ".kind", "")
            if role not in counters:
                continue
            counters[role] += 1
            number = counters[role]
            folder_name = f"{role}_{number:03d}"
            folder = save_root / "entities" / ("wildlife" if role == "wildlife" else "npcs") / folder_name
            key = document.get(prefix + ".id", "")
            family = "wildlife" if role == "wildlife" else "npc_templates"
            template = self.registries.get_definition(family, key)
            if not template:
                continue
            species_id = document.get(prefix + ".species", "").rsplit(".", 1)[-1]
            entity_id = f"entity.{game_id}.{role}.{number:03d}"
            row_col = re.search(r"\((\d+),\s*(\d+)\)", document.get(prefix + ".coordinate", ""))
            snapshot = [("object.type", "entity"), ("object.id", entity_id), ("object.version", "1"), ("entity.role", "wildlife" if role == "wildlife" else "npcs"), ("entity.name", template.get("entity.name", key)), ("entity.species", f"species.{species_id}"), ("entity.setup_phase", "2"), ("entity.setup.template", key), ("entity.position.coordinate", document.get(prefix + ".coordinate", "")), ("entity.population.count", document.get(prefix + ".population", "1"))]
            if row_col:
                snapshot.extend((("entity.position.row", row_col.group(1)), ("entity.position.column", row_col.group(2))))
            snapshot.extend((f"entity.attributes.{item.tag.rsplit('.', 1)[-1]}", item.value) for item in template.entries if item.tag.startswith("entity.attributes."))
            self._write(folder / f"{folder_name}.txt", snapshot)
            self._write_equalized_groups(
                game_id, entity_id, "wildlife" if role == "wildlife" else "npcs", folder,
                source=self._equalized_compendium_source(),
            )
            for relative, group in (("effective/stats.txt", "effective.stats"), ("effective/bonuses.txt", "effective.bonuses"), ("traits.txt", "traits"), ("statuses.txt", "statuses")):
                self._write(folder / relative, [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{entity_id}.{group}"), ("object.version", "1"), ("save.entity.source_id", entity_id), ("save.entity.role", "wildlife" if role == "wildlife" else "npcs"), ("save.entity.data_group", group)])

    def _snapshot_mentors(self, game_id, document):
        seen = set()
        for index in range(1, int(document.get("phase.entries.count", "0")) + 1):
            prefix = f"phase.entry.{index:03d}"
            entity_id = document.get(prefix + ".id", "")
            if not entity_id or entity_id in seen:
                continue
            seen.add(entity_id)
            path = Path(document.get(prefix + ".path", ""))
            if not path.is_file():
                continue
            self.saves._snapshot_entity(game_id, {"id": entity_id, "role": "mentors", "path": path})
            layout = self.saves.layouts["mentors"]
            folder = self.saves._entity_folder(self._save_dir(game_id), layout, path, entity_id)
            snapshot = folder / path.name
            source = parse_file(snapshot)
            records = [(entry.tag, entry.value) for entry in source.entries if entry.tag != "entity.setup_phase"]
            records.append(("entity.setup_phase", "4"))
            self._write(snapshot, records)
            # Assignment data comes directly from the selected Compendium sheet.
            compendium_source = parse_file(path)
            self._write_equalized_groups(game_id, entity_id, "mentors", folder, source=compendium_source)

    def _equalized_compendium_source(self):
        """Use the equalized skill/personality data stored on a Compendium mentor sheet."""
        mentors = self._role_entities("mentors")
        if mentors:
            return mentors[0]["document"]
        return None

    def _write_equalized_groups(self, game_id, entity_id, role, folder, source=None):
        source = source or self._equalized_compendium_source()
        for relative, group in (
            ("skills.txt", "skills"),
            ("personality/facets.txt", "personality.facets"),
            ("personality/values.txt", "personality.values"),
        ):
            records = [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{entity_id}.{group}"), ("object.version", "1"), ("save.entity.source_id", entity_id), ("save.entity.role", role), ("save.entity.data_group", group)]
            source_tag_prefix = "entity.skills." if group == "skills" else f"entity.{group}."
            if source:
                records.extend((entry.tag, entry.value)
                               for entry in source.entries if entry.tag.startswith(source_tag_prefix))
            self._write(folder / relative, records)

    def _set_status(self, game_id, phase, status):
        path = self._state_path(game_id)
        doc = self._state(game_id)
        records = [(entry.tag, entry.value) for entry in doc.entries] if doc else [
            ("object.type", "setup_phase_progress"), ("object.id", f"save.{game_id}.phases"), ("object.version", "1")]
        tag = f"setup.phase.{phase}.status"
        records = [(key, value) for key, value in records if key != tag]
        records.append((tag, status))
        self._write(path, records)

    def _arena(self, save):
        return self.registries.get_definition("arenas", save["map_id"])

    def _pool(self, arena, key):
        definition_id = arena.get(f"arena.setup.{key}_pool", "")
        document = self.registries.resolve_definition(definition_id) if definition_id else None
        return document

    @staticmethod
    def _weighted(rng, choices):
        valid = [(value, weight) for value, weight in choices if weight > 0]
        if not valid:
            return None
        return rng.choices([item[0] for item in valid], weights=[item[1] for item in valid], k=1)[0]

    def _roll_spawns(self, save, rng):
        arena = self._arena(save)
        rendered = self.renderer.render_map(save["map_id"], save["map_seed"])
        area = rendered["rows"] * rendered["columns"]
        small_limit = int(self.config.get("setup.phase2.size.small.maximum_tiles", "225"))
        medium_limit = int(self.config.get("setup.phase2.size.medium.maximum_tiles", "900"))
        size = "small" if area <= small_limit else "medium" if area <= medium_limit else "large"
        npc_count = int(self.config.get(f"setup.phase2.size.{size}.npc_groups", "2"))
        wildlife_count = int(self.config.get(f"setup.phase2.size.{size}.wildlife_groups", str(npc_count * 2)))
        wildlife_pool = self._pool(arena, "wildlife")
        candidates = []
        if wildlife_pool:
            for item in wildlife_pool.entries:
                match = re.fullmatch(r"pool\.wildlife\.([a-z0-9_-]+)\.weight", item.tag)
                if match:
                    candidates.append((match.group(1), float(item.value)))
        npc_entries = self.registries.get_registered_entries("npc_templates")
        npc_candidates = []
        for key, definition_id in npc_entries.items():
            definition = self.registries.resolve_definition(definition_id)
            if definition and definition.get("entity.category", "standard") == "standard":
                npc_candidates.append((key, float(self.config.get(f"setup.phase2.npc_weight.{key}", "1"))))
        occupied = set()
        playable = [cell for row in rendered["grid"] for cell in row if cell["playable"] and cell["location_name"] == "Unmarked terrain"]
        if not playable:
            playable = [cell for row in rendered["grid"] for cell in row if cell["playable"]]
        entries = []

        def location_for(role, number):
            choices = list(playable)
            if role == "npc" and choices:
                # Other NPCs enter from near the four map edges.
                edge = number % 4
                rows, cols = rendered["rows"], rendered["columns"]
                fraction = float(self.config.get("setup.phase2.corner_zone_fraction", "0.18"))
                row_band, column_band = max(1, int(rows * fraction)), max(1, int(cols * fraction))
                if edge == 0: choices = [c for c in choices if c["row"] <= row_band and c["column"] <= column_band]
                elif edge == 1: choices = [c for c in choices if c["row"] <= row_band and c["column"] > cols - column_band]
                elif edge == 2: choices = [c for c in choices if c["row"] > rows - row_band and c["column"] <= column_band]
                else: choices = [c for c in choices if c["row"] > rows - row_band and c["column"] > cols - column_band]
            choices = [c for c in choices if (c["row"], c["column"]) not in occupied]
            cell = rng.choice(choices or playable)
            occupied.add((cell["row"], cell["column"]))
            return cell

        for role, count, pool in (("wildlife", wildlife_count, candidates), ("npc", npc_count, npc_candidates)):
            for index in range(1, count + 1):
                key = self._weighted(rng, pool)
                if not key:
                    continue
                definition_id = (self.registries.get_registered_entries("wildlife").get(key) if role == "wildlife" else npc_entries.get(key))
                definition = self.registries.resolve_definition(definition_id) if definition_id else None
                if not definition:
                    continue
                name = definition.get("entity.name", key)
                species_id = definition.get("entity.species", "")
                cell = location_for(role, index + (0 if role == "wildlife" else wildlife_count))
                species = self.registries.get_definition("species", species_id.rsplit(".", 1)[-1])
                population = int(species.get("species.population.default_count", "1")) if species else 1
                entries.append({"kind": role, "name": name, "detail": f"{species.get('species.name', 'Unknown species') if species else 'Unknown species'} · group {index}" + (f" · {population} members" if population > 1 else ""), "coordinate": cell["coordinate"], "id": key, "species": species_id, "population": str(population)})
        return entries, f"Rolled {sum(e['kind']=='wildlife' for e in entries)} wildlife groups and {sum(e['kind']=='npc' for e in entries)} NPCs for a {size} map.", {"size": size, "wildlife_count": wildlife_count, "npc_count": npc_count}

    def _roll_loot(self, save, rng):
        arena = self._arena(save)
        pool = self._pool(arena, "loot")
        if not pool:
            raise ValueError("This arena has no registered loot pool.")
        rendered = self.renderer.render_map(save["map_id"], save["map_seed"])
        area = rendered["rows"] * rendered["columns"]
        total = min(int(self.config.get("setup.phase3.maximum_items", "40")), max(1, int(round(area * float(self.config.get("setup.phase3.items_per_tile", "0.08"))))))
        share = float(self.config.get("setup.phase3.location_share", "0.75"))
        at_locations = round(total * share)
        scattered = total - at_locations
        locations = [c for row in rendered["grid"] for c in row if c["playable"] and c["special"]]
        if not locations:
            locations = [c for row in rendered["grid"] for c in row if c["playable"]]
            at_locations = 0
            scattered = total
        ground = [c for row in rendered["grid"] for c in row if c["playable"] and not c["special"]]
        choices = []
        for entry in pool.entries:
            match = re.fullmatch(r"pool\.item\.([a-z0-9_-]+)\.weight", entry.tag)
            if not match:
                continue
            item_id = match.group(1)
            definition = self.registries.get_definition("items", item_id)
            if not definition:
                continue
            truth = lambda tag: definition.get(tag, "false").strip().lower() in ("true", "1", "yes")
            resource = truth("item.tag.resource")
            rare_resource = truth("item.tag.rare_resource")
            if truth("item.tag.sponsor_only") or not truth("item.tag.loot_spawnable"):
                continue
            if resource and not rare_resource:
                continue
            if truth("item.tag.broken_high_tier") or truth("item.tag.ammunition"):
                continue
            choices.append((item_id, float(entry.value), pool.get(f"pool.item.{item_id}.location_only", "false").lower() in ("true", "1", "yes")))
        if not choices:
            raise ValueError("The arena loot pool has no registered, loot-spawnable items eligible for this map.")
        entries = []
        paired_ammo_count = 0
        for index in range(total):
            at_location = index < at_locations
            place = locations if at_location else ground
            cell = rng.choice(place or locations)
            available_choices = [(item_id, weight) for item_id, weight, location_only in choices if at_location or not location_only]
            if not available_choices:
                raise ValueError("The loot pool has no items eligible for scattered placement.")
            item_id = self._weighted(rng, available_choices)
            definition = self.registries.get_definition("items", item_id)
            item_name = definition.get("item.name", item_id.replace("_", " ").title())
            placement = "At a location" if at_location else "Scattered"
            entries.append({"kind": "loot", "name": item_name, "detail": placement, "coordinate": cell["coordinate"], "id": item_id})

            # Ammunition is never rolled by itself. When a compatible weapon is
            # placed, attach a weighted bundle of its matching ammunition.
            if definition.get("item.tag.weapon", "false").lower() in ("true", "1", "yes"):
                ammo_choices = []
                for ammo_id in self.registries.get_registered_entries("items"):
                    ammo = self.registries.get_definition("items", ammo_id)
                    if not ammo or ammo.get("item.tag.ammunition", "false").lower() not in ("true", "1", "yes"):
                        continue
                    if ammo.get(f"item.ammunition_for.{item_id}", "false").lower() not in ("true", "1", "yes"):
                        continue
                    try:
                        ammo_weight = float(pool.get(f"pool.item.{ammo_id}.weight", "0"))
                    except ValueError:
                        ammo_weight = 0
                    if ammo_weight > 0:
                        ammo_choices.append((ammo_id, ammo_weight))
                ammo_id = self._weighted(rng, ammo_choices)
                if ammo_id:
                    ammo = self.registries.get_definition("items", ammo_id)
                    entries.append({"kind": "loot", "name": ammo.get("item.name", ammo_id), "detail": f"Ammunition with {item_name} · {placement.lower()}", "coordinate": cell["coordinate"], "id": ammo_id})
                    paired_ammo_count += 1
        return entries, f"Placed {at_locations} items at locations and {scattered} across the arena, with {paired_ammo_count} compatible ammunition bundles.", {"total": total, "location_count": at_locations, "scattered_count": scattered, "paired_ammo_count": paired_ammo_count}

    def _role_entities(self, role):
        folder = self.registries.get_registered_entries("roles").get(role)
        path = self.root / "data" / "compendium" / "entities" / folder if folder else None
        results = []
        if path and path.is_dir():
            for file in sorted(path.glob("*.txt")):
                try: doc = parse_file(file)
                except (OSError, ValueError): continue
                if doc.get("object.type") == "entity" and doc.get("entity.role") == role:
                    results.append({"id": doc.get("object.id", file.stem), "name": doc.get("entity.name", file.stem), "path": file, "document": doc})
        return results

    def _selected_tributes(self, game_id):
        selected_ids = {entity_id for sector in self.saves.load_sectors(game_id) for entity_id in sector["members"]}
        return [tribute for tribute in self.saves.available_tributes(game_id) if tribute["id"] in selected_ids]

    def initialize_player_needs(self, game_id):
        """Initialize missing stamina, hunger, and thirst after setup."""
        base = float(self.config.get("setup.stamina.base", "100"))
        multiplier = float(self.config.get("setup.stamina.endurance_multiplier", "10"))
        divisor = float(self.config.get("setup.stamina.endurance_divisor", "4"))
        hunger_max = self.config.get("setup.needs.hunger.maximum", "100")
        hunger_start = self.config.get("setup.needs.hunger.starting", hunger_max)
        thirst_max = self.config.get("setup.needs.thirst.maximum", "100")
        thirst_start = self.config.get("setup.needs.thirst.starting", thirst_max)
        if divisor <= 0:
            raise ValueError("The stamina endurance divisor must be greater than zero.")

        for tribute in self._selected_tributes(game_id):
            folder = self._entity_folder(game_id, tribute["id"])
            stats_path = folder / "effective" / "stats.txt"
            stats = parse_file(stats_path) if stats_path.is_file() else None
            records = [(entry.tag, entry.value) for entry in stats.entries] if stats else [
                ("object.type", "saved_entity_data"),
                ("object.id", f"save.{game_id}.{tribute['id']}.effective.stats"),
                ("object.version", "1"),
                ("save.entity.source_id", tribute["id"]),
                ("save.entity.data_group", "effective.stats"),
            ]
            current_tags = {tag for tag, _ in records}
            missing_stamina = not {"entity.stamina.maximum", "entity.stamina.current"}.issubset(current_tags)
            if missing_stamina:
                _, snapshot = self._entity_snapshot(folder, tribute["id"])
                if snapshot is None:
                    raise ValueError(f"The saved sheet for {tribute['name']} could not be found.")
                raw_endurance = stats.get("entity.attributes.endurance") if stats else None
                if raw_endurance is None:
                    raw_endurance = snapshot.get("entity.attributes.endurance", "0")
                try:
                    endurance = float(raw_endurance)
                except ValueError:
                    endurance = 0.0
                stamina = base + multiplier * (endurance / divisor)
                stamina_text = str(int(stamina)) if stamina.is_integer() else str(stamina)
                records.extend((tag, stamina_text) for tag in ("entity.stamina.maximum", "entity.stamina.current")
                               if tag not in current_tags)

            for need, maximum, starting in (
                ("hunger", hunger_max, hunger_start),
                ("thirst", thirst_max, thirst_start),
            ):
                if f"entity.{need}.maximum" not in current_tags:
                    records.append((f"entity.{need}.maximum", maximum))
                if f"entity.{need}.current" not in current_tags:
                    records.append((f"entity.{need}.current", starting))
            self._write(stats_path, records)

    def _roll_mentors(self, game_id, rng, repeat):
        sectors = self.saves.load_sectors(game_id)
        mentors = self._role_entities("mentors")
        entries = []
        if mentors:
            for sector in sectors:
                mentor = rng.choice(mentors) if repeat else (mentors.pop(rng.randrange(len(mentors))) if mentors else None)
                if mentor:
                    attr_tags = [e.tag for e in mentor["document"].entries if re.fullmatch(r"entity\.attributes\.[a-z0-9_-]+", e.tag)]
                    best = ""
                    if attr_tags:
                        highest = max(float(mentor["document"].get(tag, "0")) for tag in attr_tags)
                        best = rng.choice([tag for tag in attr_tags if float(mentor["document"].get(tag, "0")) == highest])
                    attribute = best.rsplit(".", 1)[-1] if best else ""
                    entries.append({"kind": "mentor", "name": mentor["name"], "detail": f"Sector {sector['number']} · +1 {attribute.title()}" if attribute else f"Sector {sector['number']}", "coordinate": "", "id": mentor["id"], "sector": str(sector["number"]), "attribute": attribute, "path": str(mentor["path"])})
                else:
                    entries.append({"kind": "mentor", "name": "No mentor assigned", "detail": f"Sector {sector['number']} · no mentor available", "coordinate": "", "id": "", "sector": str(sector["number"]), "attribute": ""})
        else:
            entries = [{"kind": "mentor", "name": "No mentor assigned", "detail": f"Sector {s['number']} · add mentors in the Compendium to assign them", "coordinate": "", "id": "", "sector": str(s["number"]), "attribute": ""} for s in sectors]
        count_assigned = sum(bool(e.get("id")) for e in entries)
        return entries, f"Assigned mentors to {count_assigned} of {len(sectors)} sectors. You can continue without mentors.", {"repeat": str(repeat).lower()}

    def _roll_sponsors(self, game_id, rng):
        tributes = self._selected_tributes(game_id)
        divisor = max(1, int(self.config.get("setup.phase5.sponsors.per_tribute_divisor", "3")))
        count = max(1, math.ceil(len(tributes) / divisor)) if tributes else 0
        names = [entry.value for entry in self.config.entries if re.fullmatch(r"setup\.phase5\.sponsors\.name\.\d+", entry.tag)]
        rng.shuffle(names)
        entries = []
        for index in range(count):
            name = names[index] if index < len(names) else f"Sponsor {index + 1:02d}"
            entries.append({"kind": "sponsor", "name": name, "detail": f"Starting budget {self.config.get('setup.phase5.sponsors.starting_gold', '100')} gold · +{self.config.get('setup.phase5.sponsors.gold_per_turn', '20')} each turn", "coordinate": "", "id": f"sponsor_{index + 1:03d}", "gold": self.config.get("setup.phase5.sponsors.starting_gold", "100")})
        return entries, f"Created {count} sponsors for {len(tributes)} Tributes.", {"count": count}

    def _roll_traits(self, game_id, rng):
        traits = []
        for key, definition_id in self.registries.get_registered_entries("traits").items():
            definition = self.registries.resolve_definition(definition_id)
            if definition and definition.get("trait.enabled", "true").lower() in ("true", "1", "yes"):
                traits.append((definition_id, definition.get("trait.name", key)))
        if len(traits) < 4:
            raise ValueError("At least four enabled traits are required for assignment.")
        entries = []
        for tribute in self._selected_tributes(game_id):
            chosen = rng.sample(traits, 2)
            if rng.random() < float(self.config.get("setup.phase6.traits.third_chance", "0.5")):
                chosen.append(rng.choice([t for t in traits if t not in chosen]))
                if rng.random() < float(self.config.get("setup.phase6.traits.fourth_chance", "0.25")):
                    chosen.append(rng.choice([t for t in traits if t not in chosen]))
            entries.append({"kind": "traits", "name": tribute["name"], "detail": ", ".join(name for _, name in chosen), "coordinate": "", "id": tribute["id"], "traits": "|".join(def_id for def_id, _ in chosen)})
        return entries, f"Assigned between two and four unique traits to {len(entries)} Tributes.", {"tribute_count": len(entries)}

    def _entity_folder(self, game_id, entity_id):
        root = self._save_dir(game_id) / "entities" / "tributes"
        for folder in root.glob("*"):
            for path in folder.glob("*.txt"):
                if path.name in {"traits.txt", "skills.txt", "statuses.txt"}: continue
                try: doc = parse_file(path)
                except (OSError, ValueError): continue
                if doc.get("object.id") == entity_id:
                    return folder
        raise ValueError(f"Saved Tribute data is missing for {entity_id}.")

    @staticmethod
    def _entity_snapshot(folder, entity_id):
        """Find the original saved entity sheet by its ID, not by folder order."""
        for path in folder.glob("*.txt"):
            try:
                document = parse_file(path)
            except (OSError, ValueError):
                continue
            if document.get("object.id") == entity_id:
                return path, document
        return None, None

    def _apply_traits(self, game_id, document):
        for index in range(1, int(document.get("phase.entries.count", "0")) + 1):
            prefix = f"phase.entry.{index:03d}"
            raw_ids = document.get(prefix + ".traits", "")
            entity_id = document.get(prefix + ".id", "")
            folder = self._entity_folder(game_id, entity_id)
            trait_path = folder / "traits.txt"
            records = [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{entity_id}.traits"), ("object.version", "1"), ("save.entity.source_id", entity_id), ("save.entity.data_group", "traits"), ("entity.traits.count", str(len(raw_ids.split("|"))))]
            records += [(f"entity.traits.{i:03d}.id", trait_id) for i, trait_id in enumerate(raw_ids.split("|"), 1)]
            self._write(trait_path, records)
            apply_trait_effects(self.root, game_id, entity_id, f"setup.phase6.{document.get('phase.roll', '1')}")

    def _clear_trait_effects(self, game_id):
        for tribute in self.saves.available_tributes(game_id):
            try:
                folder = self._entity_folder(game_id, tribute["id"])
            except ValueError:
                continue
            snapshot_path, source = self._entity_snapshot(folder, tribute["id"])
            if not snapshot_path:
                continue
            trait_path = folder / "traits.txt"
            self._write(trait_path, [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{tribute['id']}.traits"), ("object.version", "1"), ("save.entity.source_id", tribute["id"]), ("save.entity.data_group", "traits"), ("entity.traits.count", "0")])
            for group in ("facets", "values"):
                path = folder / "personality" / f"{group}.txt"
                prefix = f"entity.personality.{group}."
                records = [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{tribute['id']}.personality.{group}"), ("object.version", "1"), ("save.entity.source_id", tribute["id"]), ("save.entity.data_group", f"personality.{group}")]
                records.extend((entry.tag, entry.value) for entry in source.entries if entry.tag.startswith(prefix))
                self._write(path, records)

    def _clear_mentor_bonuses(self, game_id):
        for tribute in self.saves.available_tributes(game_id):
            try:
                folder = self._entity_folder(game_id, tribute["id"])
            except ValueError:
                continue
            common = [("object.type", "saved_entity_data"), ("object.version", "1"), ("save.entity.source_id", tribute["id"])]
            self._write(folder / "effective" / "bonuses.txt", [*common, ("object.id", f"save.{game_id}.{tribute['id']}.effective.bonuses"), ("save.entity.data_group", "effective.bonuses")])
            self._write(folder / "effective" / "stats.txt", [*common, ("object.id", f"save.{game_id}.{tribute['id']}.effective.stats"), ("save.entity.data_group", "effective.stats")])

    def _save_sponsors(self, game_id, document):
        directory = self._save_dir(game_id) / "entities" / "sponsors"
        for index in range(1, int(document.get("phase.entries.count", "0")) + 1):
            prefix = f"phase.entry.{index:03d}"
            sponsor_id = document.get(prefix + ".id", f"sponsor_{index:03d}")
            folder = directory / sponsor_id
            name = document.get(prefix + ".name", sponsor_id)
            common = [("object.type", "saved_entity_data"), ("object.version", "1"), ("save.entity.role", "sponsors")]
            snapshot = [("object.type", "entity"), ("object.id", f"entity.{game_id}.{sponsor_id}"), ("object.version", "1"), ("entity.role", "sponsors"), ("entity.name", name), ("entity.species", "species.human"), ("entity.setup_phase", "5"), ("entity.sponsor.gold", document.get(prefix + ".gold", self.config.get("setup.phase5.sponsors.starting_gold", "100"))), ("entity.sponsor.gold_per_turn", self.config.get("setup.phase5.sponsors.gold_per_turn", "20")), ("entity.attributes.charisma", self.config.get("setup.phase5.sponsors.default_charisma", "10"))]
            self._write(folder / f"{sponsor_id}.txt", snapshot)
            for relative, group in (("skills.txt", "skills"), ("personality/facets.txt", "personality.facets"), ("personality/values.txt", "personality.values"), ("effective/stats.txt", "effective.stats"), ("effective/bonuses.txt", "effective.bonuses"), ("traits.txt", "traits"), ("statuses.txt", "statuses")):
                self._write(folder / relative, [*common, ("object.id", f"save.{game_id}.{sponsor_id}.{group}"), ("save.entity.data_group", group)])
            self._write_equalized_groups(game_id, f"entity.{game_id}.{sponsor_id}", "sponsors", folder)

    def _apply_mentor_bonuses(self, game_id, document):
        # Keep mentor bonuses as their own data, separate from the source character snapshots.
        for sector_number, sector in enumerate(self.saves.load_sectors(game_id), 1):
            matching = next((e for e in document.entries if e.tag == f"phase.entry.{sector_number:03d}.attribute"), None)
            attribute = matching.value if matching else ""
            if not attribute: continue
            for entity_id in sector["members"]:
                folder = self._entity_folder(game_id, entity_id)
                bonus_path = folder / "effective" / "bonuses.txt"
                amount = float(self.config.get("setup.phase4.attribute_bonus", "1"))
                records = [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{entity_id}.effective.bonuses"), ("object.version", "1"), ("save.entity.source_id", entity_id), ("save.entity.data_group", "effective.bonuses"), (f"entity.attributes.{attribute}.bonus.mentor", str(amount))]
                self._write(bonus_path, records)
                _, source = self._entity_snapshot(folder, entity_id)
                if source:
                    stats = [("object.type", "saved_entity_data"), ("object.id", f"save.{game_id}.{entity_id}.effective.stats"), ("object.version", "1"), ("save.entity.source_id", entity_id), ("save.entity.data_group", "effective.stats")]
                    for name in self.registries.get_registered_entries("attributes"):
                        raw = source.get(f"entity.attributes.{name}", "0")
                        try: value = float(raw)
                        except ValueError: value = 0
                        if name == attribute: value += amount
                        stats.append((f"entity.attributes.{name}", str(int(value)) if value.is_integer() else str(value)))
                    self._write(folder / "effective" / "stats.txt", stats)
