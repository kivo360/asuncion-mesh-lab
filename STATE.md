# STATE.md — Current implementation state

**Updated:** 2026-12-11 (session 1, start)

## Environment facts (verified)
- macOS arm64, 24 GB RAM, 8 cores, 44 GB free disk (limit ≥20 GB ok)
- node v22.23.0, bun 1.3.14, uv 0.13.7 (Python 3.12 via uv), Homebrew
- tippecanoe 2.79.0 installed via brew
- No GDAL CLI (rasterio wheels carry their own GDAL; fine)
- Network OK: Overture S3 (release `2026-11-18.0`), Copernicus GLO-30 S3, WorldPop constrained index reachable

## Asunción default AOI (city)
bbox: lon [-57.68, -57.54], lat [-25.36, -25.24]. Center ≈ (-57.635, -25.284). UTM zone 21S (EPSG:32721).
GLO-30 tiles needed: `S26_00_W058_00` (city); headroom: `S25_00_W058_00` (Greater Asunción south).

## Done
- M0-1 memory files; git init; scaffold; backend uv sync (py3.12, ortools wheel issue fixed by pinning); web bun install; commit 195f441f.
- Tile generators (CorrespondingDonkey, 2026-12-11): `asuncion_mesh/tiles/` — vector_tiles.py (tippecanoe CLI; file-path input because tippecanoe 2.79 rejects `-` stdin; context = per-layer temp mbtiles merged via sqlite ATTACH with blob-concat upsert for colliding (z,x,y) rows, `--no-tile-compression` so plain-MVT concat is valid, metadata merged explicitly, 0-tile guard), png_encoder.py (stdlib PNG writer), terrain_tiles.py (terrarium PNGs; inverse-affine bilinear with pixel-center sampling, nodata→NaN masking, 8 GB whole-read guard). Tests: `uv run pytest tests/tiles` → 15 passed; ruff clean.
- Real artifacts (data/tiles/): terrain 111 tiles / 7.6 MB (z10-15, AOI); buildings.mbtiles 882 tiles / 77.5 MB, name=buildings_city, **maxzoom 16** (extend-zooms-if-still-dropping — tile server must read maxzoom from metadata, not hardcode 10-15); context.mbtiles 2,484 tiles / 12 MB, layers roads+water+boundaries, zooms 10-15.
- rf_engine library (FoolishKingfisher, 2026-12-11): `backend/src/rf_engine/` — geometry (haversine R=6371008.8, k-factor horizons, bulge), profile (build_profile with explicit None-elevation handling, k-factor terrain + building LOS, suggest_mount_heights), fresnel (60% clearance rule report), link_budget (Friis FSPL, noise floor, frozen LinkBudgetParams/LinkResult with human-readable failure reasons, WIFI5_MCS + LORA_SF_TABLE approximations — labeled in docstrings, pick_mcs/pick_lora_sf), diffraction (ITU-R P.526 J(v) knife edge, Deygout dominant-edge recursion with documented overestimation, building-as-knife-edge), environment (P.838-3 Gaussian-sum rain coefficients — spot-verified vs official Table 5 to <1%; note kV>kH above ~12 GHz while γ_H>γ_V, documented; simplified gaseous fit 1–40 GHz with prominent deviation notice; Weissberger vegetation; approximate P.1411-style clutter offsets), coverage (numba njit(parallel=True) grid — tx-RELATIVE per-cell distance/azimuth/bulge, bilinear DEM sampling with NaN→sentinel, k-factor LOS, cosine sector pattern; 200×200 ≈1.5 s; -999 sentinel for blocked/no-data/out-of-range/beam-masked). Tests: tests/rf → **54 passed**; full suite 129 passed; ruff clean.
  - Env gotcha: the `pytest` CLI is wrapped by an output-intercepting shim that misreports "No tests collected". Bypass: run pytest in-process (`uv run python -c "import _pytest.config as c; cfg=c.get_config([]); cfg.parse(['tests/rf','-q']); cfg.hook.pytest_cmdline_main(config=cfg)"`) or with `--junitxml` and read the XML artifact; exit code in-process is trustworthy.

## In progress (wave-2 agents)
- ProgressivePossum: analytics API endpoints (rf profile/link/coverage, candidates, optimize, simulate/traffic, blackout, costs, export) over real data.
- BoredWildebeest: analysis UIs (link cross-section, coverage heatmap, optimizer panel, traffic/blackout playback, compare, exports, project autosave).

