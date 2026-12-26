# Data families awaiting implementation

Unused zero-byte registry placeholders were removed after checking current loaders and direct readers. Add a registry only when a system needs it. Item definitions and tags are documented in [items.md](items.md).

## Active formats

Map arena definitions are now documented in [maps.md](maps.md) and stored under `data/definitions/maps/arenas/`. The map arena registry is `data/registries/maps/arenas.txt`.

The empty `data/registries/options/districts.txt` was removed. Sectors are generated per game save and stored in `sectors.txt`; they are not a character identity option registry.

Anatomy and species registries are now populated and documented in [anatomy.md](anatomy.md) and [species.md](species.md).

Map disasters, area patterns, and reusable map overlays are now populated and documented in [disasters.md](disasters.md). Gameplay turn-loop integration and physical tile/structure/resource effects remain dependent on the future simulation runtime.

