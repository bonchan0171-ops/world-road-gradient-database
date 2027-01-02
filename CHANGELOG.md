# Changelog

All notable changes to this project will be documented in this file.

The format is inspired by Keep a Changelog.
This project follows Semantic Versioning.

---

## v1.24.0 - 2027-01-03

### Added

- Rotatable 3D view （回せる3D表示） in the browser viewer: after
  loading a GPX file, drag (mouse/touch) to rotate the route freely,
  wheel/pinch to zoom, double-click or the reset button to restore
  the initial angle, and an auto-rotate toggle. The route is lifted
  by its elevation into a gradient-colored ribbon (green → yellow →
  orange → red) over a plain ground grid, with start / goal /
  highest-point markers (labels merged when they share a point) and
  a north arrow that follows the rotation. Height is exaggerated for
  readability and the factor is shown on the page. Drawn locally with
  Canvas 2D — no extra library, no data leaves the browser.

### Fixed

- Share-card text overlap: marker labels that share a point (goal =
  highest point, start = goal on a loop, or points that nearly
  coincide in the projection) are merged into one label, and label
  placement keeps labels next to their points while avoiding
  text-to-text overlap and panel overflow. The badge font size is
  now derived from the estimated text width so long climb names
  (e.g. 「クロワ・ド・フェールの約33%スケール！」) fit inside the
  badge pill. Applied to the SVG card and the browser viewer's PNG.

---

## v1.23.2 - 2027-01-01

### Changed

- Terrain card marker labels now sit right next to their points
  (start / goal / highest point). Only text-to-text overlap (and
  overflowing the map panel) is avoided; a label may touch its own
  marker. Applied to the SVG/PNG cards and the browser viewer; the
  README sample cards were regenerated.

---

## v1.23.1 - 2027-01-01

### Fixed

- Terrain card text overlap: the footer is now two lines (source line
  left-aligned, WRGD viewer URL right-aligned on the next line, URL
  schemes omitted) so a long attribution URL no longer collides with
  the WRGD URL. Marker labels that share a point (e.g. goal = highest
  point) are merged into one label, and label placement avoids other
  labels and markers. The right-panel legend spacing was tightened so
  it stays inside the panel. Applied to the SVG/PNG cards and the
  browser viewer; the README sample cards (Mt. Fuji Subaru Line,
  Mt. Takao, Hakuba Happo-One) were regenerated.

---

## v1.23.0 - 2027-01-01

### Added

- Tour de France climb comparison （ツール比較）: each detected climb
  is compared with eight famous Tour climbs bundled as approximate
  public-source figures (checked 2027-01, source recorded per climb
  in `tour_climbs.json`) — アルプ・デュエズ (Alpe d'Huez),
  モン・ヴァントゥ (Mont Ventoux), トゥールマレー (Tourmalet),
  ガリビエ (Galibier), オービスク (Aubisque),
  クロワ・ド・フェール (Croix de Fer), グラノン (Granon), and
  プランシュ・デ・ベル・フィーユ (Planche des Belles Filles),
  each with distance, elevation gain, average/maximum gradient, and
  summit elevation. The CLI report and the browser viewer's climbs
  table show which famous climb the gradient feels like (closest
  average gradient), the scale (geometric mean of the distance ratio
  and the ascent ratio, e.g. "about 50 % scale of Alpe d'Huez"), and
  the famous climb whose overall shape (distance, ascent, average
  gradient) is closest. The share-card badge now carries the
  comparison ("アルプ・デュエズの約50%スケール！"), with the
  category guide moved to the card subtitle. A guide for fun, not an
  official category or difficulty rating; famous-climb figures vary
  with where the climb is taken to start and finish. In Python:
  `wrgd.tour_climbs` (`load_famous_climbs` / `compare_climb` /
  `format_tour_comparison`).

## v1.22.0 - 2027-01-01

### Added

- Rally stage preview （ラリーコース下調べ, `wrgd rally`, plus a
  matching browser-viewer picker with map, hairpin markers, and
  elevation profile): five famous special stages — Rally Japan
  Lake Mikawako （三河湖, 13.98 km power stage in 2026) and Nukata
  （額田, 20.49 km), Rallye Monte-Carlo Col de Turini
  （コル・ド・テュリニ, 23.45 km La Bollène-Vésubie/Moulinet in
  2027), Rally Finland Ouninpohja （オウニンポーヤ, 32.98 km full
  length in 2024; bundled line covers the central part), and Rally
  Sweden Vargåsen （ヴァルゴーセン, 14.21 km in 2018; bundled line
  covers the central part of the Colin's Crest road). For each
  stage: distance (official and approximate line), cumulative
  ascent/descent, elevation range, steepest hill (average over
  about 300 m), gradient distribution, corner/hairpin counts with
  left/right split and winding per km, an estimated crest count
  (undulations that might make a car jump), and a toughness grade
  S/A/B/C/D (score = winding×2 + ascent per km÷5 + steep share×20
  + crests per km×4; an estimate, not an official difficulty).
  Stage lines are approximate lines connecting main passing places
  (public information) along OpenStreetMap roads
  (© OpenStreetMap contributors, ODbL); no official course map is
  reproduced. Elevation profiles were sampled about every 100 m
  from the GSI elevation tiles in Japan （出典：国土地理院） and
  Copernicus DEM GLO-30 (ESA) elsewhere, and are estimates that
  differ from the actual competitive route and official figures.
  In Python: `wrgd.rally` (`load_stages` / `analyze_stage`).

