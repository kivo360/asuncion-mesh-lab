# STATE.md — Current implementation state

**Updated:** 2026-12-11, end of build session 1. **Status: M0-M10 complete, release-ready on main.**

## What exists (all verified by execution)
- **Data (real, licensed, manifested)**: 320,585 Overture buildings (height provenance: 2.8% measured / 2.1% floors / 95.1% class-default — honestly labeled everywhere), Copernicus GLO-30 terrain (53.5–197.4 m, 0% nodata), 30,718 road segments, 3,261 water features, 109 admin boundaries incl. barrios, WorldPop population (845k padded-bbox). `data/` = 441 MB, manifest.json + validation_report.md + checksums.
- **Tiles**: buildings.mbtiles (882 tiles, 77.5 MB, z10-16), context.mbtiles (2,484 tiles, 12 MB), 269 terrarium terrain PNGs (26.8 MB, verified ≤0.8 m vs DEM). Served: `/tiles/vector/{set}/{z}/{x}/{y}.pbf` (TMS-flipped) + `/tiles/terrain/{z}/{x}/{y}.png`.
- **Backend** (FastAPI, :8000): 150 tests green. rf_engine (pure math, 54 tests), candidates/optimizer/netsim/energy/economics (37 tests), full analytics API (profile/link/coverage/candidates/optimize/traffic/blackout/costs/exports), SQLite projects/nodes/scenarios/hardware store, hardware catalog with sourced approximations.
- **Frontend** (Next 15, :3000): 8-mode command center, dark ops theme (IBM Plex Sans + JetBrains Mono). Verified end-to-end by screenshot: 3D twin (terrain+extrusions+context+inspector), build mode with node placement + cost chips, link analysis (cross-section + Fresnel + budget + suggestions, VIABLE +39.5 dB over real Centro path), candidates overlay (354/8450), optimizer (budget-monotone runs, baselines, honest method labels), traffic playback (routed/dropped/p50 chips, slice replay), blackout (SOC colors, recommendations, H+ replay), compare, exports.
- **Exports**: project JSON/GeoJSON plan/BOM CSV/engineering summary MD — all real numbers + limitations section.

## How to run
See README.md (root). TL;DR: `cd backend && uv sync && uv run uvicorn asuncion_mesh.main:app --port 8000`; `cd web && bun install && bun run dev`. Data pipeline commands in README.

## Verification ledger
TEST_REPORT.md (all rows executed), PERFORMANCE.md (measured only), KNOWN_ISSUES.md (LI-001…LI-008, no open defects).

## Debugging notes (hard-won, keep)
- **pytest invocation**: run `uv run python -m pytest tests -q` from backend/ — `python -m` puts backend/ on sys.path so `tests.*` namespace imports (api_analytics conftest fixtures) resolve; the bare `pytest` binary misses cwd and fails collection with `No module named 'tests'`. The old in-process `_pytest.config` hack AttributeError'd (no `_rootpath`) on current pytest — don't use it.
- **Next dev + `next build` don't mix**: building while dev runs corrupts `.next` → hydration dies silently (zero console errors, zero tile requests, canvas 1280x300). Fix: kill :3000, `rm -rf web/.next`, restart dev.
- **Headless screenshots**: judge colors via ffmpeg rawvideo pixel probes; the webp preview brightens dark palettes.
- **MapLibre 5 gotchas**: absolute tile URLs required; `glyphs: undefined` fails style validation; sky spec has no `horizon-blend`; `maplibregl-map{position:relative}` overrides Tailwind `.absolute` — size map containers with h-full/w-full; preserveDrawingBuffer for captures.
- **MBTiles**: rows are TMS; the router flips y. Metadata maxzoom is authoritative (buildings=16).
- **Supervised services**: agents' backgrounded uvicorn processes die with their session — run long-lived servers via named services (mesh-api) or the orchestrator's session.

