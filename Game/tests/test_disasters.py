import random
import tempfile
import unittest
from pathlib import Path

from engine.disasters import DisasterResolver, MapStateStore, OverlayState, WorldState, WorldTile
from engine.disasters.patterns import AreaPatternResolver
from engine.disasters.validation import DisasterDataValidator
from engine.maps.arena_renderer import ArenaRenderer
from engine.parsing.tag_parser import parse_file
from engine.registries.registry_manager import RegistryManager


ROOT = Path(__file__).resolve().parents[1]


class FixedRandom:
    def __init__(self, roll=0.0, choose_largest=False):
        self.roll = roll
        self.choose_largest = choose_largest
        self._random = random.Random(17)

    def random(self):
        return self.roll

    def choices(self, population, weights, k=1):
        index = max(range(len(weights)), key=weights.__getitem__) if self.choose_largest else 0
        return [population[index]]

    def choice(self, population):
        return population[0]

    def shuffle(self, values):
        self._random.shuffle(values)

    def randrange(self, stop):
        return self._random.randrange(stop)


def make_world(map_id="forest_arena_15x15", tile_id="forest_floor", terrain_type="ground"):
    tiles = {
        (row, column): WorldTile(row, column, tile_id, terrain_type)
        for row in range(1, 16) for column in range(1, 16)
    }
    return WorldState(map_id=map_id, rows=15, columns=15, tiles=tiles, seed="fixture")


class DisasterSystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registries = RegistryManager(ROOT)

    def test_all_data_references_validate(self):
        self.assertEqual([], DisasterDataValidator(self.registries).validate())

    def test_map_chances_and_map_specific_pools(self):
        forest = self.registries.get_definition("arenas", "forest_arena_15x15")
        desert = self.registries.get_definition("arenas", "desert_arena_15x15")
        cold = self.registries.get_definition("arenas", "cold_arena_15x15")
        self.assertEqual("0.05", forest.get("arena.disaster.chance"))
        self.assertIn("definition.disaster.wildfire", forest.get_all("arena.disaster"))
        self.assertIn("definition.disaster.wildfire", desert.get_all("arena.disaster"))
        self.assertNotIn("definition.disaster.wildfire", cold.get_all("arena.disaster"))

    def test_no_disaster_when_chance_roll_fails(self):
        result = DisasterResolver(ROOT, FixedRandom(roll=1.0)).resolve_turn(make_world(), 1)
        self.assertFalse(result.occurred)
        self.assertEqual("chance_roll_failed", result.reason)

    def test_weighted_selection_and_effects(self):
        world = make_world("desert_arena_15x15")
        world.occupants[(1, 1)] = ["tribute-a"]
        damage = []
        resolver = DisasterResolver(ROOT, FixedRandom(choose_largest=True),
                                    occupant_effect_handler=lambda entity, payload: damage.append((entity, payload)))
        result = resolver.resolve_turn(world, 1)
        self.assertTrue(result.occurred)
        self.assertEqual("poisonous_gas", result.disaster_id)
        self.assertTrue(result.affected_coordinates)
        self.assertEqual("tribute-a", damage[0][0])

    def test_cold_map_never_selects_wildfire(self):
        world = make_world("cold_arena_15x15", "tundra_grass")
        resolver = DisasterResolver(ROOT, FixedRandom())
        result = resolver.resolve_turn(world, 1)
        self.assertTrue(result.occurred)
        self.assertNotEqual("wildfire", result.disaster_id)

    def test_occurrence_with_no_eligible_disaster_stays_empty(self):
        world = make_world("cold_arena_15x15", "polar_water", "water")
        result = DisasterResolver(ROOT, FixedRandom()).resolve_turn(world, 1)
        self.assertFalse(result.occurred)
        self.assertEqual("no_eligible_disasters", result.reason)

    def test_all_area_pattern_shapes_and_custom_offsets(self):
        patterns = AreaPatternResolver(self.registries)
        self.assertEqual(13, len(patterns.offsets("circle")))
        self.assertEqual(25, len(patterns.offsets("square")))
        self.assertEqual(25, len(patterns.offsets("diamond")))
        self.assertEqual(13, len(patterns.offsets("cross")))
        self.assertEqual(7, len(patterns.offsets("horizontal_line")))
        self.assertEqual(7, len(patterns.offsets("vertical_line")))
        self.assertEqual(12, len(patterns.offsets("random_cluster", random.Random(5))))
        self.assertIn((-2, 1), patterns.offsets("custom_burst"))

    def test_pattern_clips_at_edges_and_overlays_persist(self):
        with tempfile.TemporaryDirectory() as folder:
            world = make_world()
            store = MapStateStore(Path(folder) / "world" / "map_state.txt")
            resolver = DisasterResolver(ROOT, FixedRandom(), save_directory=folder)
            world.tiles[(1, 1)].tile_id = "pine_floor"
            result = resolver.resolve_turn(world, 1)
            self.assertTrue(all(1 <= row <= world.rows and 1 <= col <= world.columns
                                for row, col in result.affected_coordinates))
            loaded = store.load(world.map_id)
            self.assertTrue(loaded)
            self.assertTrue(any(overlay.overlay_id == "definition.map.overlay.fire"
                                for overlays in loaded.values() for overlay in overlays))
            history = parse_file(Path(folder) / "history" / "disasters.txt")
            self.assertEqual("wildfire", history.get("history.disaster.000001.id"))

    def test_renderer_stacks_multiple_overlays_by_z_level(self):
        renderer = ArenaRenderer(ROOT)
        preview = renderer.render_map("forest_arena_15x15", 123)
        coordinate = next((cell["row"], cell["column"])
                          for row in preview["grid"] for cell in row if cell["playable"])
        overlays = {
            coordinate: [
                OverlayState("definition.map.overlay.fire", "disaster.wildfire", 1, 4),
                OverlayState("definition.map.overlay.poisonous_gas", "disaster.poisonous_gas", 1, 3),
            ]
        }
        rendered = renderer.render_map("forest_arena_15x15", 123, overlays)
        cell = next(cell for row in rendered["grid"] for cell in row
                    if cell.get("playable") and (cell["row"], cell["column"]) == coordinate)
        self.assertEqual([30, 40], [overlay["z_index"] for overlay in cell["overlays"]])
        self.assertEqual(2, len(cell["conditions"]))

    def test_repeatable_with_fixed_seed(self):
        first = DisasterResolver(ROOT, random.Random(31)).resolve_turn(make_world(), 1)
        second = DisasterResolver(ROOT, random.Random(31)).resolve_turn(make_world(), 1)
        self.assertEqual(first, second)

    def test_persistent_and_temporary_overlay_expiry(self):
        from engine.disasters.state import OverlayState
        world = make_world()
        world.tiles[(1, 1)].overlays = [
            OverlayState("definition.map.overlay.fire", "disaster.wildfire", 1, 3),
            OverlayState("definition.map.overlay.poisonous_gas", "disaster.poisonous_gas", 1, None),
        ]
        resolver = DisasterResolver(ROOT, FixedRandom(roll=1.0))
        resolver.resolve_turn(world, 3)
        self.assertEqual(["definition.map.overlay.poisonous_gas"],
                         [overlay.overlay_id for overlay in world.tiles[(1, 1)].overlays])

    def test_repeated_same_overlay_refreshes_instead_of_accumulating(self):
        world = make_world()
        resolver = DisasterResolver(ROOT, FixedRandom())
        resolver.resolve_turn(world, 1)
        resolver.resolve_turn(world, 2)
        overlays = [item for item in world.tiles[(1, 1)].overlays
                    if item.overlay_id == "definition.map.overlay.fire"]
        self.assertEqual(1, len(overlays))
        self.assertEqual(2, overlays[0].started_turn)


if __name__ == "__main__":
    unittest.main()