## v1.21.0 - 2027-01-01

### Added

- Terrain card （地形図カード, `--terrain-card card.svg` / `.png` for
  `analyze` and `demo`, plus a matching browser-viewer PNG button):
  a hillshade-style terrain map of the area around the route —
  hypsometric tint (green lowlands to brown/white heights), hillshade
  from a north-west light source, and contour lines — with the
  gradient-colored route, start/goal/highest-point markers, a plain-
  language legend, a scale bar, a north arrow, distance/ascent/
  descent/highest-point stats, and the elevation source attribution
  on the card. `--terrain-card-hide-location` (viewer checkbox)
  leaves out the title and coordinates. Elevation comes from the
  same DEM as the analysis (GSI tiles / Copernicus DEM / DEM file);
  in the viewer it is fetched only when the button is pressed, which
  sends the coordinate range to the GSI tile server (Japan) or
  Open-Meteo (elsewhere), as noted on the page. The terrain look
  depends on the DEM resolution and is not a substitute for an
  official topographic map. The idea of asking an AI for map making
  and terrain analysis follows an introduction to QGIS Copilot;
  QGIS itself is not used and no code was reproduced. In Python:
  `wrgd.visualization.terrain_card` (`write_terrain_card` /
  `build_terrain_card_svg`).

## v1.20.0 - 2026-12-31

### Added

- Climbing mode （ロッククライミング向け, `--mode climbing` for
  `analyze` and `demo`, plus a matching browser-viewer mode): the
  track is split into the approach walk (distance, cumulative
  ascent/descent, steepest part as the steepest average over about
  100 m, and a time estimate of 3 km/h on the flat plus 1 hour per
  300 m of ascent, no breaks) and an estimated rock wall — the
  steepest continuous section (gradient 100 % or more, at least
  5 m of height) with the largest height — with wall height,
  horizontal distance, angle from height ÷ horizontal distance, a
  rough angle guide (under 55° slab （スラブ（緩い）), 55–80° near
  vertical （垂直に近い）, 80° or more overhang-like
  （オーバーハング気味）), and a Tokyo Tower (333 m) conversion of
  the wall height. This is an estimate from the track and elevation
  only and does not guarantee the actual wall angle, climbability,
  or safety. The share card becomes an approach-and-wall record
  ("高さ◯mの壁！" badge) with no place names, coordinates, or map.
  In Python: `wrgd.analysis.analyze_climbing`.

## v1.19.0 - 2026-12-31

### Added

