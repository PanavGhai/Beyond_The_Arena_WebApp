# Data format guides

These guides describe the formats evidenced by the current project files and engine code. The `.txt` data uses CSV-style tag/value lines; the guides distinguish what parses from what validates or renders. Unused zero-byte registry placeholders have been removed. The remaining planned-family guide describes systems that need implementation; create registries when those systems are built.

## Guides

- [Universal tags and metadata](universal_format.md)
- [Registries and references](registries.md)
- [Entities and tribute sheets](entities.md)
- [Arenas, regions, locations, and tiles](maps.md)
- [Map disasters and overlays](disasters.md)
- [Game saves, entity layouts, and Sectors](game_saves.md)
- [Items, tags, recipes, and loot](items.md)
- [Species definitions](species.md)
- [Anatomy definitions](anatomy.md)
- [Validation and implementation status](validation.md)
- [Families awaiting data](planned_families.md)

Per-family placeholders with a scoped regeneration prompt are in [`planned/`](planned/): actions, capabilities, classifications, conditions, effects, events, factions, injuries, options, relationships, statuses, traits, and arenas.

## Current data inventory

The previous full inventory counted 468 TXT data files, including empty placeholders. This update added 51 registered item definitions and removed 33 unused empty registries. The item catalogue now contains 86 definitions; other family counts remain from the earlier inspection.

## Authority

Examples and support statements are based on `engine/parsing/`, `engine/registries/`, `engine/validation/`, `engine/maps/arena_renderer.py`, and the data currently present. The older [`Parsing_System.md`](../Parsing_System.md) overlaps but should be checked against current code where it differs.
