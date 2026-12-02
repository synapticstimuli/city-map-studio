#!/usr/bin/env python3
"""Accuracy report for one city: boundary, imported ways, and a sample check.

Uses the same geography as the generator (cache, local extract or Overpass)
and reports:

* boundary: each separate part (islands), its area and its distance from the
  main part, and how much of the page the main part gets once outlying parts
  are included in the framing;
* imported ways: count and length per highway/railway class, and any length
  that lies outside the city boundary (should be about zero);
* with --compare-overpass: a small square sample (default 2 km) where ways
  imported from the local extract are compared with what Overpass returns
  for the same square, per class, plus the length present in one source but
  not the other.

Example (Windows, from backend):
  python accuracy_check.py --city "San Francisco" --county "" --state California ^
      --extract-file D:\\MapData\\socal-latest.osm.pbf --compare-overpass ^
      --report sf_accuracy.json
"""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import geopandas as gpd  # noqa: E402
import shapely  # noqa: E402
from pyproj import Transformer  # noqa: E402
from shapely.geometry import MultiPolygon, Polygon, box  # noqa: E402
from shapely.ops import transform  # noqa: E402

import generate_city_map_v2_1 as generator  # noqa: E402


def polygon_parts(geometry):
    if isinstance(geometry, Polygon):
        return [geometry]
    if isinstance(geometry, MultiPolygon):
        return list(geometry.geoms)
    return [g for g in getattr(geometry, "geoms", []) if isinstance(g, Polygon)]


def feature_class(row):
    for field in ("highway", "railway"):
        value = row.get(field)
        if isinstance(value, str) and value:
            return f"{field}={value.split(';')[0]}"
    return "other"


def lengths_by_class(features, to_metric):
    totals = defaultdict(lambda: {"ways": 0, "km": 0.0})
    for row, geom in zip(features.drop(columns="geometry").to_dict("records"), features.geometry):
        if geom is None or geom.is_empty:
            continue
        name = feature_class(row)
        totals[name]["ways"] += 1
        totals[name]["km"] += transform(to_metric, geom).length / 1000
    return {k: {"ways": v["ways"], "km": round(v["km"], 3)} for k, v in sorted(totals.items())}


def boundary_report(boundary, to_metric, width, height):
    metric = transform(to_metric, boundary)
    parts = sorted(polygon_parts(metric), key=lambda p: p.area, reverse=True)
    main = parts[0]
    report = {
        "parts": len(parts),
        "total_area_km2": round(metric.area / 1e6, 3),
        "main_part_area_km2": round(main.area / 1e6, 3),
        "outlying_parts": [
            {"area_km2": round(p.area / 1e6, 4),
             "distance_from_main_km": round(p.distance(main) / 1000, 2)}
            for p in parts[1:]
        ][:25],
    }

    def page_scale(geom):
        x0, y0, x1, y1 = geom.bounds
        return min(width / max(x1 - x0, 1e-9), height / max(y1 - y0, 1e-9))

    # How large the main part is drawn when the frame must include every part,
    # compared with framing the main part alone.
    report["main_part_scale_share"] = round(page_scale(metric) / page_scale(main), 3)
    return report


def sample_square(boundary, to_metric, to_geographic, side_km, center=None):
    metric = transform(to_metric, boundary)
    if center is not None:
        cx, cy = to_metric(*center)
    else:
        main = max(polygon_parts(metric), key=lambda p: p.area)
        cx, cy = main.representative_point().coords[0]
    half = side_km * 500
    square = box(cx - half, cy - half, cx + half, cy + half).intersection(metric)
    return transform(to_geographic, square)


def compare_sources(extract_file, square, to_metric, cache_dir):
    from osm_extract import extract_features

    types = (generator.STREET_TYPES | generator.PATH_TYPES, generator.RAIL_TYPES)
    with redirect_stdout(StringIO()):
        local = extract_features(extract_file, square, *types,
                                 index_dir=generator.road_index_dir(cache_dir))
        tags = {"highway": sorted(types[0]), "railway": sorted(types[1])}
        remote = generator.fetch_features_with_retry(square, tags)
    # The extract importer reads ways, so a pedestrian area or other closed
    # way arrives as its outline; compare Overpass polygons the same way.
    remote = remote.reset_index(drop=True)
    polygons = remote.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    remote.loc[polygons, "geometry"] = remote.geometry[polygons].boundary
    remote = remote[remote.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    remote["geometry"] = shapely.intersection(remote.geometry.values, square)
    keep_types = types[0] | types[1]
    remote = remote[[
        any(isinstance(row.get(f), str) and row.get(f) in keep_types for f in ("highway", "railway"))
        for row in remote.drop(columns="geometry").to_dict("records")
    ]]
    local_m = transform(to_metric, shapely.union_all(local.geometry.values))
    remote_m = transform(to_metric, shapely.union_all(remote.geometry.values))
    return {
        "local_extract": lengths_by_class(local, to_metric),
        "overpass": lengths_by_class(remote, to_metric),
        # Length found by one source with nothing from the other within 2 m.
        "only_in_extract_km": round(local_m.difference(remote_m.buffer(2)).length / 1000, 3),
        "only_in_overpass_km": round(remote_m.difference(local_m.buffer(2)).length / 1000, 3),
    }


def main():
    parser = generator.build_parser()
    parser.description = __doc__.split("\n")[0]
    parser.add_argument("--compare-overpass", action="store_true")
    parser.add_argument("--sample-km", type=float, default=2.0)
    parser.add_argument("--sample-center", type=float, nargs=2, metavar=("LON", "LAT"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    args.regional_context = False
    started = time.perf_counter()
    boundary_gdf, features = generator.load_geodata(args)
    boundary = boundary_gdf.to_crs("EPSG:4326").geometry.union_all()
    crs = boundary_gdf.estimate_utm_crs()
    to_metric = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    to_geographic = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    features = features.to_crs("EPSG:4326")

    metric_boundary = transform(to_metric, boundary)
    lines = transform(to_metric, shapely.union_all(features.geometry.values))
    report = {
        "place": generator.location_query(args),
        "boundary": boundary_report(boundary, to_metric, args.width, args.height),
        "imported": lengths_by_class(features, to_metric),
        "imported_km_outside_boundary": round(
            lines.difference(metric_boundary.buffer(1)).length / 1000, 3),
    }
    if args.compare_overpass:
        if args.extract_file is None:
            parser.error("--compare-overpass needs --extract-file")
        extract, _ = generator.choose_extract(args, "_".join(
            generator.slug(p) for p in (args.city, args.county, args.state, args.country)))
        square = sample_square(boundary, to_metric, to_geographic, args.sample_km,
                               args.sample_center)
        report["sample"] = {
            "extract": Path(extract).name if extract else None,
            "bounds": [round(v, 5) for v in square.bounds],
            **compare_sources(extract, square, to_metric, args.cache_dir),
        }
    report["seconds"] = round(time.perf_counter() - started, 1)
    text = json.dumps(report, indent=2)
    if args.report:
        args.report.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
