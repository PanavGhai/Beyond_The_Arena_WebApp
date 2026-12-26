# Species definitions

Species are registered in `data/registries/species/species.txt` and defined under `data/definitions/species/`. They reference reusable registered body-part types and declare named instances with parent links.

## Core tags

```text
object.type,"species"
object.id,"definition.species.example"
object.version,"1"
species.name,"Example"
species.base_hp,"200"
species.hp_multiplier,"1.0"
species.body_parts.torso.type,"torso"
species.body_parts.head.type,"head"
species.body_parts.head.parent,"torso"
```

`species.base_hp` is the overall character HP source. `species.hp_multiplier` scales individual body-part HP, calculated as body-part base HP × definition multiplier × instance multiplier × species multiplier. The current human and Ashen Titan base HP values are the sums of their body-part base HP values: 376 and 436. Endurance scaling and milestones have not yet been implemented.

Each `species.body_parts.<instance>` has a registered `.type`, optional `.parent`, and optional `.hp_multiplier`. Instance IDs are species data, not global definitions. Parent links must resolve, satisfy any body-part `allowed_parent_type` rules, and contain no cycles. See [anatomy definitions](anatomy.md) for destruction and attachment rules.

Population is optional and generic. `species.population.mode` accepts `single` (default), `aggregate`, or `swarm`; `species.population.default_count` sets the runtime starting count. Aggregate and swarm anatomy HP and overall base HP scale by this count. Runtime state tracks current and maximum population, and `AnatomyState.remove_population(count)` reduces it and marks the entity dead at zero. Old saves default to one individual.

The Wasp Swarm definition has 20 members and `species.base_hp,"128.4"` per wasp, producing 2,568 aggregate overall base HP under the current anatomy runtime. Its `species.population.hit_resolution,"one_member_per_hit"` and `species.population.member_damage,"instant_kill"` tags record the intended combat behavior: one successful hit removes one wasp, regardless of damage. Combat does not yet consume those two tags; when wired in, the swarm will take 20 successful hits to reach zero members. This makes member count its practical hit capacity even though anatomy/base HP is available for other calculations.

Vitality groups use repeated `species.vitality_groups.<group>.part` tags, plus fields such as `.death_condition`; references may target an instance ID or a body-part type. Supported conditions are `all_destroyed`, `any_destroyed`, `threshold_destroyed`, and `never`.

`AnatomyLoader` validates registered species and body-part definitions. Runtime state uses generated anatomy instances and remains separate from static species files.