## Greater Asunción regional expansion (session 2, 2026-12-11, executed)
- **INE 2022 cartography**: 572 features (20 districts, 552 barrios/localidades) from official GeoJSON RARs (Asunción+Central). San Bernardino district absent from INE source (recorded). Priority neighborhoods: 13/15 resolved; 'Fernando de la Mora Norte' and 'Luque CIT' unresolved (no such INE barrio — honest gap).
- **Overture places (region bbox)**: 72,030 places → tech_ecosystem.geojsonl (10 eco classes; commercial 60,978, office 4,437, mall 926, software 923, university 510, hotel 485, research 204, other 3,560, coworking 4, event venue 3). Commercial anchors: 8/8 named matched (5 Overture, 3 OSM Overpass fallback) + 1,158 auto-discovered mall places.
- **Regional terrain**: 4 GLO-30 tiles merged → terrain_region.tif (19.0–359.2 m, 0% nodata, 2196×2123); city terrain.tif/hillshade.tif/slope.tif untouched (region writes *_region variants).
- **Constructed layers** (provenance='constructed'): 12 economic clusters (data/clusters.yaml; unresolved components recorded: WTC anchor, avenues Luque/Ñu Guazu, barrio Perseverancia), priority_zones.geojson (neighborhoods ∪ tier1 anchor buffers 1000 m ∪ avenue buffers 300 m ∪ top-15% density cells ∪ user zones), building_density.parquet (2,464 × 250 m cells), geographic_coverage_report.json (metrically honest: shares from real parquet height_method; all 13 neighborhoods in priority zone, terrain covered).
- **API**: /api/geo/{tiers,neighborhoods,anchors,clusters,priority-zones,eco,completeness,export/{name}} — all fail-soft 404, metropolitan_extent generated on the fly. Verified 200/404 via TestClient.
- **Tests**: tests/geo 21 synthetic tests green; full suite 211 passed (`uv run python -m pytest tests -q` — note: bare `pytest` binary misses cwd on sys.path for `tests.*` imports). Validation: 17/17 regional checks ok; manifest now 18 entries incl. ine_boundaries, neighborhoods, places_region, tech_ecosystem, commercial_anchors, economic_clusters, priority_zones, building_density, terrain_region.

## Presets / demand / feasibility / BOM session (2026-12-11, executed)
- **presets.py**: 8 documented profiles (corporate 12 dB, remote-worker evening, tech-ecosystem 3× tech POIs, residential population-weighted, community-disaster resilience redundancy=2 + gateway+1, metropolitan backbone budget floor $5k + min_cluster_pair_links, regional Tier-3 8000 m/6 dB + bigger-dish note, balanced neutral). `apply_preset` resolves mechanically, reports `_applied` per key, rejects unknown params/presets.
- **demand.py**: TimeProfiles (business/evening/weekend/tourism_season +1.5× tourism POIs Dec–Feb); DemandSite SEPARATE from install candidates; cluster assignment point-in-polygon (neighborhoods.geojsonl → uniform grid buckets); demand basis fallback chain tech_ecosystem → population.tif → uniform, reported verbatim (no fabricated POI counts); documented assumptions 0.5 Mbps/POI peak, 0.15 Mbps/pop cell (500 m grid).
- **fairness.py**: Gini over per-neighborhood coverage fractions, formula in docstring.
- **Routers**: presets router (GET /presets, GET /presets/{id}/demand?curve=, POST /optimize/compare, POST /optimize/sweep); planning /optimize + /candidates gain preset/bbox/aviation_radius_m, feasibility screen (permission always required; land_use_ok/power_available honest nulls; aviation zone vs Silvio Pettirossi configurable radius), area_filter echo + aggregated bom_summary (USD+PYG), install_sites vs demand_sites summaries (also in /simulate/traffic). hardware import endpoint for the UI row contract (flat specs fields + top-level verified on HardwareProfileCreate).
- **Fast path (documented in responses)**: compare/sweep evaluate all presets on ONE shared default candidate graph (2500 m/10 dB), margins ≥10 dB enforced post-hoc; extended spans (regional 8000 m) not expanded there — a single 8000 m graph rebuild alone exceeded 5 min. Full fidelity: POST /optimize with the preset.
- **Verification**: tests/presets 37 synthetic tests; combined presets+api 60 passed; live curls for presets/demand/compare (cold 43.6 s, warm 10.1 s)/sweep (<2 s per budget)/optimize preset+bbox (bom $6,891.72)/hardware import — details in TEST_REPORT.md.
- **Follow-up fix (same day)**: compare rows were identical because the loader missed `eco_class` (all sites defaulted "tech"). Greedy is now preset-demand-weighted, resilience_score = demand mass keeping gateway connectivity after one seeded failure, site→node index cached, redundancy-2 on final topology with budget reconciliation. Warm compare 14.7 s total, per-solve ≤2.4 s; 6/8 presets produce distinct rows; budget never exceeded (regression-tested). 63 passed.

