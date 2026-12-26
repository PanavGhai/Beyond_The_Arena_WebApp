# Item definitions, tags, and workflow

Item definitions use the universal line-oriented tag/value format. Keys and values are strings; item data does not use JSON.

## Where item data lives

- Definitions: `data/definitions/items/<item_id>.txt`
- Authoritative registry: `data/registries/items/items.txt`
- Arena setup loot weights: `data/definitions/setup_pools/loot_<climate>.txt`
- Runtime loot filtering: `engine/setup_phases.py`

The RegistryManager loads only `data/registries/items/items.txt` for items. Empty category registry placeholders were removed after confirming no loader uses them. An item can have several function tags, such as tool and weapon.

Item instances, crafting execution, armor protection, shield blocking, and event resolution are not implemented yet. Recipe, durability, effect, armor, and event fields below provide data for those systems.

## Required fields

Every item definition needs:

```text
object.type,"item"
object.id,"definition.item.<item_id>"
object.version,"1"
item.name,"Display name"
item.description,"Short description"
item.cost.gold,"100"
item.weight_kg,"1.25"
item.tag.rarity.common,"true"
```

Every item must have cost, weight, and exactly one rarity tag. Supported suffixes are `common`, `uncommon`, `rare`, `epic`, and `legendary`. Zero cost or weight is allowed when intended, as with Sector Tokens. Cost is a sponsor-market value; it does not set loot probability.

## Tags

All values are strings. Boolean tags use `"true"`.

| Tag | Meaning |
|---|---|
| `item.tag.resource` | Material or naturally gathered/hunted item. Ordinary setup loot excludes it unless it also has `rare_resource`. |
| `item.tag.rare_resource` | Resource eligible for loot only when explicitly weighted in a map pool. |
| `item.tag.weapon` | Weapon classification. |
| `item.tag.tool` | Utility item; can coexist with weapon and other tags. |
| `item.tag.ammunition` | Ammunition; not selected alone, but compatible ammunition may attach to generated weapons. |
| `item.tag.food` / `item.tag.drink` | Food and drink consumables. |
| `item.tag.medical` | Medical item. |
| `item.tag.armor` / `item.tag.shield` | Worn protection layer / held blocking item. |
| `item.tag.trap` / `item.tag.explosive` | Trap or explosive classification for event handling. |
| `item.tag.special` | Special-purpose item. |
| `item.tag.currency` / `item.tag.collectible` | Economic item / end-game tally item. |
| `item.tag.container` | Provides carrying or storage capacity. |
| `item.tag.light_source` | Light source for events and visibility rules. |
| `item.tag.consumable` / `item.tag.reusable` | Used up on activation / intended to last across uses. |
| `item.tag.throwable` | Can be thrown as an action. |
| `item.tag.craftable` | Has recipe fields in its definition. |
| `item.tag.fundamental` | Existing weapon classification retained for compatible rules. |
| `item.tag.broken_high_tier` | Excludes intentionally overpowered gear from setup loot. |
| `item.tag.poisonous` | Poison hazard or poison-bearing item; event code determines its effect. |
| `item.tag.sponsor_only` | Always excluded from ordinary setup loot; reserved for sponsor offers or gifts. |
| `item.tag.loot_spawnable` | Permits ordinary setup loot when a map pool references the item. It does not make it spawn on every map. |
| `item.tag.crux_only` | Marks an item for The Crux; current setup loot does not implement location-specific placement. |
| `item.tag.rarity.<tier>` | One required rarity tag: common, uncommon, rare, epic, or legendary. |
| `item.tag.damage.bashing`, `piercing`, `slashing` | Weapon damage classifications. An item may have multiple. Unarmed attacks are not items. |
| `item.tag.use_skill.<skill_id>` | A registered skill used by an item, such as bashing, throwing, archery, gunmanship, miscellaneous, fishing, or crafting. |
| `item.tag.tool.woodcutting` | Tool function for axes and machetes; this tag does not reference a registered skill. |

Tags are not exclusive categories. A spear can be a weapon and tool, deal piercing damage, and use throwing and fishing skills.

## Properties and effects

- `item.cost.gold` and `item.weight_kg` are required numeric strings.
- Rarity is descriptive; map pools use separate relative weights.
- Effects are regular tag/value fields such as `item.effect.hunger_restore`, `item.effect.thirst_restore`, `item.effect.hp_restore`, `item.effect.inventory.capacity_bonus_kg`, and `item.effect.scouting.width`.
- `item.durability.maximum` defines starting durability. Live inventory will need current durability per item instance. One-use items use maximum durability `1` and are removed when spent.
- Armor can declare coverage, protection, and durability with `item.armor.*`; shields use `item.shield.*`. Combat protection is future runtime work.
- `item.event.trigger.id` names a future event hook. A field or tag does not implement that event by itself.

## Recipes and skill requirements

Store a recipe on the output item. Ingredient indexes allow a recipe to list multiple materials:

```text
item.tag.craftable,"true"
item.recipe.output_quantity,"1"
item.recipe.material.001.item_id,"item.stick"
item.recipe.material.001.quantity,"1"
item.recipe.material.002.item_id,"item.rope"
item.recipe.material.002.quantity,"1"
item.recipe.requirement.skill.crafting.minimum,"3"
```

Ingredient IDs must exist in the universal item registry. Quantities and skill minimums are numeric strings. The catalogue uses the established unnumbered recipe format; crafting execution is not implemented yet.

## Setup loot and sponsor-only items

Climate pools are in `data/definitions/setup_pools/loot_<climate>.txt`. `pool.item.<item_id>.weight` values are relative weights, not percentages. Optional `pool.item.<item_id>.location_only,"true"` restricts a find to a map location.

The setup roller requires `item.tag.loot_spawnable`, rejects `item.tag.sponsor_only`, excludes ordinary resources, standalone ammunition, and `broken_high_tier`. Rare resources remain eligible when explicitly weighted. Compatible ammunition can attach when its weapon is placed. Sponsor gifting and purchasing remain future gameplay behavior.

A definition alone never makes an item spawn. Register it, mark it `loot_spawnable`, and add it to the relevant climate pool. Sponsor-only items must not be placed in ordinary loot pools.

## Add-item checklist

1. Create `data/definitions/items/<item_id>.txt` with a unique `object.id`.
2. Add name, description, cost, weight, exactly one rarity tag, and applicable function tags.
3. Add skill tags, effects, recipes, or event fields where relevant.
4. Add `loot_spawnable` only for ordinary arena loot; use `sponsor_only` for sponsor-exclusive items.
5. Add `item.<item_id>,"definition.item.<item_id>"` to `data/registries/items/items.txt`.
6. Add relative weights to climate pools for items that can spawn. Use `location_only` for valuable structure finds.
7. Check recipe ingredient IDs against the universal registry.

Map knowledge learned by killing another character is event logic, not a physical Map item. Compass, cooking pot, tent, grappling hook, radio, and parachute are intentionally omitted.