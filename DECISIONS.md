# Architecture decisions

Short records of significant technical decisions. Newest first. Each entry
says what was decided, why, and how it is verified.

## ADR-008: Leave far-off boundary parts off the map (v2.3)

**Status:** accepted 2026-12-03 (Rod: "remove any off-shore city geography that is that far from the main city").

### Context
San Francisco's administrative boundary has two parts: the city (353 km²,
including bay water) and the Farallon Islands part (248 km², mostly sea),
30.6 km offshore (`accuracy_check.py` on Rod's PC). Framing both drew the city
at 45% of the size it gets alone.

### Decision
- When drawing, boundary parts farther than `OUTLYING_PART_KM` (10 km) from
  the largest part are left out. The page is framed on what remains, and
  streets on dropped parts are clipped away like any outside street. Parts
  within 10 km, such as islands just offshore, are kept.
- The cached `boundary.geojson` keeps the full boundary. The log names what
  was left out. `RENDER_VERSION` is now `city-map-studio-svg-v2.3-mainpart`.
- Cities with a single part, LA included, are unchanged.

### Verification
`backend/tests/test_outlying_parts.py`: the 10 km rule, and a map whose
boundary has a far island equals the map without it in both modes (the
outline ring may start at another vertex).

## ADR-007: Pick the local OSM extract that covers the city (v2.3)

**Status:** accepted 2026-11-25, after San Francisco failed on Rod's PC.

### Context
Rod's only extract is `socal-latest.osm.pbf` (longitude -121.44 to -113.86,
latitude 32.34 to 35.81). San Francisco is at about -122.41, 37.79, so the
import found no streets and the app showed "Regional extract contains no
matching mapped ways inside this boundary". When an extract is configured,
Overpass was never used. Separately, the server called any failure whose log
mentioned "Nominatim" a boundary problem, and every log mentions it.

### Decision
- Before importing, the generator reads the area each extract declares in its
  PBF header (Geofabrik extracts all declare one).
- Candidates: `OSM_EXTRACT_FILE` first, then every other `*.osm.pbf` in the
  same folder. The first one that covers the city's bounding box is used, so
  dropping `norcal-latest.osm.pbf` next to `socal-latest.osm.pbf` is enough.
  Each extract keeps its own geographic cache and road index.
- If none covers it, the generator tries Overpass. If the area is too large
  for Overpass, it fails with a message naming the extracts, what they cover,
  and where to download one that covers the city. The server shows that
  message as is.
- An extract that declares no area is trusted, as before. One that covers only
  part of the city is used with a warning.
- No automatic download: extracts are hundreds of MB, and downloading them is
  left to the user.
- The finished-map cache key includes every candidate extract
  (`extract_set_identity`). With a single extract the key is unchanged.
- The server now judges a "boundary not found" failure from the final error
  line only.

### Verification
`backend/tests/test_extract_choice.py` covers: reading the header area, the
candidate order and cache key, keeping a configured extract that covers,
switching to a sibling extract end to end, falling back to Overpass, the
download message, and extracts with no declared area.

## ADR-006: 1 cm white page border (v2.3, amends ADR-004)

**Status:** accepted 2026-11-25 (Rod: "let's leave a 1 cm border").

### Context
ADR-004 made Regional surroundings fill the whole page. Rod wants a 1 cm
white border on every side instead. He also saw the map appear with a wide
border and then jump to fill the page a few seconds later. The cause was an
old style rule that drew the live map at 90% of the preview, while the
bitmap zoom preview (ADR-004) filled 100%.

### Decision
- The app adds the border (`PAGE_BORDER_MM = 10` in app.js). The preview page
  gets a 10 mm padding at preview scale, and the export fits the artwork
  inside the paper minus 10 mm on each side. This makes it exactly 1 cm on
  every paper size.
- The live map and the zoom bitmap both fill the area inside the border, so
  nothing moves when one replaces the other.
- The generator's default page is now the A3 landscape area inside the border
  (400 x 277 mm, was 420 x 297). On A3 the surroundings stop exactly 1 cm from
  every edge. The city still fills 95% of that drawing area. On other papers,
  the 1 cm border is the minimum, and the different page shape adds white
  space on two sides. That is the existing limit until the paper size is
  passed to the generator (backlog).
- Regional caches are per page shape, so the first Regional run for each city
  re-reads its road index once (no PBF rescan). `RENDER_VERSION` is now
  `city-map-studio-svg-v2.3-border10`.