- Orienteering mode （オリエンテーリング向け, `--mode orienteering`
  for `analyze` and `demo`, plus a matching browser-viewer mode):
  a leg-by-leg review of a GPX track. Waypoints (`wpt`) are treated
  as controls and the track is split into legs (start → each control
  → finish; a waypoint near the track start/end becomes the
  start/finish name), each with straight-line distance, run distance,
  detour ratio (run ÷ straight), ascent/descent, and time/pace when
  the GPX has timestamps, plus the most-detoured leg and the
  toughest leg (most ascent per km, a rough guide). Without
  waypoints, only the totals are reported (distance, cumulative
  ascent/descent, duration, average pace). Passing points are
  estimated as the nearest track point in order and may differ from
  the actual punch; this is an estimate, not official results or lap
  analysis. The share card becomes a leg review ("◯レッグ完走！"
  badge, detour ratio, control count, average pace) with no place
  names, coordinates, or map. The presentation idea follows the
  post-race review of Handrail, an orienteering event-support tool
  (https://handrail.irohaori.work/); no text, images, design, or
  code were reproduced. In Python: `wrgd.analysis.analyze_orienteering`
  (with `load_gpx_orienteering_inputs` for GPX waypoints/times).

## v1.18.0 - 2026-12-31

### Added

- Yearly recap （年間ふりかえり）: `wrgd recap <files...> [--year 2026]`
  and a matching browser-viewer section aggregate multiple GPX files
  and Google Maps Timeline JSON files into one year — active days,
  total distance (with a Tokyo-to-city distance comparison), cumulative
  ascent/descent (converted to Mt. Fuji / Tokyo Tower counts), highest
  point reached, steepest hill (about 300 m average), corner and
  hairpin totals (GPX only), a month-by-month breakdown, and playful
  titles. The presentation idea follows year-end activity recaps; no
  text, images, or design were reproduced, and conversions/titles are
  rough guides, not official ratings. Files are processed locally only
  and totals contain no coordinates or place names; the viewer's recap
  card PNG likewise shows totals only. Elevation is taken from GPX
  records, and fetched only when the CLI is explicitly given `--dem`.
  Dates are attributed in Japan time. In Python: `wrgd.recap`
  (`build_recap` / `load_activity`).

## v1.17.0 - 2026-12-31

### Changed

- Route check depression detection （窪地判定）: the evacuation /
  wheelchair route check now estimates depressions where water might
  collect from an elevation grid around the route (about 10 m
  spacing, preferring the roughly 5 m GSI DEM5A tiles over 1 m data,
  falling back to DEM10B), using a priority-flood fill — the depth
  between the filled DEM and the original DEM flags cells where water
  would pond, following the idea of QGIS/GRASS r.fill.dir depression
  extraction (reference:
  https://qiita.com/koukita/items/956c2b94a66f8209c657 — method
  only, no text or images reproduced). Spots where the route crosses
  a depression are reported with an estimated depth in the CLI and
  the browser viewer, and `--avoid-depressions` (viewer checkbox)
  re-searches with the recommended route's depressions excluded,
  like `--avoid-bridges`. If the grid cannot be built, the previous
  profile-based low-section check is used as a fallback. This is a
  terrain-only estimate: drainage facilities and artificial
  structures can make the real situation differ, and it is not a
  substitute for official hazard maps or live information, nor a
  guarantee of safety. In Python: `wrgd.depression`
  (`build_depression_grid` / `fill_depression_depths`).

## v1.16.0 - 2026-12-30

### Added

- Ekiden course preview （駅伝コース下調べ） and Hakone 5th-section
  simulator （山登り5区シミュレーター）: `wrgd ekiden` lists six
  bundled races — 箱根駅伝 (10 sections), ニューイヤー駅伝 (7),
  出雲駅伝 (6), 全日本大学駅伝 (8), 全国高校駅伝・男子 (7) and
  ・女子 (5) — and `--race hakone --section 5区` reports the
  distance, cumulative ascent/descent, steepest hill (about 300 m
  average), gradient distribution, and a Tour-de-France-style
  category guide (HC / 1–4級 from cumulative ascent; an estimate,
  not an official rating). Section lines are approximate lines built
  by connecting relay points and main passing places (public
  information) along OpenStreetMap roads
  (© OpenStreetMap contributors, ODbL); elevation profiles were
  sampled about every 100 m from the GSI elevation tiles
  （出典：国土地理院） and are bundled, so no download is needed.
  Lines and elevations are approximate and differ from the actual
  racing line and official figures; official section distances are
  from each race's public information (checked December 2026).
  `wrgd ekiden --pace 4:30` simulates the Hakone 5th section
  （小田原→芦ノ湖） from a flat pace using the gradient
  energy-cost regression of Minetti et al. (2002), with downhill
  speed-up capped at 15 % and uphill slowdown capped at 3×,
  printing the estimated time and 1 km splits. The browser viewer
  gains an ekiden section with race/section pickers, the section
  line on the map, an elevation-profile chart, and the simulator.
  In Python: `wrgd.ekiden`.

## v1.15.0 - 2026-12-30

### Added

- Google Maps Timeline import （Googleマップ タイムライン履歴の取り込み）:
  `wrgd timeline Timeline.json` reads an exported Timeline file and
  reports the period, active days, total distance, route segments and
  stay count — without printing place names or coordinates. Supported
  formats: the Android on-device export (`Timeline.json`,
  `semanticSegments` / `rawSignals`), the iOS on-device export
  (`location-history.json`, `geo:` coordinates), and legacy Google
  Takeout files (`Records.json` with `latitudeE7`/`longitudeE7`, and
  Semantic Location History monthly files with `timelineObjects`).
  Timeline moved to on-device storage in 2024, so current exports come
  from the phone; Google publishes no official schema, so parsing is
  permissive and skips unreadable entries. `--from` / `--to` filter by
  period, and `--dem gsi` (or a GeoTIFF) adds cumulative ascent/descent
  estimates. The browser viewer gains a Timeline section that draws
  past routes as a heatmap-style overlay (frequently travelled roads
  show darker), with period filtering and a place-hidden record card
  (totals only: no place names, coordinates, or map). Privacy: files
  are processed locally only — in the browser nothing is uploaded and
  no elevation lookup is made; the CLI sends coordinates to the GSI
  tile server only when `--dem gsi` is explicitly given, and says so.
  In Python: `wrgd.timeline`.

## v1.14.0 - 2026-12-29

### Added

- Walking-route check （帰宅/避難ルート確認 and
  車椅子/ベビーカールート）: `wrgd route --from 名古屋駅 --to 金山駅 名古屋市`
  (place names or `lat,lon`) fetches up to three walking-route
  candidates from the public Valhalla demo server (FOSSGIS, fair use)
  with place search via Nominatim (OSMF, max 1 request/second), and
  reports distance, walking-time estimate, cumulative ascent/descent,
  the steepest slope over about 100 m, bridges and steps (matched via
  Valhalla trace_attributes against OpenStreetMap data), and
  low-lying sections estimated from GSI elevation tiles
  （出典：国土地理院）. Evacuation mode ranks fewer bridges / fewer
  low sections first; `--avoid-bridges` re-searches excluding the
  first route's bridges. Wheelchair mode (`--mode wheelchair`) uses
  Valhalla's wheelchair pedestrian type with hill avoidance and a
  large step penalty, and ranks by steep-section share using the
  sidewalk/ramp design guides (5 % / about 8.3 % = 1/12) as a rough
  scale. The browser viewer gains the same check with a map
  (purple = bridges, light blue = low sections). This is a
  fair-weather planning aid: not a substitute for official hazard
  maps or live closure information, and no guarantee of safety or
  passability. In Python: `wrgd.route_check`.

## v1.13.0 - 2026-12-29

### Added

- Runner and trail-running modes: `--mode run` reports a
  hill-training record （坂道トレーニングの記録） — distance,
  cumulative ascent/descent, the steepest hill (steepest average
  over about 300 m), the slope distribution by distance
  （平坦 under 3 %, ゆるい 3–6 %, 急 6 % or more), a training level
  from ascent per km (a rough guide), and a Tokyo Tower conversion.
  `--mode trail` reports a trail-running record instead: cumulative
  ascent （累積標高）, effort km (distance km + cumulative ascent
  m / 100, the usual trail-running measure of effective distance),
  the highest point, the steepest climb, and the steepest descent
  (the leg-breaking downhill), both over about 300 m. Unlike hike
  mode (summit check and course time), trail mode is about
  cumulative ascent and effort km. Both work on `wrgd analyze` and
  `wrgd demo`, get their own share cards
  ("累積◯◯mを駆け上がった！" / "累積標高◯◯m制覇！" badges), and
  the browser viewer gains ランナー / トレイルラン modes. In Python:
  `wrgd.analysis.analyze_run` / `analyze_trail`.

