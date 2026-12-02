"""accuracy_check.py: boundary parts, page share, and the source comparison."""
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from pyproj import Transformer
from shapely.geometry import MultiPolygon, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import accuracy_check  # noqa: E402
import generate_city_map_v2_1 as generator  # noqa: E402
import osm_extract  # noqa: E402
from synthetic_pbf import target_city_bounds, write_synthetic_pbf  # noqa: E402

TO_METRIC = Transformer.from_crs("EPSG:4326", "EPSG:32610", always_xy=True).transform
TO_GEO = Transformer.from_crs("EPSG:32610", "EPSG:4326", always_xy=True).transform


class BoundaryReportTests(unittest.TestCase):
    def test_offshore_island_is_reported_and_shrinks_the_city(self):
        # A city about 11 km across with a small island about 40 km west.
        city = box(-122.52, 37.70, -122.38, 37.81)
        island = box(-123.01, 37.69, -122.99, 37.71)
        report = accuracy_check.boundary_report(MultiPolygon([city, island]), TO_METRIC, 400, 277)
        self.assertEqual(report["parts"], 2)
        self.assertAlmostEqual(report["outlying_parts"][0]["distance_from_main_km"], 41, delta=3)
        self.assertLess(report["main_part_scale_share"], 0.5)
        alone = accuracy_check.boundary_report(city, TO_METRIC, 400, 277)
        self.assertEqual(alone["main_part_scale_share"], 1.0)


class CompareSourcesTests(unittest.TestCase):
    def test_identical_sources_show_no_difference(self):
        with tempfile.TemporaryDirectory() as temp:
            pbf = Path(temp) / "r.osm.pbf"
            write_synthetic_pbf(pbf, grid=60, buildings=0)
            west, south, east, north = target_city_bounds()
            square = box(west, south, west + 0.02, south + 0.02)
            types = (generator.STREET_TYPES | generator.PATH_TYPES, generator.RAIL_TYPES)
            with redirect_stdout(StringIO()):
                same = osm_extract.extract_features(pbf, square, *types)
            to_metric = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True).transform
            with patch.object(generator, "fetch_features_with_retry", return_value=same.copy()):
                result = accuracy_check.compare_sources(pbf, square, to_metric, Path(temp) / "c")
        self.assertEqual(result["local_extract"], result["overpass"])
        self.assertGreater(sum(v["km"] for v in result["local_extract"].values()), 1)
        self.assertEqual(result["only_in_extract_km"], 0)
        self.assertEqual(result["only_in_overpass_km"], 0)


if __name__ == "__main__":
    unittest.main()
