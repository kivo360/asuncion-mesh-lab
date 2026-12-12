# Architecture

How Asunción Mesh Lab is put together, and why. The binding decision log with rationale lives in [DECISIONS.md](../DECISIONS.md); this page is the map.

## Big picture

```
┌─────────────────────────────  web/ (Next 15, :3000)  ─────────────────────────────┐
│  MapLibre GL 5 (terrain-3D + vector tiles)  ·  deck.gl 9 (mesh/analytics layers)  │
│  zustand stores (ui / econ)  ·  ECharts  ·  Tailwind 4 tokens                     │
└───────────────▲─────────────────────────────────────────────────▲─────────────────┘
                │ /api/*  /tiles/* (dev proxy)                    │ MBTiles + PNG
┌───────────────┴─────────────────────────────────────────────────┴─────────────────┐
│                        backend/ (FastAPI, :8000, uv · py3.12)                      │
│  api/routers/  analytics  planning  presets  geo  tiles  projects  hardware       │
│  geo_readers (rasterio DEM + STRtree buildings)  ·  candidates  optimizer         │
│  netsim  energy  economics  demand  presets  fairness                             │
│  store (SQLite: projects/nodes/scenarios/hardware)                                │
├───────────────────────────────────────────────────────────────────────────────────┤
│  rf_engine  —  pure math, IO-free: geometry · profile · fresnel · link_budget     │
│                diffraction · environment (ITU-R P.526/P.838) · coverage (numba)   │
└───────────────▲──────────────────────────────────────▲────────────────────────────┘
                │ reader callables (injected)          │ 30 m posts
        data/processed/*.parquet, terrain.tif      data/raw/glo30/*.tif
```

## The core seam: `rf_engine` vs the app

All RF and geometry math lives in `rf_engine` — pure functions over numpy arrays, no file or network IO. Application code (`asuncion_mesh.geo_readers`) supplies the world: a DEM sampler (`(lat,lon) -> elev|None`) and a building index (STRtree over the city parquet) get *injected* as callables. This keeps the scientific core unit-testable with synthetic fixtures (a 64×64 gradient DEM can prove the whole coverage pipeline) and portable to any city.

Analytics (`candidates`, `optimizer`, `netsim`, `energy`) consume RF through the same injected-callable seam (`RfHelpers` adapter) — they never import `rf_engine` directly, so they test against stubs and swap real physics in production.

## Data flow

1. **Ingest** (`asuncion_mesh.ingest.*`): Overture (DuckDB + httpfs, bbox predicate pushdown — no bulk downloads), Copernicus GLO-30 (resumable), INE 2022 census geography (per-department archives), WorldPop, Overpass fallback. Every artifact lands in `data/processed/` with a `manifest.json` entry (sha256, counts, license, date) and a row in the validation report.
2. **Tiles**: tippecanoe → MBTiles (buildings z10-16, context z10-15); terrarium PNGs z10-15 generated from the merged DEM (pure numpy + a 40-line stdlib PNG writer — no GDAL CLI needed).
3. **Serving**: FastAPI mounts terrain PNGs statically and serves vector tiles from MBTiles with the TMS→XYZ y-flip applied per request.
4. **Analysis**: candidates are pruned (cKDTree radius query + grid binning + min-spacing), profiles run through the reader seam, edges cached by parameter tuple. Optimizers (greedy/MST/set-cover/CP-SAT MIP) consume that graph; sims and the energy model consume the same structures.
5. **UI**: one map component; modes are panels over it. All numbers displayed trace to an API response; nothing is computed client-side except display formatting.

## Honesty as architecture

Provenance isn't metadata — it shapes rendering and outputs. Building heights carry `height_method` + confidence; the extrusion palette colors by it; exports include the shares. Model outputs are labeled modeled in API notes, chart chips ("demand basis: tech_ecosystem"), and the engineering summary. See [KNOWN_ISSUES.md](../KNOWN_ISSUES.md) for the standing limitations (LI-001…).

## Extension points

- **New city**: re-run the ingest pipeline with a different bbox — the AOI is configuration (`config.py`), tiles regenerate, nothing else changes.
- **New RF model**: add to `rf_engine` with tests; expose through the `RfHelpers` adapter; surface in the link panel.
- **New objective/preset**: `presets.py` profiles are dataclasses — add one, it appears in `GET /api/presets` and the compare sweep automatically.
- **PMTiles swap**: the tile front-end is format-agnostic; replace the MBTiles router with static `.pmtiles` + range support when the project outgrows it.