## v1.12.0 - 2026-12-29

### Added

- Resort slope check （ゲレンデ下調べ） for skiers and snowboarders:
  pick a resort and a course in the browser viewer (or run
  `wrgd gelande --resort happo --course 兎平ゲレンデ`) to measure the
  course before you go — distance, vertical drop, average slope, and
  the steepest slope over about 100 m with the beginner/intermediate/
  advanced guide (an estimate, not an official rating), drawn on the
  map colored by slope angle. Course lines are named
  `piste:type=downhill` ways from OpenStreetMap
  (© OpenStreetMap contributors, ODbL), bundled as static data for
  eight resorts （白馬八方尾根、志賀高原、ニセコ、野沢温泉、苗場、
  蔵王温泉、ルスツ、富良野； 373 courses); elevation comes from the
  GSI elevation tiles （出典: 国土地理院）.

## v1.11.0 - 2026-12-28

### Added

- Ski/snowboard mode for skiers and snowboarders: `--mode ski`
  (alias `--mode snowboard`) on `wrgd analyze` (and `wrgd demo`)
  reports a run record （滑走の記録） — runs separated from lifts
  (estimate: split where elevation reverses by 10 m or more, count
  descents of at least 30 m over at least 100 m), run and lift
  counts, total ski distance, total vertical drop, the steepest
  slope (steepest average over about 100 m, in degrees and percent,
  with a beginner/intermediate/advanced guide of under 20° /
  20–30° / 30° or more), the slope distribution by distance, and
  the longest run. The share card gets a run-record version
  ("最大斜度◯度を滑走！" badge), and the browser viewer gains a
  スキー/スノボ mode. In Python: `wrgd.analysis.analyze_ski`.

