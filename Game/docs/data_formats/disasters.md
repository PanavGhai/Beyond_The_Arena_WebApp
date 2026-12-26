# Map disasters and overlays

Disasters are registered engine data, independent from Flask routes and ordinary events. The current gameplay loop is not implemented; `DisasterResolver.resolve_turn(world, turn)` is the engine entry point for a future turn phase.

## Registries and definitions

- Disaster registry: `data/registries/disasters/disasters.txt`
- Disaster definitions: `data/definitions/disasters/`
- Area-pattern registry: `data/registries/area_patterns/area_patterns.txt`
- Area-pattern definitions: `data/definitions/area_patterns/`
- Reusable map-overlay registry: `data/registries/maps/overlays.txt`
- Overlay definitions: `data/definitions/maps/overlays/`

Registry tags point to full definition IDs. Definitions own their properties. The registry families are loaded additively by `RegistryManager`.

## Arena chance and disaster pool

Every arena definition under `data/definitions/maps/arenas/` has a map-specific `arena.disaster.chance` from `0` through `1`. It is rolled once per simulation turn before selecting a disaster. The current examples use `0.05` (5%) as an editable starting value.

Add a disaster to an arena's pool by listing its registered definition ID and assigning a relative weight:

```text
arena.disaster,"definition.disaster.wildfire"
arena.disaster.wildfire.weight,"4"
```

The resolver only considers listed disasters. An omitted disaster cannot occur on that map. Weight `0` disables a listed disaster; positive weights are relative and are not percentages. A custom chaos arena can list every registered disaster and give them high weights without code changes. The examples include wildfire in forest and desert arenas and omit it from cold arenas.

Optional per-map controls include `arena.disaster.<id>.enabled`, `arena.disaster.<id>.origin.tile_id`, `arena.disaster.<id>.origin.terrain_type`, `arena.disaster.<id>.origin.region_type`, and `arena.disaster.<id>.origin.tile_property.<property>`. These override the corresponding origin filters from the disaster definition when supplied.

## Disaster definitions

Definitions use `object.type,"disaster"`, a `disaster.area_pattern` reference, optional `disaster.enabled`, and repeatable origin filters such as `disaster.origin.tile_id`, `disaster.origin.terrain_type`, `disaster.origin.region_type`, and `disaster.origin.tile_property.<property>`. Values in one filter list are alternatives; different filter kinds must all match. An arena-specific filter list replaces that definition's list for the same filter.

Effects are indexed groups so a disaster can have several:

```text
disaster.effect.001.type,"tile_overlay"
disaster.effect.001.overlay,"definition.map.overlay.fire"
disaster.effect.001.duration_turns,"4"
disaster.effect.002.type,"occupant_damage"
disaster.effect.002.amount,"18"
disaster.effect.002.damage_type,"fire"
```

Supported effect types are `tile_overlay` and `occupant_damage`. A zero overlay duration means persistent. Overlay `stack_policy` supports `refresh` (default), `stack`, and `ignore`; different overlay IDs remain layered together. Occupant damage is sent through the optional engine callback; without a gameplay callback, it is held in `WorldState.pending_occupant_effects` for a later runtime adapter and is not yet applied to anatomy.

## Area patterns

`area_pattern.shape` supports `circle`, `square`, `diamond`, `horizontal_line`, `vertical_line`, `cross`, `random_cluster`, and `custom_offsets`. Radius, line length, cluster size, and custom offsets are tags on the pattern definition. Custom offsets use repeated signed `row,column` strings relative to the origin. Coordinates use the map's 1-based row/column system. Out-of-bounds coordinates are clipped; wrapping is not performed.

## Overlay layers and live state

Overlay definitions provide `overlay.name`, `overlay.color`, `overlay.image`, and `overlay.z_index`. Multiple active overlays can occupy one tile; rendering orders them by z-index then ID. Overlay image paths resolve under `data/assets/`; for example, `overlays/fire.svg` resolves to `data/assets/overlays/fire.svg` and is served by the game's `/assets/` route.

During a game, active overlays are stored in that save's `world/map_state.txt` as tag-value entries keyed by tile coordinate and overlay index. Each entry records the overlay definition ID, source disaster, start turn, and expiry turn. The map renderer accepts these live overlays separately from generated arena terrain, so the base map definition and tile data remain unchanged. Disaster history is appended to `history/disasters.txt` in the same save.

## Engine use and current limits

Construct a `WorldState` from an `ArenaRenderer` result, attach occupants by playable coordinate, then call `DisasterResolver.resolve_turn(world, turn)` once per simulation turn with a deterministic `random.Random` instance. Supply `save_directory` to persist overlays and history. `MapStateStore.build_world(rendered_map, registries, turn)` rebuilds the generated terrain and applies active overlays from the matching map ID and seed. Pass those overlays to `ArenaRenderer.render_map(..., runtime_overlays=...)` to display them.

The resolver does not create map tiles and does not wrap at edges. It clips patterns to valid playable coordinates. The project does not yet have a live turn loop, general tile-condition mechanics, or gameplay occupant-damage adapter; overlays are saved and rendered now, while physical terrain/structure/resource destruction and applying occupant damage require those runtime systems.