- Older saved maps (420 x 297) also get the border; they show slightly
  smaller.

### Verification
Browser smoke test: the border is 10 mm at preview scale. The live map and
the bitmap have the same size, equal to the area inside the border; this
fails with the old 90% rule. The exported artwork sits at least 10 mm from
each edge and touches the border on its limiting side.

## ADR-005: FlatGeobuf geographic feature cache (v2.3)

**Status:** accepted 2026-11-25 (Rod chose this option; surroundings unchanged).

### Context
The first full-page LA Regional run (job f3ee4a5d, 887,361 ways) spent about
41 s writing `osm_features.geojson`, and a cached Regional run spends about
10 s reading it back. GeoJSON is text: every coordinate is formatted and
parsed, and coordinates are rounded on the way out.

### Decision
- New feature caches are written as `osm_features.fgb` (FlatGeobuf through
  pyogrio, no spatial index because the whole file is always read). No new
  dependency: pyogrio/GDAL is already required and the road index (ADR-002)
  uses the same format.
- The file is written as `osm_features.partial.fgb` and renamed, so an
  interrupted run never leaves a half-written cache.
- Reads prefer `osm_features.fgb`. **Backward compatible:** a folder that only
  has a v2.2/v2.3 `osm_features.geojson` is still read, then also saved as
  `.fgb` (best effort; a read-only or full disk just keeps using GeoJSON). The
  GeoJSON is left in place for older app versions. An unreadable `.fgb` is
  deleted and the GeoJSON, or a fresh fetch, is used instead.
- `boundary.geojson` stays GeoJSON (small, and reused across sources).
- Fix found by the new test: the run that builds the cache drew with the
  in-memory boundary, while every later run drew with the rounded GeoJSON copy,
  so outline-mode maps from the first run differed slightly from later runs.
  The first run now reads the boundary back from `boundary.geojson`, so a map
  is identical whether or not its geography was cached.

### Evidence (synthetic, 721,206 ways, this container)
| | GeoJSON | FlatGeobuf |
|---|---|---|
| Write | 11.0 s | 2.0 s |
| Read | 9.4 s | 2.4 s |
| File size | 220 MB | 88 MB |
| Coordinates after read | rounded | exact |

Real LA timings are still to be measured on Rod's PC (expected: cache write
about 41 s to under 10 s; cached read about 10 s to about 3 s).

### Verification
`backend/tests/test_feature_cache.py`: a cold run (synthetic PBF) and the
cached run after it give byte-identical SVGs in all four modes; a legacy
GeoJSON cache renders the same bytes as v2.3 did, is converted once, and the
converted cache renders the same bytes again; round trip keeps tag values and
exact coordinates; interrupted writes, damaged files and read-only folders
fall back safely. Full suite: 54 tests pass.

## ADR-004: Full-page layout and bitmap zoom preview (v2.3)

**Date:** 2026-11-25 · **Status:** accepted (layout change approved by Rod) · **Branch:** `claude/project-thread-l341wt`

### Context
Rod's exported Somerville Regional map showed the city at about 70% of the
page height and the surroundings at about 85%: the generator placed the city
at 78% and clipped surroundings to 95%, then the export fitted that artwork
into 90% of the paper. Rod asked for the city to fill about 95% of the page,
with Regional surroundings filling the whole page. He also found zooming the
preview slow on large maps.

### Decision: layout (replaces the v2.2 78% / 95% rule)
- City-only and Regional: the city bounding box fills 95% of the limiting
  page dimension, centered (`CITY_FILL`). `--margin <mm>` still gives the
  v2.2 City-only layout on the command line.
- Regional surroundings fill 100% of the page (`REGIONAL_OUTER_FILL`).
  Surrounding streets are fetched for the whole page frame (+2% so lines reach
  the edge after re-projection), no longer limited to 3 km. The
  `regional_buffer_km` option stays in the API and cache keys for
  compatibility but has no effect on the extent.
- Regional geography is cached under `regional_fullpage_<W>x<H>mm`, so v2.2
  `regional_3000m` caches (which do not reach the page edges) are not reused.
  The finished-SVG renderer version is `city-map-studio-svg-v2.3-fullpage`,
  so v2.2 SVGs are not served as cache hits for new requests; they stay in the
  map library and still open.
- Export fits the artwork to the paper at 100% (was 90%). On paper with the
  same proportions as the generated page (A3 landscape today), Regional
  surroundings reach the paper edges. On other proportions the artwork is
  letterboxed; passing the chosen paper to the generator is a follow-up.