## v1.10.0 - 2026-12-28

### Added

- Hike mode for hikers: `--mode hike` on `wrgd analyze` (and
  `wrgd demo`) reports a mountain record — summit check (estimate:
  highest point mid-route, at least 100 m of climbing before it and
  50 m of descent after it), total ascent/descent, distance, highest
  and lowest points, the steepest section and the number of steep
  sections (average 15 % or more over about 300 m), a course-time
  estimate (classic rule of thumb: 4 km/h on the flat plus 1 hour
  per 300 m of ascent, breaks not included), and a conversion of the
  total climb into Tokyo Towers (333 m) and Mt. Fujis (3776 m).
  The share card gets a mountain version too ("標高◯◯m 登頂！"
  badge, ascent/descent, steepest section, course-time estimate),
  and the browser viewer gains a mode switch （自転車 / バイク / 山）
  that switches the report and the PNG share card. In Python:
  `wrgd.analysis.analyze_hike`.

## v1.9.0 - 2026-12-28

### Added

- `--dem gsi`: elevation from the free GSI (Geospatial Information
  Authority of Japan) elevation tiles for routes in Japan — DEM1A
  (airborne laser survey, about 1 m) where available, falling back to
  DEM5A (about 5 m) and DEM10B (about 10 m). Only tiles along the
  route are downloaded and cached; the report names the dataset used
  and credits 国土地理院. The browser viewer uses the same tiles for
  Japanese routes before falling back to Open-Meteo.

## v1.8.0 - 2026-12-27

### Changed

- Share-card image is now a single bird's-eye view instead of a plan
  view plus elevation profile: the route is lifted by its elevation
  into a ribbon (oblique projection, auto-rotated so the route flows
  left to right), colored by gradient, with a ground footprint,
  start / goal / highest-point markers, sharp and hairpin corner
  rings, and a north arrow. The corners and the ups and downs show in
  one picture; the height exaggeration factor is printed on the card.
  Applies to both the browser viewer PNG and the CLI SVG.

## v1.7.0 - 2026-12-27

### Changed

- Share-card image is now plan-view based: the hero is the route shape
  seen from above, colored by gradient, with start / goal / highest-point
  markers, sharp and hairpin corner rings, a north arrow, and a scale
  bar. The elevation profile is shown small alongside, with a
  plain-language legend for the line colors. Applies to both the browser
  viewer PNG and the CLI SVG.

## v1.6.0 - 2026-12-27

### Added

- Share-card image: turn an analysis result into one picture you can post
  on social media — distance, ascent, highest point, steepest gradient,
  corner and hairpin counts, a climb-category badge, and the elevation
  profile. The browser viewer downloads it as a PNG; the CLI writes an
  SVG with `--share-card` (`analyze` and `demo`, demo also writes
  `share_card.svg` by default). In Python:
  `wrgd.visualization.write_share_card`

## v1.5.0 - 2026-12-27

### Added

- Corner detection for motorcycle riders (`wrgd.analysis.analyze_corners`):
  corner count, hairpins, left/right split, and winding (corners per km),
  shown by `analyze` and `demo`. Categories (gentle / medium / sharp /
  hairpin) are estimates from the total change of direction
- Browser GPX viewer: corner summary plus sharp/hairpin markers on the map

## v1.4.0 - 2026-12-27

### Added

- Climb detection (`wrgd.analysis.detect_climbs`) with Tour de France-style
  categories (HC / Cat 1-4, estimate), shown by `analyze` and `demo`
- `--dem auto`: automatic Copernicus DEM GLO-30 tile download with cache
  (`--dem-cache`, default `~/.cache/wrgd/dem`)
- Browser GPX gradient viewer at `docs/viewer/` (drag & drop, elevation
  profile, climb list; Open-Meteo Elevation API fallback)


## v1.3.0 - 2026-12-27

### Fixed

- Declared `matplotlib` as a runtime dependency in `pyproject.toml`
  (it was imported by the CLI but missing from package dependencies)

### Added

- `wrgd demo` zero-setup demo that generates a deterministic synthetic
  mountain-pass route and DEM, then writes an elevation profile PNG,
  segment GeoJSON, and interactive gradient map
- README quick start with `pip install wrgd` and `wrgd demo`, CI/PyPI/
  license badges, and a demo elevation-profile image

- `NetworkEdge.bridge` and `NetworkEdge.tunnel` attributes populated from OSM
  `bridge=yes` and `tunnel=yes` tags
- `NetworkPathSummary` and `wrgd.network.summarize_network_path()` for network
  path distance and road-attribute summaries
