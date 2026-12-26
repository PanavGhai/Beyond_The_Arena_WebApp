import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from engine.parsing.tag_parser import parse_file
from engine.registries.registry_manager import RegistryManager
from engine.traits import apply_trait_effects


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TraitRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        for relative in (
            "data/registries/personality",
            "data/registries/traits",
            "data/definitions/personality",
            "data/definitions/traits",
        ):
            source = PROJECT_ROOT / relative
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target)

        self.tribute = self.root / "data/saves/game_001/entities/tributes/tribute_001"
        (self.tribute / "personality").mkdir(parents=True)
        (self.tribute / "effective").mkdir()
        original = PROJECT_ROOT / "data/saves/game_001/entities/tributes/tribute_001"
        for relative in (
            "tributes_001.txt",
            "personality/facets.txt",
            "personality/values.txt",
            "effective/bonuses.txt",
        ):
            shutil.copy2(original / relative, self.tribute / relative)
        self.snapshot_before = (self.tribute / "tributes_001.txt").read_bytes()

    def tearDown(self):
        self.temporary.cleanup()

    def assign(self, *trait_slugs):
        path = self.tribute / "traits.txt"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file, quoting=csv.QUOTE_ALL, lineterminator="\n")
            writer.writerows([
                ("object.type", "saved_entity_data"),
                ("object.id", "test.tribute.traits"),
                ("object.version", "1"),
                ("save.entity.source_id", "entity.tribute.001"),
                ("save.entity.role", "tributes"),
                ("save.entity.data_group", "traits"),
                *[
                    (f"entity.traits.{index:03d}.id", f"definition.trait.{slug}")
                    for index, slug in enumerate(trait_slugs, start=1)
                ],
            ])

    def test_catalogue_references_are_registered(self):
        registries = RegistryManager(self.root)
        traits = registries.get_registered_entries("traits")
        self.assertEqual(len(traits), 41)
        for trait_id in traits.values():
            definition = registries.resolve_definition(trait_id)
            self.assertEqual(definition.get("object.type"), "trait")
            self.assertTrue(definition.get("trait.name"))
            self.assertIn(definition.get("trait.category"), {"positive", "neutral", "negative"})
            for entry in definition.entries:
                if entry.tag.startswith("personality.facet.") and entry.tag.endswith(".modifier"):
                    facet_id = entry.tag.removeprefix("personality.facet.").removesuffix(".modifier")
                    self.assertTrue(registries.contains("facets", facet_id), (trait_id, facet_id))

    def test_trigger_applies_pairing_clamping_and_is_idempotent(self):
        self.assign("disciplined", "charismatic")
        result = apply_trait_effects(self.root, "game_001", "entity.tribute.001", "test.creation")
        self.assertEqual(result["trigger_id"], "test.creation")
        self.assertEqual(result["effective_facets"]["thoughtlessness"], 88)
        self.assertEqual(result["effective_facets"]["impulsiveness"], 12)
        self.assertEqual(result["effective_facets"]["orderliness"], 96)
        self.assertEqual(result["effective_facets"]["friendliness"], 100)

        facets = parse_file(self.tribute / "personality/facets.txt")
        self.assertEqual(facets.get("entity.personality.base.facets.orderliness"), "81")
        self.assertEqual(facets.get("entity.personality.facets.orderliness"), "96")
        apply_trait_effects(self.root, "game_001", "entity.tribute.001", "test.creation.retry")
        facets = parse_file(self.tribute / "personality/facets.txt")
        self.assertEqual(facets.get("entity.personality.facets.orderliness"), "96")
        self.assertEqual((self.tribute / "tributes_001.txt").read_bytes(), self.snapshot_before)

    def test_privacy_value_is_unchanged_by_facet_traits(self):
        self.assign("deceptive")
        apply_trait_effects(self.root, "game_001", "entity.tribute.001", "test.creation")
        values = parse_file(self.tribute / "personality/values.txt")
        self.assertEqual(values.get("entity.personality.values.privacy"), "90")
        self.assertEqual(values.get("entity.personality.base.values.privacy"), "90")

    def test_runtime_accepts_value_target_modifiers(self):
        definition_path = self.root / "data/definitions/traits/value_test.txt"
        definition_path.write_text(
            'object.type,"trait"\n'
            'object.id,"definition.trait.value_test"\n'
            'object.version,"1"\n'
            'trait.name,"Value Test"\n'
            'trait.category,"neutral"\n'
            'trait.description,"Test value targeting."\n'
            'trait.enabled,"true"\n'
            'personality.value.privacy.modifier,"-20"\n',
            encoding="utf-8",
        )
        registry_path = self.root / "data/registries/traits/traits.txt"
        with registry_path.open("a", encoding="utf-8", newline="") as file:
            csv.writer(file, quoting=csv.QUOTE_ALL, lineterminator="\n").writerow(
                ("trait.value_test", "definition.trait.value_test")
            )
        self.assign("value_test")
        apply_trait_effects(self.root, "game_001", "entity.tribute.001", "test.value_modifier")
        values = parse_file(self.tribute / "personality/values.txt")
        self.assertEqual(values.get("entity.personality.base.values.privacy"), "90")
        self.assertEqual(values.get("entity.personality.values.privacy"), "70")


if __name__ == "__main__":
    unittest.main()