- Trade-off: for a wide page around a tall city the page frame can exceed
  the Overpass preflight limit (500 km²) where the 3 km halo did not; such
  cities need a regional extract.

### Decision: zoom preview
Zooming or panning a live SVG with hundreds of thousands of paths makes the
browser re-rasterize every path at each step. For maps with 20,000+ paths
the preview now draws the styled map once into a bitmap (up to 6,000 px on
the long side, up to 4x the on-screen size) and shows that while zooming and
panning, which the GPU can scale and move without redrawing the map. The live
SVG returns when zoomed past the bitmap's sharp range. The bitmap is rebuilt
after style or page-size changes (300 ms debounce), from the original SVG
text plus a CSS block for the current layer and line-weight settings, so the
large SVG is not re-serialized. Export and styling still use the live SVG.
Alternatives considered: server-rendered PNG tiles (needs a tile pipeline);
simplified preview geometry (changes what is shown); CSS `will-change`
alone (already set; Chrome still re-rasterizes on discrete scale changes).

A zoom slider (log scale, 0.5x to 8x) was added under −/Fit/+.

### Verification
- `test_regional.py`: city at 95% (City-only and Regional), Regional context
  spans to the page edge, full-page fetch, `--margin` keeps v2.2 layout.
- Browser smoke test: snapshot shown while zooming, live SVG back past the
  sharp range, export still pure SVG, zoom slider in step with the buttons.
- Not verified: zoom smoothness on real hardware with a real LA map. A
  headless browser cannot show GPU raster cost; Rod to try.

## ADR-003: Batch clipping and no svgwrite validation in the renderer (v2.3)

**Date:** 2026-11-25 · **Status:** accepted · **Branch:** `claude/project-thread-l341wt`

### Context
Rod's LA Regional centerline run (job baf30773, 2026-11-25) took 9:43 in the
generator: 179 s PBF import and 386 s rendering, for 412,523 ways. That run
used the v2.2 code (`77b4979`), not ADR-001/002. Profiling the same cached
data on Rod's PC: v2.2 renders in 353.9 s, ADR-001 (`1b5d070`) in 74.5 s,
byte-identical SVG. With ADR-001, the largest remaining costs were Python-level
work in `clip_to` (one shapely call per predicate plus a new rectangle per
way, about 40% of profiled time; 824,871 calls) and svgwrite's per-attribute
validation (about 15%). Of the 412,523 ways only 4,314 cross the LA
boundary; all others are entirely inside or outside it.

### Decision
1. `clip_many(geometries, area)`: the ADR-001 rules applied to whole arrays
   (one `disjoint`, one `contains_properly`, one batched overlay against
   per-way rectangles, one batched overlay for crossing ways). `create_svg`
   clips every projected way against the city and the Regional context ring
   up front and the per-way loop only looks results up. Derived geometries
   (polygon boundaries, outline buffers, unions) still go through `clip_to`.
2. `svgwrite.Drawing(..., debug=False)`: skips attribute validation only;
   the serialized SVG is unchanged.
3. A shared empty geometry replaces building a new `GeometryCollection()` for
   each disjoint way.

### Compatibility
SVGs byte-identical to v2.2 in all four modes: `test_render_fast_paths.py`
now renders each mode against a reference that does a full overlay per way
and keeps svgwrite validation on; `benchmark_render.py --grid 160` hashes
match the v2.2 hashes. No API, CLI, cache or SVG-structure changes.

### Evidence (synthetic, Linux, 4 vCPU)
`benchmark_render.py --grid 160`: City-only centerline 2.3 s -> 1.5 s,
Regional centerline 3.7 s -> 1.8 s (v2.2: 13.7 s and 18.4 s). An LA-like
synthetic city (20,000-vertex boundary with 12 enclaves), Regional
centerline: 10.5 s -> 5.4 s. Outline mode is dominated by the buffered-road
union and is unchanged.

### Evidence (real LA, Rod's PC, render only, cached geography, 2026-11-25)
| Mode | v2.2 `77b4979` | ADR-001 `1b5d070` | ADR-003 `4340098` | SVG SHA-256 |
|---|---|---|---|---|
| Regional centerline | 353.9 s | 74.5 s | 26.7 / 25.0 s | `fa001ab2...` (same as job baf30773) |
| City-only centerline | 145.0 / 141.9 s | 34-38 s | 14.1 s | `8ab52b0f...` (same as v2.2) |