- `NetworkRouteAnalysis` and `wrgd.app.analyze_network_route()` to combine OSM
  road summaries with DEM-backed road statistics
- `wrgd.io.write_network_route_json()` to export complete Network Route
  analysis results
- Completed the Network Route Analysis Example documentation with fixture-based
  inputs, required arguments, outputs, and optional full-analysis JSON usage
- Documented Network Route Analysis JSON, GeoJSON, and CSV output fields,
  distance sources, and missing-radius serialization
- Added optional bridge, tunnel, and road-type filters to Network Route search
- Added whole-network road attribute summaries and JSON export
- Added `wrgd.io.write_road_network_geojson()` and Network-only CLI export of
  every road edge as an individual LineString Feature, alongside summary JSON
- Added `RoadNetworkTopologySummary` and
  `wrgd.network.analyze_network_topology()` for physical degrees, node
  classifications, and undirected connected components
- Added `wrgd.io.write_road_network_topology_json()` and the Network-only
  `--topology-json` CLI option
- Added Python 3.12 and 3.14 CI matrix coverage
- Added Dependabot weekly version update monitoring for pip and GitHub Actions

---

## v1.2.0

### Added

- `wrgd.app.analyze_network_path()` for DEM-backed NetworkPath road analysis

### Improved

- Documented the distinction between NetworkPath route finding and DEM-backed
  Network Route Analysis integration

---

## v1.1.0

### Added

- Documentation for `estimate_radius()`, `classify_curve()`, `CurveCategory`,
  `CurvatureResult.category`, and `RoadStatistics.average_radius`
- Current curvature radius category thresholds and non-finite radius behavior

### Improved

- Clarified that curvature helpers belong to the `wrgd.geometry` Module API and
    are distinct from the top-level Stable API

---

## v1.0.0

### Added

- Stable 1.0.0 API definition based on the documented top-level WRGD exports
- API Stability Policy and API Freeze documentation for the 1.0.0 public API
- Purpose-based Feature Navigation with the README `Find by Goal` section
- OSM fixture-based CI execution for `network_route.py`

### Improved

- Stabilized CI execution for representative Examples without external DEM downloads
- Synchronized Example inputs, fixtures, documentation, and GitHub Actions workflows
- Clarified the distinction between the top-level Stable API and advanced Module API

### Quality

- Verified package, Example, OSM fixture, documentation, and CI integration workflows
- Prepared the v1.0.0 release candidate without promoting development-only API fields

---

## v0.30.2

### Fixed

- Fixed `curvature_statistics.py` CI failure caused by referencing the unavailable `RoadStatistics.average_radius` attribute.
- Calculated average curvature radius from finite `CurvatureResult.radius_m` values while retaining `RoadStatistics.min_radius` for the minimum radius.

---

## v0.30.1

### Fixed

- Fixed GitHub Actions examples by generating a deterministic DEM fixture during CI.
- Added `curvature_statistics.py`, `network_route.py`, and `interactive_map.py` as tracked examples.
- Synchronized `README`, `examples/README`, and the CI example list.
- Fixed `curvature_statistics.py` to use the stable `RoadStatistics.min_radius` API.

---

## v0.30.0

### Added

- Public API export review for `src/wrgd/__init__.py` and explicit top-level `__all__` documentation
- README section for the advanced module API and API stability policy
- CI workflow expansion to execute representative example scripts and build the package after test coverage
- README examples aligned with the actual `examples/` scripts and duplicate/omitted references resolved

### Improved

- Documentation consistency across README, examples, and package-public API descriptions
- Validation coverage for example execution and packaging checks in CI

### Quality

- Verified the package entrypoint and documentation remain aligned with the implemented public API
- Maintained existing Ruff, Black, mypy, and pytest checks without altering the publish workflow

---

## v0.29.0

### Added

- README and example synchronization for public usage patterns and module-level entrypoints
- Documentation updates covering API stability expectations and the available advanced integrations
- Example and workflow validation tasks for documentation correctness and release readiness

### Improved

- Consolidated README examples for quick-start, Python API, and analysis workflows
- Clarified the distinction between stable top-level APIs and lower-level module APIs
- Updated release-facing documentation to reflect actual package usage and package build validation

### Quality

- Cross-checked examples against the implemented package surface and package metadata
- Kept CI and packaging checks aligned with the current repository workflow

---

## v0.28.0

### Added

- Three-point road curvature analysis with local metre coordinate conversion
- `CurvatureResult`, `calculate_turn_angle()`, `calculate_curvature()`, and `analyze_curvature()` APIs
- Curvature statistics in `RoadStatistics`: average curvature, maximum curvature, minimum radius, and Sharp Curve count
- Optional curvature attributes for GeoJSON and GeoPackage segment output
- README documentation and Python API example for road curvature analysis

