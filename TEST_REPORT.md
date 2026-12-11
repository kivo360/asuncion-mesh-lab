# TEST_REPORT.md — Executed tests and results

Format: date | suite | command | result | notes. Only executed runs are recorded.

| Date | Suite | Command | Result | Notes |
|---|---|---|---|---|
| 2026-12-11 | rf_engine unit | `uv run pytest tests/rf -q` | 54 passed | FSPL/Fresnel anchors, P.526 J(v) (ν=0→6.02 dB, ν=1→13.92 dB), P.838-3 spot-check vs Table 5 <1%, coverage grid determinism |
| 2026-12-11 | analytics unit | `uv run pytest tests/analytics -q` | 37 passed | candidates pruning/KD-tree, optimizer known-solution, seeded netsim reproducibility, battery shutdown math, BOM sums |
| 2026-12-11 | api unit | `uv run pytest tests/api -q` | 23 passed | store CRUD roundtrips, routers, hardware catalog, validators |
| 2026-12-11 | tiles unit | `uv run pytest tests/tiles -q` | 15 passed | PNG round-trip incl. odd widths; terrarium math vs synthetic DEM ±3 m; tippecanoe blob-concat merge asserts both layer bodies |
| 2026-12-11 | api_analytics | `uv run pytest tests/api_analytics -q` | 20 passed | synthetic DEM/parquet fixtures; `integration`-marked real-data tests run in default pass (~14 s) |
| 2026-12-11 | full backend | in-process pytest runner | **150 passed, 0 failed, 0 errors** (~30-44 s) | pytest CLI shim bypass (see STATE); all suites green together |
| 2026-12-11 | web gates | `bun run typecheck` + `bun run build` | clean / static build OK | production build 30.8 s |
| 2026-12-11 | terrain tile accuracy | 4-point spot-check vs terrain.tif (z14) | ≤0.8 m error | terrarium decode vs rasterio sample |
| 2026-12-11 | link physics | curl `/api/rf/link` Centro 390 m | FSPL 99.5 dB = Friis hand-calc ✓ · margin +39.5 dB · MCS9 78 Mb/s | same numbers through UI budget grid |
| 2026-12-11 | optimizer budget sweep | budgets 2000/8000/20000 USD | nodes 8→28→61 · coverage 0.684→0.736→0.847 · cost ≤ budget | honest method labels; baselines included |
| 2026-12-11 | seeded reproducibility | traffic seed 7, two runs | identical time_series | in-suite determinism test |
| 2026-12-11 | UI end-to-end (agent-browser) | link / optimize / traffic / blackout / candidates flows | LINK VIABLE +39.5 dB with chart; optimize config→result; traffic replay T+003 with routed/dropped/p50 chips; blackout summary + recommendations + replay; candidates overlay "354 candidates · 8450 links · 8450 viable" | screenshots reviewed; defects found & fixed during loop (remount bug, chart init, TMS flip, tile URLs, css override) |
| 2026-12-11 | exports | plan.geojson / bom.csv / summary.md | 200; real counts; honest limitations section; PYG conversion ₲4,789,092 @ 7300 | attachment headers |

| 2026-12-11 | regional validation | `uv run python -m asuncion_mesh.ingest.validate --region` | **17/17 checks ok** | ine_boundaries 572 lines, places_region 72,030 rows, tech_ecosystem 72,030 lines, commercial_anchors 1,166, economic_clusters 12 features, priority_zones valid FC, building_density 2,464 rows, terrain_region 19.0–359.2 m 0% nodata, coverage report present |
| 2026-12-11 | regional geo tests | `uv run pytest tests/geo -q` | 21 passed | synthetic fixtures only: name matcher (accents, containment direction, district trap), cluster union construction, 250 m density-grid math, coverage-share fractions, router fail-soft 404s + tiers/eco/export |
| 2026-12-11 | regional API endpoints | TestClient: /api/geo/{tiers,neighborhoods,anchors,clusters,priority-zones,eco?eco_class=coworking,completeness,export/metropolitan_extent,export/priority_zones} | all 200; /geo/export/nonexistent → 404 with valid-name list | fail-soft 404 verified for every not-yet-generated artifact |
| 2026-12-11 | city terrain integrity | manifest sha256 terrain_city vs terrain.tif on disk | sha_ok (b28e4d61…) | region run wrote *_region.tif variants only; city terrain/hillshade/slope untouched |
| 2026-12-11 | full backend | `uv run python -m pytest tests` (must be `python -m`, see STATE note) | **208 passed, 0 failed** (~26 s) | includes the 21 new geo tests |