Reading the cached GeoJSON adds 11-12 s (Regional) and 7.6 s (City-only), now
a large share of a cached run. Not measured here: outline mode, memory.

## ADR-002: Reusable road index for regional OSM extracts (v2.3)

**Date:** 2026-11-25 · **Status:** accepted · **Branch:** `claude/project-thread-l341wt`

### Context
After ADR-001, a cached LA map takes about 45 s, but a city that is not yet
cached still pays for a full scan of the regional extract: 180 to 216 s for LA
from `socal-latest.osm.pbf`. v2.2 rescanned the whole extract for every new
city, and again for each mode with its own geographic cache (City-only and
Regional are cached separately). Profiling a synthetic 60 MB / 5 M-way
extract showed that about 80% of the scan was Python work per way and per
node (tag lookups, coordinate lists, envelope checks), not PBF decoding.

### Decision
1. **Leaner scan** (`scan_extract`): pyosmium filters ways by tag key in C++
   (`EntityFilter`, `KeyFilter`), builds each way's geometry with its WKB
   factory (`use_nodes.ALL`, so repeated nodes are kept exactly as before), and
   hands ways over in chunks of 250,000 so memory stays bounded. Clipping is
   vectorized and uses the ADR-001 fast path.
2. **Road index** (`build_index` / `read_index`): the first scan of an extract
   also writes every matching way, unclipped, with its tags and original file
   position (`seq`), to spatially indexed FlatGeobuf part files in
   `map_data_cache/_extract_index/roads-v1-<key>/`. Later requests read only
   the ways whose envelope meets the requested area and process them in `seq`
   order.
   - The key covers the index version, extract path, size and nanosecond
     mtime (same identity rule as the geographic cache) and the rendered tag
     set, so a new extract or tag set gets a new index.
   - Parts are written to a temporary folder and renamed into place after a
     `complete.json` marker is written. An interrupted build leaves nothing
     usable behind; an unreadable index is deleted and the extract scanned.
   - If the index cannot be written (disk full, permissions), the map is still
     made from a plain scan.
   - `OSM_ROAD_INDEX=0` turns the index off and restores v2.2 behaviour.

FlatGeobuf was chosen because pyogrio/GDAL (already installed) write and read
it with a spatial index, it stores full double precision, and it opens in
QGIS for inspection. No new dependency is needed.

### Compatibility
- Imported features are identical to v2.2: same ways, order, tags, missing-
  value markers and coordinates, through scan, index build and index reuse
  (`backend/tests/test_road_index.py` compares against a frozen copy of the
  v2.2 importer on a synthetic region and an edge-case file with a missing
  node, repeated nodes, a one-node way and unrendered types). Since the
  renderer is unchanged, SVGs are unchanged too.
- `extract_features()` keeps its signature; `index_dir` is a new optional
  argument. Without it (as in `benchmark_extract.py`) it scans as before.
- No API, CLI, geographic cache or SVG cache changes.

### Costs
- The first map from an extract is about 10% slower than v2.2 on the
  benchmark, because it also writes the index.
- Disk: the index is several times larger than the matching ways' share of
  the PBF (327 MB for the synthetic 60 MB extract, which is road-heavy).
  Expect roughly 0.5 to 1.5 GB for Southern California; this is an estimate,
  not a measurement. Old indexes are not deleted automatically when an
  extract is replaced; delete `_extract_index` to reclaim space.
- Peak memory on the benchmark: about 520 MB versus 364 MB for v2.2.

### Evidence (synthetic, Linux, 4 vCPU, Python 3.13)
`backend/synthetic_pbf.py --grid 1000 --buildings 3000000`: 60 MB PBF,
15 M nodes, 5 M ways (2 M roads); city box with 30,304 clipped ways.

| Import | Time | Result |
|---|---|---|
| v2.2 full scan | 23.4 to 25.4 s | reference |
| v2.3 scan, no index | 18.0 s | identical |
| v2.3 first map (scan + build index) | 25.5 to 26.4 s | identical |
| v2.3 later maps (index reuse) | 0.4 to 0.5 s | identical |

Real SoCal timings still have to be measured on Rod's PC.

## ADR-001: Faster per-way clipping and projection in the SVG renderer (v2.3)

**Date:** 2026-11-24 · **Status:** accepted · **Branch:** `claude/project-thread-l341wt` (off `feature/on-demand-maps`)

### Context
Los Angeles from the Southern California PBF took 340 s for a City-only
centerline map (job 5dfd433e). `svg_rendering_seconds` was 146.9 s of that
for 269,130 ways. In `create_svg`, every way was:

- projected separately with `shapely.ops.transform` inside `DataFrame.iterrows()`;
- clipped with a full GEOS overlay against the whole municipal boundary
  (thousands of vertices), once per layer it is drawn in, and again for
  each buffered polygon in outline mode.

Most ways in a large city lie entirely inside or entirely outside the
clipping area, so nearly all of that overlay work produced either the way
unchanged or nothing.

### Decision
1. Project all feature geometries in one vectorized call
   (`project_geometries`, same pyproj transformer, same coordinates).
2. Iterate plain column lists instead of `iterrows()`.
3. Clip through `clip_to(geom, area)` with the boundary and the regional
   context ring prepared (`shapely.prepare`):
   - disjoint from the area: return empty, no overlay;
   - strictly inside the area: overlay against a small rectangle around the
     geometry instead of the detailed boundary;
   - crossing or touching the edge: the original overlay.

The "strictly inside" case deliberately still runs a (cheap) overlay rather
than returning the geometry unchanged. Returning it unchanged was tried and
changed ring start points and orientation in outline mode, which would make
SVGs differ from v2.2. The small-rectangle overlay reproduces the v2.2 output
exactly.

### Compatibility
- Exported SVGs are byte-identical to v2.2 for City-only and Regional,
  centerline and outline (checked on the synthetic benchmark at two sizes and
  in `backend/tests/test_render_fast_paths.py`).
- No change to the API, CLI, cache formats, framing (78% / 95%) or SVG groups.
- Changing the generator source invalidates finished-SVG cache entries by
  design, so each previously generated map is re-rendered once from its
  cached geography on its next request.

### Evidence (synthetic benchmark, Linux, 4 vCPU, Python 3.13)
`python backend/benchmark_render.py --grid 160` (51,526 ways, 4,000-vertex boundary):

| Mode | v2.2 wall | v2.3 wall | Speedup |
|---|---|---|---|
| City-only centerline | 13.7 s | 2.3 s | 6.0x |
| City-only outline | 17.4 s | 5.2 s | 3.3x |
| Regional centerline | 18.4 s | 3.7 s | 5.0x |
| Regional outline | 23.1 s | 5.2 s | 4.4x |

These are synthetic numbers. Real-data LA numbers follow.

### Evidence (real LA data, Rod's Windows PC, Python 3.12, 2026-11-24)
Los Angeles from `socal-latest.osm.pbf`: City-only, Fine, centerline, paths
on, boundary hidden; 269,130 ways. `77b4979` (v2.2) versus `f9ffbd3`. Cached
runs read existing cached geography, so there is no PBF import.

| Stage | v2.2 full (job 5dfd433e) | v2.2 cached (2 runs) | `f9ffbd3` cached (2 runs) | `f9ffbd3` full (1 run) |
|---|---|---|---|---|
| PBF import | 179.9 s | skipped | skipped | 215.8 s |
| Cache write / read | about 13 s (write) | 7.1 / 7.0 s (read) | 7.8 / 7.2 s (read) | about 12 s (write) |
| SVG rendering | 146.9 s | 145.0 / 141.9 s | 35.7 / 35.5 s | 37.9 s |
| Generator total | 340.1 s | 152.1 / 148.9 s | 43.5 / 42.7 s | 265.7 s |

- Rendering is about 4x faster; the cached total is about 3.5x faster.
- Rod's own run in the app (job 5a2ab87a, cached geography): cache read 7.1 s,
  rendering 33.8 s, generator total 40.9 s; about 45 s as Rod timed it. Its SVG
  has the same SHA-256 as below.
- All five benchmark SVGs and the original job SVG share SHA-256
  `8ab52b0fdf118cd884cb70616f20ab65c90e3732f20a6bbdfdd479e31ec22765`.
- This change does not touch the import code. The slower import in the single
  full run was not investigated, so the 340.1 s versus 265.7 s totals are not
  a controlled comparison.
- Not measured on real data: outline mode, Regional mode, other cities, memory.

### Not addressed (next candidates)
- PBF import (`feature_retrieval_seconds`, 179.9 s for LA, 53% of the run):
  full scan of the regional extract with an in-memory location index.
  Addressed by ADR-002.
- Outline mode's single `unary_union` of all road polygons (now the largest
  remaining cost in outline mode on the benchmark).
- GeoJSON geographic cache read/write (~13 s inferred for LA).