- **Area-plan bbox fix (2026-12-11, commit 9f7f7b3c58 + follow-up)**: POST /api/optimize with bbox returned degenerate 1-node/0-edge plans. Fixed: demand sites scoped to bbox + ~500 m buffer; candidate population_weight/score = local demand mass (coverage + densification follow local demand); densify/connect pipeline runs for area plans even when one gateway 1-hop-covers the area; response gains result.coverage_pct (demand-weighted 0–100, MODELED, always present for area plans — 0.0 + note when no local demand data), result.cost_usd, top-level area_scoped. Verified live on Villa Morra bbox @ $5000: 9 nodes / 8 edges / coverage 75.81% / $2,422.81 deployed / BOM 7 lines ($2,696.76). 64 tests passed.

## Next actions if work resumes
1. LI-001 labels via deck.gl TextLayer (barrios + nodes).
2. LI-006 cross-section bottom-sheet dock.
3. vitest for store/measure (LI-008).
4. Greater Asunción expansion: widen AOI bbox, re-run ingest city mode + tiles (pipeline is parameterized).
5. MIP exact path exercised only on small graphs — larger-scale solver benchmarks if used in anger.

## Expansion session (2026-12-11, later) — DONE
- Regional scope: INE 2022 boundaries (572 features; 13/14 municipalities — San Bernardino absent from INE source), 13/15 priority barrios resolved (FdlaM Norte + Luque CIT unresolved, recorded honestly), 72,030 Overture places over REGION_BBOX, 8/8 named anchors + 1,158 auto-discovered malls, 12 constructed economic clusters, priority_zones + building_density (2,464 cells) + geographic_coverage_report.
- Tiered AOI: tier1 priority / tier2 city / tier3 region (lazy — regional terrain yes, bulk buildings no). Regional terrain_region.tif merged from 4 GLO-30 tiles.
- Presets (8) + demand curves (business/evening/weekend/tourism) + install-vs-demand + feasibility flags (aviation radius, permission always required) + compare endpoint (differentiated: 6/8 presets distinct after eco_class loader fix) + budget sweep endpoint.
- Economy & Hardware UI mode (N key): hardware library + CSV cost import, deployment costs USD/PYG, preset compare radar/bars, demand-by-hour chart (basis chip), completeness dashboard, geo overlays (eco POIs/clusters/anchors/priority zones), tier selector, GUIDE drawer (?), 22-scenario docs/USER_GUIDE.md.
- UI-shape fixes by orchestrator: parseCompare (nested metrics), parseSweep (rows + fraction scaling + knee), parsePresets (envelope), parseDemand (total_by_hour/demand_mbps_by_hour), presetDemand curve mapping, NodeType kebab alias + recursion guard.
- Verified live in browser: guide drawer, sweep curve, compare radar+bars differentiated, demand chart, hardware library, geo overlays, completeness. Commits: f910c0f, c318a90, 3568941, afc76b0, 686d0a9.