---

## v0.27.0

### Added

- GeoPackage export with the `GeoPackageWriter` API
- `--gpkg` CLI option for exporting the `road_segments` layer
- EPSG:4326 LineString geometries with longitude/latitude coordinate order
- GeoPackage attributes for distance, gradient, elevation, difficulty, score, and color
- GeoPackage Writer and CLI integration tests
- README usage examples for CLI, Python API, and QGIS

---

## v0.26.0

### Added

- `--interactive` CLI option for GIS exports
- Automatic `segments.geojson` generation in the specified output directory
- Automatic `interactive_map.html` generation with Leaflet
- Clickable Leaflet segment popups with road analysis properties
- README usage example for Interactive GIS Export
- CLI tests for interactive output paths and export calls

---

## v0.25.0

### Added

- `wrgd analyze` subcommand (backward compatible)
- `wrgd map` interactive map CLI
- Automatic Segment GeoJSON generation
- Automatic Leaflet HTML generation
- Offline standalone HTML map
- Interactive segment popup
- CLI map integration tests

---

## v0.24.1

### Added
- Interactive Leaflet map export
- Embedded GeoJSON for offline HTML viewing
- Gradient legend
- Segment popup (distance & gradient)

## v0.24.0

---

# Changelog

## v0.23.0 (2026-08-27)

### Added

- Geo Heatmap support for segment-based GeoJSON export
- `gradient_to_color()` utility for hexadecimal RGB color generation
- Automatic `color` property in `GeoJSONWriter.write_segments()`
- New visualization package (`wrgd.visualization`)
- Example: `examples/segment_geojson.py`
- GeoJSON color export unit tests

### Improved

- Updated README with Geo Heatmap documentation
- Updated examples documentation for Segment GeoJSON

### Quality

- Ruff / Black / mypy passed
- pytest: 78 passed


---

## v0.22.0

### Added

- CLI now displays road difficulty and evaluation score
- CSV export includes difficulty level, difficulty name, and score
- JSON export includes difficulty object and evaluation score
- GeoJSON Writer supports Feature properties
- GeoJSON Writer supports segment-by-segment Feature export

### Improved

- GitHub Actions updated for Node.js 24 compatibility
- Test coverage maintained at 95%
- Total test suite expanded to 71 passing tests

---

## v0.21.0

### Added

- Difficulty model (`DifficultyLevel`)
- Road statistics model (`RoadStatistics`)
- Analysis package (`wrgd.analysis`)
- Unit tests for difficulty and score calculation

### Improved

- Type safety with mypy
- Analysis API documentation
- Overall project quality and test coverage

---

## v0.20.0

### Added

- Road statistics analysis API (`calculate_statistics`)
- Difficulty evaluation API (`calculate_difficulty`)
- Road evaluation score API (`calculate_score`)
- CLI support for CSV and JSON export
- Elevation profile PNG export

### Improved

- API documentation and usage examples
- CLI usability and output options

---

## v0.19.0

### Added

- PyPI Trusted Publishing workflow
- GitHub Release automated publishing
- Python API examples
- CONTRIBUTING, SECURITY and CODE_OF_CONDUCT documentation

### Improved

- Packaging and release workflow
- Project documentation

---

## v0.18.0 - Sprint 17

### Added

- CLI CSV export support via `--csv`
- CLI JSON export support via `--json`
- Optional statistics file output while preserving the existing console report display

### Changed

- Updated CLI to support saving analysis statistics to CSV and JSON files without changing the existing screen output flow

---

## v0.17.0

### Added

- CLI-enabled road analysis execution
- Public API entrypoint cleanup for package usage
- README onboarding updates for Installation, Quick Start, and Python API
- Improved CLI user-facing error handling
- CLI input information display

### Changed

- Migrated the codebase to the `src/wrgd` package structure
- Updated tests to align with the new package layout

---

## v0.20.0 - Sprint 20

### Added

- README onboarding improvements for first-time users
- Beginner-friendly Quick Start and installation guidance
- New example scripts aligned with the README workflow
- API usage examples for `RoadStatistics`, `ElevationProfile`, `RoadSegmentBuilder`, and reader/writer classes

### Changed

- Reorganized `examples/` to provide clearer entrypoints for Quick Start, Python API, and CLI export workflows
- Expanded README and API documentation sections to improve consistency across usage examples

---

## v0.21.0 - Sprint 21

### Added

