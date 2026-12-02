"""ADR-008: boundary parts far from the city (e.g. the Farallon Islands) are
left off the map, so they no longer shrink the city on the page."""
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from shapely import affinity
from shapely.geometry import MultiPolygon, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_city_map_v2_1 as generator  # noqa: E402
from benchmark_render import render_args, seed_cache, synthetic_boundary  # noqa: E402


def render(cache, boundary, regional, out):
    seed_cache(cache, regional, boundary, grid=24)
    with redirect_stdout(StringIO()) as log:
        generator.create_svg(render_args(cache, out, regional, "centerline"))
    return out.read_bytes(), log.getvalue()


class MainCityPartTests(unittest.TestCase):
    def test_far_part_dropped_near_part_kept(self):
        city = box(0, 0, 10_000, 8_000)
        near = box(14_000, 0, 15_000, 1_000)      # 4 km away
        far = box(45_000, 0, 47_000, 2_000)       # 35 km away
        with redirect_stdout(StringIO()):
            self.assertTrue(generator.main_city_part(MultiPolygon([city, near, far])).equals(
                MultiPolygon([city, near])))
            self.assertTrue(generator.main_city_part(MultiPolygon([city, far])).equals(city))
        self.assertIs(generator.main_city_part(city), city)
        both = MultiPolygon([city, near])
        self.assertIs(generator.main_city_part(both), both)

    def test_map_with_far_island_matches_map_without_it(self):
        city = synthetic_boundary(300)
        island = affinity.translate(box(-0.01, -0.01, 0.01, 0.01), -118.25 - 0.6, 34.05)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for regional in (False, True):
                with self.subTest(regional=regional):
                    alone, _ = render(root / f"a{regional}", city, regional, root / "a.svg")
                    with_island, log = render(root / f"b{regional}", MultiPolygon([city, island]),
                                              regional, root / "b.svg")
                    self.assertIn("Leaving out 1 outlying boundary part", log)
                    # Same map. The boundary outline may start at another
                    # vertex of the same ring (GEOS union), so compare the
                    # rest byte for byte and the outline by its vertex set.
                    group = re.compile(rb'(<g[^>]*id="city-boundary".*?</g>)', re.S)
                    self.assertEqual(group.sub(b"", alone), group.sub(b"", with_island))
                    points = re.compile(rb"-?\d+\.\d+,-?\d+\.\d+")
                    self.assertEqual(sorted(set(points.findall(group.search(alone).group(1)))),
                                     sorted(set(points.findall(group.search(with_island).group(1)))))


if __name__ == "__main__":
    unittest.main()
