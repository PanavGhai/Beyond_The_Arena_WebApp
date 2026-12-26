# Trait data and runtime guide

Traits are registered definitions under `data/registries/traits/traits.txt` and `data/definitions/traits/`. The registry maps each `trait.<id>` key to a definition ID. Each definition contains the standard object tags, `trait.name`, `trait.category`, `trait.description`, `trait.enabled`, and zero or more universal target-based modifiers.

## Modifier tags

Trait modifiers use the shared target namespace, for example:

```text
personality.facet.orderliness.modifier,"15"
personality.value.loyalty.modifier,"-5"
```

The runtime currently applies personality facet and value modifiers. Facet and value IDs must exist in their registries. Values are summed across assigned traits and clamped to each target definition's minimum and maximum. Trait definitions may therefore modify either system; the current catalogue targets facets.

## Assigning traits to a saved tribute

In the tribute's `traits.txt`, add one tag per assigned definition:

```text
entity.traits.001.id,"definition.trait.disciplined"
entity.traits.002.id,"definition.trait.courageous"
```

Assignments alone do not change personality. The application is explicitly triggered by calling:

```python
from engine.traits import apply_trait_effects

apply_trait_effects(project_root, game_id, tribute_id, trigger_id)
```

`game_id` and `tribute_id` scope the operation to one saved character; `trigger_id` records why it ran. The runtime stores base values alongside the resulting `entity.personality.facets.*` and `entity.personality.values.*` values. Re-running the trigger recomputes from those bases, so modifiers do not stack. The immutable `tributes_XXX.txt` snapshot is never edited. Applied trait IDs, trigger details and modifier results are recorded in `effective/bonuses.txt`; `effective/stats.txt` is not used by this personality-only pass.

Facet definitions that declare reciprocal `facet.opposite` links are treated as complementary pairs: shifting either facet shifts its opposite in the other direction. Values are constrained to the pair's 0–100 range and the pair remains at 100 total.

## Current catalogue

The registry contains 41 enabled traits: 15 positive, 11 neutral and 15 negative. Automatic random assignment and the proposed 2/3/4 trait probabilities are intentionally not implemented yet. The supplied Privacy facet modifiers were redirected to existing facets; the registered `personality.value.privacy` definition and saved values are unchanged.

Focused coverage is in `tests/test_traits.py`.
