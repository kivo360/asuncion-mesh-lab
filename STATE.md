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
- **pytest CLI shim**: house pytest wrapper misreports "No tests collected". Run in-process: `uv run python -c "import _pytest.config as c; cfg=c.get_config([]); cfg.parse(['tests','-q']); cfg.hook.pytest_cmdline_main(config=cfg)"`.
- **Next dev + `next build` don't mix**: building while dev runs corrupts `.next` → hydration dies silently (zero console errors, zero tile requests, canvas 1280x300). Fix: kill :3000, `rm -rf web/.next`, restart dev.
- **Headless screenshots**: judge colors via ffmpeg rawvideo pixel probes; the webp preview brightens dark palettes.
- **MapLibre 5 gotchas**: absolute tile URLs required; `glyphs: undefined` fails style validation; sky spec has no `horizon-blend`; `maplibregl-map{position:relative}` overrides Tailwind `.absolute` — size map containers with h-full/w-full; preserveDrawingBuffer for captures.
- **MBTiles**: rows are TMS; the router flips y. Metadata maxzoom is authoritative (buildings=16).
- **Supervised services**: agents' backgrounded uvicorn processes die with their session — run long-lived servers via named services (mesh-api) or the orchestrator's session.

## Next actions if work resumes
1. LI-001 labels via deck.gl TextLayer (barrios + nodes).
2. LI-006 cross-section bottom-sheet dock.
3. vitest for store/measure (LI-008).
4. Greater Asunción expansion: widen AOI bbox, re-run ingest city mode + tiles (pipeline is parameterized).
5. MIP exact path exercised only on small graphs — larger-scale solver benchmarks if used in anger.