Known-skipped: frontend unit tests (vitest) not installed — verification is typecheck + production build + scripted browser E2E flows (documented scope decision under token budget).

Defects found by verification and fixed during the session: see git log (TMS y-flip, MapLibre absolute URLs, glyphs:undefined style rejection, maplibre css position override, EndpointSlot remount, useEChart conditional init, RSSI field fallback, NodeType kebab alias + recursion guard, coverage O(n²)→O(n log n) scoring).

| 2026-12-11 | presets/demand/fairness unit | `uv run pytest tests/presets -q` | 37 passed | 8 presets exist with pairwise-distinct weights; constraint overrides mechanical (resilience redundancy=2 + gateway 3, corporate 12 dB, regional 8000 m + sub-10 dB floor + bigger-dish note, backbone budget floor); documented-assumption demand math (0.5 Mbps/POI, 0.15 Mbps/pop cell); time-curve shapes (business midday ≫ night trough, evening peak late); tourism 1.5× on tourism-class POIs; basis fallback chain honest (tech_ecosystem → population → uniform, synthetic fixtures); Gini hand-check ([1,0]→0.5, [0.25,0.75]→0.25, equal→0) |
| 2026-12-11 | presets router (synthetic graph) | `uv run pytest tests/presets -q` (incl. test_router.py) | passed | compare returns 8 rows with all 8 metric keys, coverage/fairness/resilience in [0,1]; optimize preset_applied echoes redundancy 2 + gateway 3; bbox area_filter echo + every selected node inside bbox; bom_summary lines + USD/PYG; install_sites vs demand_sites separation; aviation math (1 km → zone, 10 km → no, exact radius scaling); sweep validates budgets/preset (404/422); feasibility nulls honest (no cached landuse → null, not cleared) |
| 2026-12-11 | full backend | `uv run pytest tests/presets tests/api` | **60 passed, 0 failed** (~1 s) | 37 new + 23 existing api tests |
| 2026-12-11 | live API /api/presets | curl :8000 | 200 | 8 preset ids + 4 time profiles |
| 2026-12-11 | live API demand curve | curl `/api/presets/tech_ecosystem_connectivity/demand?curve=business_hours` | 200 | basis=tech_ecosystem (real 72,030-POI file), 14 named clusters, Herrera 376 POIs peak 564.0 Mbps @12h vs 84.6 @2h, documented-assumption strings present |
| 2026-12-11 | live API compare | curl POST /api/optimize/compare {budget_usd:8000} | 200; **cold 43.6 s (first graph + demand-site build), warm 10.1 s for all 8 presets** | per-preset solve ≤0.4 s (resilience 12.5 s: redundancy-2 MST edge scan); fast path = ONE shared default graph (2500 m/10 dB), preset margins ≥10 dB post-hoc, extended spans not expanded (documented in response assumptions); full fidelity via per-preset /optimize |
| 2026-12-11 | live API sweep | curl POST /api/optimize/sweep {budgets:[2000,5000,8000,12000,20000]} | 200 in 3.2 s | method=greedy_heuristic; coverage 0.081→0.200 monotone, cost plateau $11,584 ≥$20k budget; regional+bbox variant: area_filter candidates 197 echo |
| 2026-12-11 | live API optimize preset+bbox | curl POST /api/optimize {preset:community_disaster_resilience, bbox, aviation_radius_m:6000} | 200 | preset_applied.applied = redundancy 1→2, gateway 2→3; area_filter 273/354 candidates; install_sites 23 vs demand_sites 72,030 (separation); bom_summary $6,891.72 / ₲50,309,556, 7 lines |
| 2026-12-11 | live API hardware import | curl POST /api/hardware/import (UI contract rows) | 201 | flat power_watts/gain/beamwidth mapped into specs, top-level verified=true persisted (HardwareProfileCreate.verified + store passthrough) |
