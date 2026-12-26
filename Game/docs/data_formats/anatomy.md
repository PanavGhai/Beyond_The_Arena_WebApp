# Anatomy definitions and destruction behavior

Reusable body-part definitions are registered in `data/registries/anatomy/body_parts.txt` and stored in `data/definitions/anatomy/body_parts/`. Species reference those registered keys in `data/definitions/species/`; the registry never contains per-creature instances.

## Body-part definition tags

All values are quoted strings in the normal tag format. Common fields are `body_part.name`, `base_hp`, `hp_multiplier`, `internal`, `vital`, `instant_death_on_loss`, `movement_multiplier`, `bleed_chance`, `pain_sensitivity`, and `enabled`.

Parent compatibility and destruction are data-driven:

```text
body_part.requires_parent,"true"
body_part.allowed_parent_type,"head"
body_part.destruction_type,"cascade"
```

`allowed_parent_type` may repeat to allow more than one parent type. When `requires_parent` is true, species anatomy must attach this part to an instance whose type is listed. If no allowed-parent tags are set, the definition does not restrict its parent type. Existing definitions default to `cascade` for compatibility.

`destruction_type` supports:

- `cascade`: destroying this instance destroys its descendants recursively.
- `detach_children`: destroy this instance but detach its direct children by clearing their parent links; descendants remain attached to those children.

Every part definition currently declares `cascade`. A species can override one instance with `species.body_parts.<instance>.destruction_type`; the same values are validated and stored in runtime state.

For a segmented snake, a species can parent torso segment 002 to 001, 003 to 002, and so on. The torso definition's default cascade removes later segments when an earlier one is destroyed; a per-instance override can change an individual segment's behavior. No snake-specific engine rule is needed.

## Current reusable additions

The registry now includes `muzzle`, `teeth`, `claws`, `paw`, `horn`, `antenna`, `stinger`, and `mandible`, in addition to existing parts. Teeth and claws are individual instances, so species can define multiple teeth/claws with unique instance names. Paw accepts arm or leg parents; claws accept paw; teeth accept muzzle or mandible. Muzzle, horn, and antenna accept head; stinger accepts torso; mandible accepts head.

Their HP and physical probabilities are reusable balancing defaults, not species-specific constants. Species can apply per-instance `species.body_parts.<instance>.hp_multiplier`; global species scaling remains `species.hp_multiplier`.

## Runtime behavior

`AnatomyLoader` resolves definitions, checks numeric ranges, required/allowed parents, missing links, and parent cycles. `AnatomyState` builds runtime instances and stores the resolved `destruction_type` on each instance for stable save/load behavior. Legacy runtime data without this field defaults to cascade. Destroying a part applies its destruction behavior, then checks instant-death flags and configured vitality groups. Body-part HP remains separate from overall character HP.
