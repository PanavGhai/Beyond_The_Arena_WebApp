
from pathlib import Path
import re

from flask import Blueprint, render_template, request, abort, url_for, send_from_directory, redirect, jsonify

from engine.registries.registry_manager import RegistryManager
from engine.compendium.compendium_reader import CompendiumReader
from engine.maps import ArenaRenderer
from engine.character_creation.service import CharacterCreationService
from engine.parsing.tag_parser import parse_file, TagParserError
from engine.saves import GameSaveManager
from engine.setup_phases import SetupPhaseManager
from engine.anatomy.definitions import AnatomyLoader

main_bp = Blueprint("main", __name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def read_tag_file(file_path):
    """Read a tag-value .txt definition into a dictionary."""

    data = {}

    with file_path.open("r", encoding="utf-8-sig") as file:
        for line in file:
            line = line.strip()

            # Ignore blank lines and comments.
            if not line or line.startswith("#"):
                continue

            if "," not in line:
                continue

            tag, value = line.split(",", 1)

            tag = tag.strip()
            value = value.strip().strip('"')

            data[tag] = value

    return data


def load_entity_categories():
    """Load registered entity categories and their entity files."""

    registry_path = (
        PROJECT_ROOT
        / "data"
        / "registries"
        / "entities"
        / "roles.txt"
    )

    entities_root = (
        PROJECT_ROOT
        / "data"
        / "compendium"
        / "entities"
    )

    categories = []

    if not registry_path.exists():
        return categories

    registered_types = []

    with registry_path.open("r", encoding="utf-8-sig") as file:
        for line in file:
            line = line.strip()

            if not line or line.startswith("#") or "," not in line:
                continue

            tag, value = line.split(",", 1)

            if not tag.strip().startswith("entity.role."):
                continue

            folder_name = value.strip().strip('"')

            if folder_name and folder_name not in registered_types:
                registered_types.append(folder_name)

    for folder_name in registered_types:

        category_folder = entities_root / folder_name

        entities = []

        for file_path in sorted(category_folder.glob("*.txt")):

            data = read_tag_file(file_path)

            # Only load actual entity definitions.
            if data.get("object.type") != "entity":
                continue

            name = data.get("entity.name", file_path.stem)

            entity = {
                "id": data.get("object.id", file_path.stem),
                "name": name,
                "nickname": data.get("entity.nickname", ""),
                "role": data.get("entity.role", ""),
                "species": data.get("entity.species", ""),
                "age": data.get("entity.age", ""),
                "portrait_url": data.get("entity.portrait_url", ""),
                "description": data.get("entity.description", ""),
            }

            entities.append(entity)

        categories.append({
            "id": folder_name,
            "name": folder_name.replace("_", " ").title(),
            "count": len(entities),
            "entities": entities,
        })

    return categories


@main_bp.route("/")
def index():
    return render_template("index.html")

# ==========================================
# COMPENDIUM
# ==========================================

@main_bp.route("/compendium")
def compendium():

    registries = RegistryManager(PROJECT_ROOT)

    reader = CompendiumReader(
        PROJECT_ROOT,
        registries
    )

    compendium_data = reader.load_all()

    selected_category = request.args.get("category", "")

    if selected_category:
        compendium_data["entities"] = [
            entity
            for entity in compendium_data["entities"]
            if entity["category_id"] == selected_category
        ]

    return render_template(
        "compendium.html",
        **compendium_data,
        selected_category=selected_category
    )


@main_bp.route("/character/create", methods=["GET", "POST"], endpoint="create_character")
def create_character():
    service = CharacterCreationService(PROJECT_ROOT)
    form_data = request.form.to_dict() if request.method == "POST" else {}
    errors = []
    if request.method == "POST":
        saved_path, report = service.save(request.form)
        if report.valid and saved_path:
            return redirect(url_for(
                "main.character_sheet",
                role=request.form.get("role", ""),
                character_file=saved_path.stem,
            ))
        errors = report.errors

    roles = service.references["roles"]
    default_role = form_data.get("role") or next(
        (item["id"] for item in roles if item["id"] == "tributes"),
        roles[0]["id"] if roles else "",
    )
    locked_species = service.references["settings"].get(
        f"character_creation.role_species.{default_role}", ""
    )
    default_species = form_data.get("species") or locked_species or (
        service.references["species"][0]["id"] if service.references["species"] else ""
    )
    return render_template(
        "character_creator.html",
        references=service.references,
        settings=service.references["settings"],
        form_data=form_data,
        errors=errors,
        default_role=default_role,
        default_species=default_species,
    )


@main_bp.route("/character/<role>/<character_file>", endpoint="character_sheet")
def character_sheet(role, character_file):
    service = CharacterCreationService(PROJECT_ROOT)
    roles = service.registries.get_registered_entries("roles")
    folder = roles.get(role)
    if not folder or not folder.replace("_", "").isalnum():
        abort(404)
    category_root = (PROJECT_ROOT / "data" / "compendium" / "entities" / folder).resolve()
    character_path = (category_root / f"{character_file}.txt").resolve()
    if character_path.parent != category_root or not character_path.is_file():
        abort(404)
    document = parse_file(character_path)
    if document.get("object.type") != "entity" or document.get("entity.role") != role:
        abort(404)
    return render_template("character_sheet.html", character=service.sheet_data(character_path))


# ==========================================
# TAG-DRIVEN ARENA PAGES
# ==========================================

def arena_renderer():
    return ArenaRenderer(
        PROJECT_ROOT,
        asset_url=lambda name: url_for("main.game_asset", filename=name),
    )


# ==========================================
# TAG-BASED GAME SETUP SAVES
# ==========================================

def game_save_manager():
    return GameSaveManager(PROJECT_ROOT)


def setup_phase_manager(manager=None):
    manager = manager or game_save_manager()
    return SetupPhaseManager(PROJECT_ROOT, manager, arena_renderer())


@main_bp.route("/play")
def play():
    manager = game_save_manager()
    saves = manager.list_saves()
    return render_template(
        "game_saves.html",
        saves=saves,
        save_count=len(saves),
        save_limit=manager.save_limit,
        message=request.args.get("message", ""),
        character_count=len(manager.available_tributes("")),
    )


@main_bp.route("/play/new", methods=["POST"])
def create_game_save():
    manager = game_save_manager()
    try:
        game = manager.create_save(request.form.get("game_name", ""))
    except ValueError as error:
        saves = manager.list_saves()
        return render_template(
            "game_saves.html", saves=saves, save_count=len(saves),
            save_limit=manager.save_limit, message=str(error),
            character_count=len(manager.available_tributes("")),
        ), 400
    renderer = arena_renderer()
    arenas = renderer.list_arenas()
    preferred = manager.config.get("game_setup.default_arena", "")
    default_arena = next((item for item in arenas if item["id"] == preferred), None)
    if default_arena is None and arenas:
        default_arena = arenas[0]
    if default_arena:
        preview = renderer.render_map(default_arena["id"])
        manager.choose_map(game["id"], default_arena["id"], preview["seed"])
        return redirect(url_for("main.game_sectors", game_id=game["id"]))
    return redirect(url_for("main.game_map_selection", game_id=game["id"]))


@main_bp.route("/play/<game_id>/open", methods=["POST"])
def open_game_save(game_id):
    manager = game_save_manager()
    game = manager.load_save(game_id)
    if not game:
        abort(404)
    if game["status"] in ("in_game", "complete"):
        return redirect(url_for("main.game_play", game_id=game_id))
    if not game["map_id"]:
        return redirect(url_for("main.game_map_selection", game_id=game_id))
    return redirect(url_for("main.game_sectors", game_id=game_id))


@main_bp.route("/play/<game_id>/delete", methods=["POST"])
def delete_game_save(game_id):
    manager = game_save_manager()
    if not manager.delete_save(game_id):
        abort(404)
    return redirect(url_for("main.play", message="Save deleted."))


@main_bp.route("/play/<game_id>/map", methods=["GET", "POST"])
def game_map_selection(game_id):
    manager = game_save_manager()
    game = manager.load_save(game_id)
    if not game:
        abort(404)
    renderer = arena_renderer()
    if request.method == "POST":
        map_id = request.form.get("map_id", "").strip()
        raw_seed = request.form.get("seed", "").strip()
        try:
            preview = renderer.render_map(map_id, raw_seed or None)
            manager.choose_map(game_id, map_id, preview["seed"])
        except KeyError:
            abort(404)
        except ValueError as error:
            return redirect(url_for("main.game_map_selection", game_id=game_id, message=str(error)))
        return redirect(url_for("main.game_sectors", game_id=game_id))

    arenas = []
    for item in renderer.list_arenas():
        arena = dict(item)
        arena["preview"] = renderer.render_map(item["id"])
        arenas.append(arena)
    return render_template(
        "arenas.html", arenas=arenas, selection_mode=True, game=game,
        message=request.args.get("message", ""),
    )


@main_bp.route("/play/<game_id>/sectors", methods=["GET", "POST"])
def game_sectors(game_id):
    manager = game_save_manager()
    game = manager.load_save(game_id)
    if not game:
        abort(404)
    if not game["map_id"]:
        return redirect(url_for("main.game_map_selection", game_id=game_id))

    renderer = arena_renderer()
    selected_map = renderer.render_map(game["map_id"], game["map_seed"] or None)
    arenas = renderer.list_arenas()
    tributes = manager.available_tributes(game_id)
    limits = manager.setup_limits()
    errors = []
    message = request.args.get("message", "")
    if request.method == "POST":
        try:
            sectors = manager.sectors_from_form(request.form)
            previous_sectors = manager.load_sectors(game_id)
            previous_members = [item["members"] for item in previous_sectors]
            next_members = [item["members"] for item in sectors]
            if previous_sectors and previous_members != next_members:
                phase_manager = setup_phase_manager(manager)
                if any(item["confirmed"] or item["preview"] for item in phase_manager.progress(game_id)):
                    phase_manager.reset_from(game_id, 2)
            map_id = request.form.get("map_id", game["map_id"]).strip()
            map_seed = request.form.get("map_seed", game["map_seed"]).strip()
            map_locked = request.form.get("map_locked", "false").strip().lower() in ("true", "1", "yes")
            preview = renderer.render_map(map_id, map_seed or None)
            manager.choose_map(game_id, map_id, preview["seed"], locked=map_locked)
            manager.save_sectors(game_id, sectors)
            if request.accept_mimetypes.best == "application/json":
                tributes_by_id = {
                    tribute["id"]: tribute for tribute in manager.available_tributes(game_id)
                }
                saved_sectors = [{
                    "number": index,
                    "name": sector.get("name") or f"{limits['sector_label']} {index}",
                    "members": [{
                        "id": member_id,
                        "name": tributes_by_id[member_id]["name"],
                        "nickname": tributes_by_id[member_id]["nickname"],
                    } for member_id in sector["members"]],
                } for index, sector in enumerate(sectors, start=1)]
                return jsonify({"saved": True, "message": "Sectors saved.", "sectors": saved_sectors})
            return redirect(url_for("main.game_sectors", game_id=game_id, message="Sector setup saved."))
        except (KeyError, ValueError) as error:
            if request.accept_mimetypes.best == "application/json":
                return jsonify({"saved": False, "error": str(error)}), 400
            errors.append(str(error))
            try:
                sectors = manager.sectors_from_form(request.form)
            except ValueError:
                sectors = manager.initial_sectors(game_id, len(tributes))
            sector_count_value = request.form.get("sector_count", str(len(sectors)))
    else:
        sectors = manager.initial_sectors(game_id, len(tributes))
        sector_count_value = str(len(sectors))

    phase_manager = setup_phase_manager(manager)
    return render_template(
        "game_sectors.html", game=game, selected_map=selected_map, arenas=arenas,
        sectors=sectors, sector_count_value=sector_count_value,
        tributes=tributes, limits=limits, errors=errors, message=message,
        setup_phases=phase_manager.progress(game_id),
        turn_order=phase_manager.turn_order(),
        has_mentors=bool(manager.available_role_entities("mentors")),
        late_arrival_count=int(phase_manager.config.get("setup.phase2.future_arrival_placeholders", "2")),
    )


@main_bp.route("/play/<game_id>/setup-phase/<int:phase>/roll", methods=["POST"])
def roll_setup_phase(game_id, phase):
    manager = game_save_manager()
    if not manager.load_save(game_id):
        abort(404)
    options = request.get_json(silent=True) or request.form
    try:
        result = setup_phase_manager(manager).roll(game_id, phase, options)
        return jsonify(result)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@main_bp.route("/play/<game_id>/setup-phase/<int:phase>/confirm", methods=["POST"])
def confirm_setup_phase(game_id, phase):
    manager = game_save_manager()
    if not manager.load_save(game_id):
        abort(404)
    try:
        phase_service = setup_phase_manager(manager)
        phases = phase_service.confirm(game_id, phase)
        return jsonify({"confirmed": True, "phases": phases, "message": f"{phase_service.TITLES[phase]} confirmed."})
    except (ValueError, KeyError) as error:
        return jsonify({"confirmed": False, "error": str(error)}), 400


@main_bp.route("/play/<game_id>/setup-phase/<int:phase>/reset", methods=["POST"])
def reset_setup_phase(game_id, phase):
    manager = game_save_manager()
    if not manager.load_save(game_id):
        abort(404)
    try:
        phases = setup_phase_manager(manager).reset_from(game_id, phase)
        return jsonify({"reset": True, "phases": phases})
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@main_bp.route("/play/<game_id>/start", methods=["POST"])
def start_game(game_id):
    manager = game_save_manager()
    game = manager.load_save(game_id)
    if not game:
        abort(404)
    phase_service = setup_phase_manager(manager)
    phases = phase_service.progress(game_id)
    if not all(item["confirmed"] for item in phases):
        return jsonify({"error": "Confirm every setup phase before starting."}), 400
    phase_service.initialize_player_needs(game_id)
    manager._replace_save_tags(game_id, {"save.status": "in_game", "save.updated_at": manager._timestamp()})
    return jsonify({"started": True, "url": url_for("main.game_play", game_id=game_id)})


@main_bp.route("/play/<game_id>/game")
def game_play(game_id):
    manager = game_save_manager()
    game = manager.load_save(game_id)
    if not game:
        abort(404)
    if game["status"] not in ("in_game", "complete"):
        return redirect(url_for("main.game_sectors", game_id=game_id))
    renderer = arena_renderer()
    selected_map = renderer.render_map(game["map_id"], game["map_seed"] or None)
    phase_service = setup_phase_manager(manager)
    phase_service.initialize_player_needs(game_id)
    phases = phase_service.progress(game_id)
    phase_results = {phase["id"]: phase["results"] for phase in phases}
    tribute_by_id = {item["id"]: item for item in manager.available_tributes(game_id)}
    tribute_lineup = []
    for sector in manager.load_sectors(game_id):
        for entity_id in sector["members"]:
            tribute = tribute_by_id.get(entity_id)
            if tribute:
                tribute_lineup.append({**tribute, "sector": sector["number"],
                                       "details": _game_tribute_details(manager, game_id, tribute),
                                       "kind": "tribute",
                                       "coordinate": _game_entity_coordinate(tribute)})
    tile_actors = [
        {"kind": item.get("kind", "npc"), "name": item.get("name", "Unknown actor"),
         "coordinate": item.get("coordinate", ""), "portrait_url": item.get("portrait_url", "")}
        for item in phase_results.get(2, [])
    ]
    tile_actors.extend(
        {"kind": "tribute", "name": tribute.get("name", "Tribute"),
         "coordinate": tribute.get("coordinate", ""), "portrait_url": tribute.get("portrait_url", "")}
        for tribute in tribute_lineup if tribute.get("coordinate")
    )
    for row in selected_map["grid"]:
        for cell in row:
            cell["actors"] = [actor for actor in tile_actors if actor["coordinate"] == cell["coordinate"]]
    initiative = []
    initiative.extend({"id": f"sponsor-{index}", "name": item.get("name", "Sponsor"),
                       "portrait_url": item.get("portrait_url", ""), "kind": "sponsor",
                       "detail": item.get("detail", "")} for index, item in enumerate(phase_results.get(5, [])))
    initiative.extend({"id": item["id"], "name": item["name"], "portrait_url": item.get("portrait_url", ""),
                       "kind": "tribute", "sector": item["sector"], "tribute_id": item["id"]}
                      for item in tribute_lineup)
    initiative.extend({"id": f"{item.get('kind', 'npc')}-{index}", "name": item.get("name", "Unknown actor"),
                       "portrait_url": item.get("portrait_url", ""), "kind": item.get("kind", "npc"),
                       "detail": item.get("coordinate", "")}
                      for kind in ("wildlife", "npc") for index, item in enumerate(phase_results.get(2, []))
                      if item.get("kind") == kind)
    initiative.extend({"id": f"future-{index}", "name": "Future arrival", "kind": "pending", "portrait_url": ""}
                      for index in range(int(phase_service.config.get("setup.phase2.future_arrival_placeholders", "2"))))
    return render_template("game_play.html", game=game, selected_map=selected_map,
                           sectors=manager.load_sectors(game_id), phases=phases,
                           spawns=phase_results.get(2, []), sponsors=phase_results.get(5, []),
                           loot=phase_results.get(3, []), tribute_lineup=tribute_lineup,
                           initiative=initiative)


def _game_entity_coordinate(entity):
    """Read the current position from a runtime tag file when one exists."""
    source = Path(entity.get("path", ""))
    folder = source.parent
    for path in folder.glob("*.txt"):
        try:
            document = parse_file(path)
        except (OSError, ValueError, TagParserError):
            continue
        coordinate = document.get("entity.position.coordinate", "")
        if coordinate:
            return coordinate
    return entity.get("coordinate", "")


def _game_tribute_details(manager, game_id, tribute):
    """Read one saved Tribute's tag files for the live inspection panel."""
    source = Path(tribute["path"])
    folder = source.parent
    original = parse_file(source)

    def values(path, prefix, family, name_tag):
        if not path.is_file():
            return []
        document = parse_file(path)
        result = []
        for entry in document.entries:
            if not entry.tag.startswith(prefix):
                continue
            key = entry.tag[len(prefix):]
            definition = manager.registries.get_definition(family, key)
            label = definition.get(name_tag, key.replace("_", " ").title()) if definition else key.replace("_", " ").title()
            result.append({"id": key, "label": label, "value": entry.value})
        return result

    identity = [{"label": label, "value": original.get(tag, "")}
                for label, tag in (("Species", "entity.species"), ("Age", "entity.age"),
                                   ("Gender", "entity.gender"))
                if original.get(tag)]
    attributes = values(folder / "effective" / "stats.txt", "entity.attributes.", "attributes", "attribute.name")
    skills = values(folder / "skills.txt", "entity.skills.", "skills", "skill.name")
    facet_doc = parse_file(folder / "personality" / "facets.txt")
    value_doc = parse_file(folder / "personality" / "values.txt")

    def personality_rows(document, prefix, base_prefix, family, name_tag):
        rows = []
        for entry in document.entries:
            if not entry.tag.startswith(prefix):
                continue
            key = entry.tag[len(prefix):]
            definition = manager.registries.get_definition(family, key)
            label = definition.get(name_tag, key.replace("_", " ").title()) if definition else key.replace("_", " ").title()
            rows.append({"id": key, "label": label, "value": entry.value,
                         "base": document.get(base_prefix + key, entry.value)})
        return rows

    facets = personality_rows(facet_doc, "entity.personality.facets.", "entity.personality.base.facets.", "facets", "facet.name")
    values_list = personality_rows(value_doc, "entity.personality.values.", "entity.personality.base.values.", "values", "value.name")
    bonuses_doc = parse_file(folder / "effective" / "bonuses.txt")
    bonuses = []
    for entry in bonuses_doc.entries:
        match = re.fullmatch(r"entity\.attributes\.(.+)\.bonus\.(.+)", entry.tag)
        if match:
            attribute_id, source_id = match.groups()
            definition = manager.registries.get_definition("attributes", attribute_id)
            label = definition.get("attribute.name", attribute_id.title()) if definition else attribute_id.title()
            bonuses.append({"label": f"{label} · {source_id.replace('_', ' ').title()}", "value": entry.value})
    statuses_doc = parse_file(folder / "statuses.txt")
    statuses = [{"label": entry.tag.replace("entity.", "").replace(".", " · ").replace("_", " ").title(), "value": entry.value}
                for entry in statuses_doc.entries if not entry.tag.startswith(("object.", "save.entity."))]
    trait_doc = parse_file(folder / "traits.txt")
    traits = []
    for entry in trait_doc.entries:
        if entry.tag.startswith("entity.traits.") and entry.tag.endswith(".id"):
            definition_id = entry.value
            definition = manager.registries.resolve_definition(definition_id)
            traits.append(definition.get("trait.name", definition_id.rsplit(".", 1)[-1].replace("_", " ").title())
                          if definition else definition_id.rsplit(".", 1)[-1].replace("_", " ").title())

    inventory = []
    inventory_path = folder / "inventory.txt"
    if inventory_path.is_file():
        inventory_doc = parse_file(inventory_path)
        inventory = [entry.value for entry in inventory_doc.entries
                     if entry.tag.startswith(("entity.inventory.item.", "save.inventory.item."))]

    map_doc = parse_file(folder / "map_knowledge.txt")
    matrix_rows = [row.value for row in map_doc.entries if row.tag.startswith("map.knowledge.matrix.row.")]
    known_tiles = sum(row.count("1") for row in matrix_rows)
    landmarks = []
    landmark_fields = {}
    for entry in map_doc.entries:
        match = re.fullmatch(r"map\.knowledge\.landmark\.(\d+)\.(id|name|coordinate)", entry.tag)
        if match:
            landmark_fields.setdefault(match.group(1), {})[match.group(2)] = entry.value
    for fields in landmark_fields.values():
        landmarks.append({"name": fields.get("name", fields.get("id", "Landmark")),
                          "coordinate": fields.get("coordinate", "Unknown")})
    stats_doc = parse_file(folder / "effective" / "stats.txt")
    max_hp = stats_doc.get("entity.health.hp_max", "Not initialized")
    current_hp = stats_doc.get("entity.health.hp_current", max_hp)
    stamina_max = stats_doc.get("entity.stamina.maximum", stats_doc.get("entity.stamina.max", "Not initialized"))
    stamina_current = stats_doc.get("entity.stamina.current", stamina_max)
    hunger_max = stats_doc.get("entity.hunger.maximum", "100")
    hunger_current = stats_doc.get("entity.hunger.current", hunger_max)
    thirst_max = stats_doc.get("entity.thirst.maximum", "100")
    thirst_current = stats_doc.get("entity.thirst.current", thirst_max)
    health_is_live = stats_doc.get("entity.health.hp_max") is not None
    species_id = original.get("entity.species", "")
    anatomy = []
    body_views = []
    try:
        anatomy_loader = AnatomyLoader(manager.registries)
        species = anatomy_loader.load_species(species_id)
        species_document = manager.registries.get_definition(
            "species", species_id.rsplit(".", 1)[-1])
        if max_hp == "Not initialized":
            max_hp = str(int(species.base_hp * species.population_default))
            current_hp = max_hp
        parent_by_id = {part.instance_id: part.parent_id for part in species.parts}
        depth_by_id = {}
        for part in species.parts:
            depth, ancestor = 0, part.parent_id
            while ancestor:
                depth += 1
                ancestor = parent_by_id.get(ancestor)
            depth_by_id[part.instance_id] = depth
        for part in sorted(species.parts, key=lambda item: depth_by_id[item.instance_id]):
            definition = anatomy_loader.load_part(part.part_type)
            part_hp = definition.base_hp * definition.hp_multiplier * part.hp_multiplier * species.hp_multiplier
            image_value = species_document.get(
                f"species.body_parts.{part.instance_id}.image", "") if species_document else ""
            image_path = Path(image_value.replace("\\", "/")) if image_value else None
            image_url = None
            if image_path and not image_path.is_absolute() and ".." not in image_path.parts:
                image_file = PROJECT_ROOT / "data" / "assets" / image_path
                if image_file.is_file():
                    image_url = url_for("main.game_asset", filename=image_path.as_posix())
            anatomy.append({"name": part.instance_id.replace("_", " ").title(),
                            "id": part.instance_id, "parent_id": part.parent_id,
                            "hp_current": part_hp, "hp_max": part_hp,
                            "hp_current_text": f"{part_hp:g}", "hp_max_text": f"{part_hp:g}",
                            "hp_percent": 100, "image_url": image_url,
                            "parent": part.parent_id.replace("_", " ").title() if part.parent_id else "None",
                            "vital": definition.vital, "internal": definition.internal, "injuries": [],
                            "layout_name": part.instance_id.replace("_", " ").title().replace("Left ", "L ").replace("Right ", "R ")})
        # The human uses explicit external/internal/alternate diagrams authored in its
        # species definition. Other species keep the generic anatomy grid.
        if species_id.rsplit(".", 1)[-1] == "human":
            species_definition = species_document
            anatomy_by_id = {part["id"]: part for part in anatomy}
            if species_definition:
                layout_part_ids = {
                    entry.value.strip() for entry in species_definition.entries
                    if re.fullmatch(r"species\.body_layout\.[^.]+\.cell\.\d+\.\d+", entry.tag)
                }
                for view_id, label in (("external", "External"), ("internal", "Internal"), ("alternate", "Alternate")):
                    try:
                        rows = int(species_definition.get(f"species.body_layout.{view_id}.rows", "0"))
                        columns = int(species_definition.get(f"species.body_layout.{view_id}.columns", "0"))
                    except ValueError:
                        continue
                    if rows < 1 or columns < 1:
                        continue
                    grid = [[{"row": row + 1, "column": column + 1, "part": None,
                              "subparts": [], "row_span": 1, "column_span": 1,
                              "covered": False}
                             for column in range(columns)] for row in range(rows)]
                    placed = {}
                    for entry in species_definition.entries:
                        match = re.fullmatch(
                            rf"species\.body_layout\.{view_id}\.cell\.(\d+)\.(\d+)", entry.tag
                        )
                        if not match:
                            continue
                        row, column = (int(value) - 1 for value in match.groups())
                        part = anatomy_by_id.get(entry.value.strip())
                        if part and 0 <= row < rows and 0 <= column < columns:
                            try:
                                row_span = int(species_definition.get(
                                    f"species.body_layout.{view_id}.span.{part['id']}.rows", "1"))
                                column_span = int(species_definition.get(
                                    f"species.body_layout.{view_id}.span.{part['id']}.columns", "1"))
                            except ValueError:
                                row_span = column_span = 1
                            if (row_span < 1 or column_span < 1 or row + row_span > rows
                                    or column + column_span > columns):
                                continue
                            covered_cells = [grid[r][c]
                                             for r in range(row, row + row_span)
                                             for c in range(column, column + column_span)]
                            if any(cell["covered"] or cell["part"] for cell in covered_cells):
                                continue
                            cell = grid[row][column]
                            cell.update(part=part, subparts=[], row_span=row_span,
                                        column_span=column_span)
                            for r in range(row, row + row_span):
                                for c in range(column, column + column_span):
                                    if r != row or c != column:
                                        grid[r][c]["covered"] = True
                            placed[part["id"]] = cell
                    for part in anatomy:
                        parent_cell = placed.get(part["parent_id"])
                        if (part["id"] not in placed and part["id"] not in layout_part_ids
                                and parent_cell and part["internal"] == (view_id == "internal")):
                            parent_cell["subparts"].append(part)
                    body_views.append({"id": view_id, "label": label, "rows": rows,
                                       "columns": columns, "grid": grid})
    except (ValueError, KeyError):
        pass
    matrix_columns = int(map_doc.get("map.knowledge.columns", "0") or 0)
    return {"identity": identity, "attributes": attributes, "skills": skills, "facets": facets,
            "values": values_list, "bonuses": bonuses, "statuses": statuses, "traits": traits,
            "inventory": inventory,
            "anatomy": anatomy, "body_views": body_views,
            "max_hp": max_hp, "current_hp": current_hp,
            "stamina_max": stamina_max, "stamina_current": stamina_current,
            "hunger_max": hunger_max, "hunger_current": hunger_current,
            "thirst_max": thirst_max, "thirst_current": thirst_current,
            "health_is_live": health_is_live,
            "known_tiles": known_tiles, "known_landmarks": map_doc.get("map.knowledge.landmarks.count", "0"),
            "map_dimensions": f"{map_doc.get('map.knowledge.rows', '?')} × {map_doc.get('map.knowledge.columns', '?')}",
            "map_columns": matrix_columns, "map_matrix": matrix_rows, "landmarks": landmarks}


@main_bp.route("/play/<game_id>/map-preview")
def game_map_preview(game_id):
    manager = game_save_manager()
    if not manager.load_save(game_id):
        abort(404)
    map_id = request.args.get("map_id", "").strip()
    seed = request.args.get("seed", "").strip()
    try:
        rendered = arena_renderer().render_map(map_id, seed or None)
    except KeyError:
        abort(404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({
        "id": rendered["id"], "name": rendered["name"],
        "rows": rendered["rows"], "columns": rendered["columns"],
        "seed": rendered["seed"], "grid_rows": rendered["grid_rows"],
        "grid_columns": rendered["grid_columns"],
        "border_width": rendered["border_width"],
        "border_type": rendered["edge_region"]["type"] if rendered["edge_region"] else "",
        "grid": [[{
            "coordinate": cell["coordinate"], "playable": cell["playable"],
            "color": cell["terrain_color"], "image": cell["terrain_image_url"],
            "terrain": cell["terrain_name"], "region": cell["region_name"],
            "location": cell["location_name"],
            "special": cell["special"]["name"] if cell["special"] else "",
            "symbol": cell["special"].get("symbol", "◆") if cell["special"] else "",
        } for cell in row] for row in rendered["grid"]],
    })


@main_bp.route("/play/<game_id>/map-lock", methods=["POST"])
def game_map_lock(game_id):
    manager = game_save_manager()
    game = manager.load_save(game_id)
    if not game:
        abort(404)
    map_id = request.form.get("map_id", "").strip()
    seed = request.form.get("seed", "").strip()
    locked = request.form.get("locked", "").strip().lower()
    if locked not in ("true", "false"):
        return jsonify({"error": "Choose whether to lock or unlock the map."}), 400
    try:
        rendered = arena_renderer().render_map(map_id, seed or None)
        changed = map_id != game["map_id"] or str(rendered["seed"]) != str(game["map_seed"])
        if changed:
            phases = setup_phase_manager(manager).progress(game_id)
            if any(item["confirmed"] or item["preview"] for item in phases):
                setup_phase_manager(manager).reset_from(game_id, 2)
        manager.choose_map(game_id, map_id, rendered["seed"], locked=locked == "true")
    except KeyError:
        abort(404)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"map_id": map_id, "seed": rendered["seed"], "locked": locked == "true"})


@main_bp.route("/arenas")
def arenas_page():
    renderer = arena_renderer()
    arenas = []
    for item in renderer.list_arenas():
        arena = dict(item)
        arena["preview"] = renderer.render_map(item["id"])
        arenas.append(arena)
    return render_template("arenas.html", arenas=arenas)


@main_bp.route("/map/<map_id>")
def map_page(map_id):
    renderer = arena_renderer()
    maps = renderer.list_arenas()
    try:
        seed_override = None
        raw_seed = request.args.get("seed", "").strip()
        if raw_seed:
            seed_override = raw_seed
        selected_map = renderer.render_map(map_id, seed_override)
    except KeyError:
        abort(404)
    except ValueError as error:
        abort(400, description=str(error))
    return render_template(
        "map.html",
        maps=maps,
        selected_map=selected_map,
        setup_mode=False,
        current_map_confirmed=False,
        message=request.args.get("message", ""),
    )



@main_bp.route("/assets/<path:filename>")
def game_asset(filename):
    """Serve game data assets separately from website static files."""
    asset_root = PROJECT_ROOT / "data" / "assets"
    return send_from_directory(asset_root, filename)