- Analysis API utilities for `calculate_statistics`, `calculate_difficulty`, and `calculate_score`
- Road evaluation helpers for statistics, difficulty, and score analysis

### Changed

- Updated analysis documentation and examples to reflect the new scoring workflow

---

## [Unreleased] - Sprint 31

### Added

- `RoadNetwork`, `NetworkNode`, and `NetworkEdge` models
- OSM XML Reader for road network input
- DEM-based `NetworkNode` elevation assignment
- `NetworkEdge` gradient calculation from node elevations
- CLI `--network` option
- Dijkstra shortest path via `shortest_path()`
- `NetworkPath` and `shortest_route()` API
- `RoadStatistics` generation from `NetworkPath`
- Difficulty / Score API integration tests for NetworkPath statistics

### Sprint 32

#### Added

- `RoadNetwork.path_coordinates()` for continuous NetworkPath coordinates
- NetworkPath to GeoJSON LineString integration using `GeoJSONWriter.write()`
- Network Route GeoJSON CLI with `--start-node` and `--end-node`
- Network Route mode error handling and GeoJSON properties for `node_ids`,
  `edge_ids`, and `distance_m`
- GeoJSON integration tests and CLI tests

---

## v0.14.0

### Added

- Road Statistics API (`RoadSegment.statistics()`)
- Unified road statistics retrieval
- Added unit test for `statistics()`

### Changed

- Updated Demo application to use the Statistics API
- Updated CLI to use the Statistics API

---

## [v0.13.0] - 2026-07-26

### Added

- Command Line Interface (CLI)
- Shared application utilities (`src/app.py`)
- Elevation profile visualization
- Demo application improvements

### Improved

- Refactored demo and CLI to share common logic
- Improved project structure and maintainability

### Quality

- 42 pytest tests passed
- Ruff passed
- Black passed
- mypy passed

---

## [v0.12.0] - 2026-07-26

### Added

- Demo application (`examples/demo.py`)
- Road analysis report
- Elevation profile visualization
- PNG export (`output/elevation_profile.png`)

### Improved

- README updated with demo instructions
- Demo screenshots and usage examples

### Quality

- 42 pytest tests passed
- Ruff passed
- Black passed
- mypy passed

---

## [v0.11.0] - 2026-07-22

### Added

- GPX elevation (`<ele>`) output support
- Backward-compatible GPXWriter
- Unit tests for GPX elevation support
- Validation for invalid point formats

### Improved

- README updated with GPX elevation examples

### Quality

- 42 pytest tests passed
- Ruff passed
- Black passed
- mypy passed

---

## [v0.10.0] - 2026-07-22
...

### Added

- GPXWriter implementation
- GPX 1.1 export support
- GPXWriter unit tests

### Improved

- README updated
- Architecture diagram updated
- Supported formats table added

### Quality

- 39 pytest tests passed
- Ruff passed
- Black passed
- mypy passed

### Known Issues

- When using NumPy 2.5.x, a `DeprecationWarning` may be emitted by the Rasterio dependency when loading DEM files.
- This warning originates from Rasterio, not WRGD, and does not affect functionality.

---

## [v0.9.0] - 2026-07-20

### Added

- GeoJSONReader
- GeoJSONWriter
- GPXReader
- GeoJSON unit tests
- GPX unit tests

### Improved

- README
- API Overview

---

## [v0.8.0] - 2026-07-17

### Added

- Ruff
- Black
- mypy
- pytest-cov
- CHANGELOG.md

### CI

- Improved GitHub Actions

### Documentation

- README improvements

---

## [v0.7.0] - 2026-07-13

### Added

- ElevationProfile class
- Cumulative distance calculation
- Elevation profile generation
- Maximum / Minimum elevation
- Total ascent / descent

### CI

- GitHub Actions for automatic pytest execution

### Documentation

- README improvements
- LICENSE (MIT)
- CONTRIBUTING.md

---

## [v0.6.0] - 2026-07-12

### Added

- RoadSegmentBuilder
- Automatic DEM elevation lookup
- Automatic distance calculation
- Automatic gradient calculation

---

## [v0.5.0] - Sprint 4

### Added

- RoadSegment class
- Distance summary
- Average gradient
- Validation checks

---

## [v0.4.0] - Sprint 3

### Added

- calculate_distance()
- calculate_gradient()

---

## [v0.3.0] - Sprint 2

### Added

- DEMLoader
- GeoTIFF support
- Elevation lookup
- Out-of-range validation

---

## [v0.2.0] - Sprint 1

### Added

- DEM dataset research
- Dataset comparison

---

## [v0.1.0] - Sprint 0

### Added

- Repository creation
- Development environment
- pytest setup