## Merged milestones (M0-M2 complete, verified by screenshot)
- M1 real data: 320,585 buildings (2.8% measured / 2.1% floors / 95.1% class-default, honestly labeled), terrain 53.5-197.4m, 30.7k roads, 3.3k water, 109 boundaries incl. barrios, WorldPop population (padded-bbox note).
- M2 twin verified live: terrain+extrusions+context+inspector (real attrs, ground elev 136.5m check), build mode (2 nodes, $960 chip), confidence-coded palette (measured=teal, estimate=green, default=slate), sky atmosphere. Terrain tiles spot-checked vs DEM <1m at 4 points.
- Tiles: see real artifacts above; buildings maxzoom 16 — vector source maxzoom set accordingly.
- Commits: 195f441f, df62a3de, 397fb25, 83c5938e, cd11ac8e/2a797050/0a7eba2e, 2b0c76e5.

## Next actions (exact)
1. Merge wave-2; restart uvicorn + web; verify each mode by screenshot (link cross-section, coverage, optimize, traffic playback, blackout, compare, exports).
2. M5/M6 real-data run: candidates over full AOI, budget-constrained optimize with baselines.
3. M9 polish: node-palette/layer-panel overlap, glyph server for labels (LI-001), terrain exaggeration demo, camera flyover.
4. M10: full pytest in-process (see pytest shim gotcha below), TEST_REPORT/PERFORMANCE/KNOWN_ISSUES, final screenshots, STATE handoff.

## Debugging notes (session lessons)
- Headless screenshots: judge COLOR via ffmpeg rawvideo pixel probes; webp preview brightens.
- MapLibre 5: needs absolute tile URLs; glyphs:undefined fails style validation; `sky` spec has no horizon-blend; maplibre-gl.css `.maplibregl-map{position:relative}` overrides Tailwind `.absolute` — size map container with h-full/w-full.
- MBTiles row y is TMS; vector router flips. Vector metadata maxzoom is authoritative.

## Handoff notes
- All agent-authored code must live in `backend/src/` + `web/src/`; no files in repo root except memory files listed in AGENTS.md.
- RF math lives ONLY in `rf_engine` (pure, IO-free); app code supplies DEM/building readers as callables.

## Wave: RF/planning API endpoints (2026-12-11, agent ProgressivePossum)
- Shipped: geo_readers.py (DemReader load-once bilinear sampler, BuildingIndex STRtree w/ prepared geoms, RfAdapter wiring rf_engine→RfHelpers, path-keyed reader cache); routers analytics.py (rf/profile, rf/link, rf/coverage, LRU-8, ±2° AOI 422 'outside data coverage') + planning.py (candidates w/ params+path-keyed graph cache, optimize greedy/mst/set_cover/mip with budget-fit MST + connector paths + densification, traffic w/ auto gateways/demands/epicenter, blackout w/ population-weighted availability, costs/summary, exports plan.geojson/bom.csv/summary.md).
- Justified bugfixes: candidates.py percentile scoring O(n²)→sort+searchsorted (city graph 68s→7s; id-recycling-safe cache); energy.py shutdown-hour only when battery>0 + guarded rec text.
- Honest-field decisions: candidate response keys mount_height_m (above-ground) + height_asl_m (antenna_h_m is an ASL total — Main's rename corrected to not double-count ground); optimize min_cost = deployed MST cost (evaluate_objectives charges all induced mesh links, not built ones); optimize notes list densification + population-weight provenance.
- Verified: full suite 150/150 green (tiles gzip test was pre-existing wave-1 breakage, fixed TEST-ONLY in tests/api/test_api.py: fixture inserted out-of-range y=6200; TMS-correct 2047/2048 now). Live :8000 curls on real data for all 11 endpoints; optimize budget sweep monotone 8/28/41 nodes ≤ budget; blackout availability 0→1 across restore; coverage live/in-process reconciled ~74 %.
- Integration marker registered in tests/api_analytics/conftest.py pytest_configure (pyproject untouched).
- Cold-call latency note: first /api/candidates call builds the city graph (~7 s, cached module-level thereafter).

## Wave: analysis UI (2026-12-11, agent BoredWildebeest)
- Shipped web analysis layer: typed fail-soft API client for full RF/sim/optimize/costs/export contract; zustand slices (linkNodes, coverage, candidateGraph, optimize result/selection, traffic+blackout playback, project meta + 3s debounced autosave POST /api/projects → per-node POST nodes with snake_case mapping); panels link (cross-section ECharts, budget grid, verdict, fresnel, suggestion chips), optimize (honest method badge, chosen-row highlight, HYPOTHETICAL chip; baseline overlay dropped — no baseline geometry from backend), traffic (failure kinds, geo epicenter map-pick, slice stats/events, utilization-colored deck links, failed-node accumulation across slices), blackout (SoC editor, availability/SOC charts, recommendations), compare (persisted last-8 runs, hydration-gated, JSON + project exports fail-soft), costs (BOM accordion, USD/PYG); timeline wired to store playback; candidate relays in layer panel (HYPOTHETICAL-labeled); coverage grid layer + inspector Simulate coverage button.
- Next: backend endpoints 404 → panels show honest offline states; verify by screenshot after merge; project autosave exercise against live store.
