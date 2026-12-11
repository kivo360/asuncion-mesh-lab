# DECISIONS.md — Architectural decisions

## ADR-001 — Monorepo, Python 3.12 via uv, Next.js via bun
uv-only per house rules; bun for fast JS installs. Rationale: reproducible, fast, local-first.

## ADR-002 — MBTiles vector tiles + static terrarium PNGs instead of PMTiles
Spec allows "PMTiles or another efficient tile format". PMTiles needs range-request serving; MBTiles is SQLite and trivially served by FastAPI endpoints (`/tiles/vector/{set}/{z}/{x}/{y}.pbf`) with guaranteed correctness offline; terrain PNGs are plain static files. Deviation documented; PMTiles remains a future swap (same tippecanoe front-end).

## ADR-003 — rf_engine is pure math, IO-free
DEM/footprint access is injected via reader callables from app code. Keeps the scientific core independently testable with synthetic fixtures and reusable for other cities.

## ADR-004 — Heights provenance model
`height_method ∈ {measured, floors_estimate, class_default, area_imputed}` with `height_confidence ∈ {high, medium, low}`. Overture `height` treated as measured (with source attribution); floors×3.0 m as estimate; class defaults + same-class area-height regression as imputed. Uncertainty: ±1 floor (±3 m) for estimates, class percentile spread for imputed. UI color-codes confidence; inspector shows method.

## ADR-005 — GLO-30 treated as ground reference
GLO-30 is a DSM; in dense urban areas canopy/structures may inflate ground values near tall buildings. Mitigation: terrain used for profiles is DEM + building heights only within footprints (no double count elsewhere); limitation documented in RESEARCH.md and UI tooltips.

## ADR-006 — Spatial math CRS
EPSG:32721 (UTM 21S) for profile/coverage grids and distances <100 km (sub-meter accuracy at city scale); geodesic haversine for inter-node distances; WGS84 for interchange.

## ADR-007 — Geopandas skipped initially
Shapely + rasterio + DuckDB/spatial cover geometry ops with fewer deps; GeoPandas added later only if pandas-level ops demanded.

## ADR-008 — OR-Tools MIP for facility location, NetworkX for topology
Greedy/MST/set-cover via NetworkX + custom scoring; facility location MIP via OR-Tools CP-SAT on pruned graphs (candidate count kept ≤ ~1k active per solve); heuristics for larger.

## ADR-009 — Simulation model tier
Graph-based routing + capacity sharing for traffic; hourly time-stepped for energy. Discrete-event packet sim deferred (documented scope decision) — spec allows "discrete-event OR graph-based".

## ADR-010 — Population coverage proxy
If WorldPop constrained 100m downloads cleanly, use it; else proxy = residential building count/area per cell, clearly labeled as proxy in optimizer outputs.
