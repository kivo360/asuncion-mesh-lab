# AGENTS.md — Asunción Mesh Lab

Governing instructions for any agent working in this repository. Read STATE.md first for current position.

## Mission
Urban digital twin + wireless network planning platform for Asunción, Paraguay. Full specification: SPECIFICATION.md. Milestones: ROADMAP.md. Backlog: TASKS.json.

## Operating rules
1. Work autonomously milestone-by-milestone; never stop at planning. Update STATE.md after each meaningful cycle.
2. Never fabricate geographic data, simulation results, benchmarks, or test outcomes. Estimated/inferred values must be labeled as such with method and confidence.
3. Every feature claim requires executed verification (test run, CLI run, screenshot). Record in TEST_REPORT.md.
4. Resource limits: ≤10 GB data storage, ≥20 GB free disk, ≤8 GB worker RAM, ≤4 heavy workers. Check `data/` size before large downloads.
5. Local-first and offline-capable after data download. No paid APIs. No unauthorized radio transmission — all RF work is simulation-only.
6. Respect data licenses (see DATA_SOURCES.md). Open-source friendly (BSD/MIT/Apache/OdBL-class data only).
7. Candidates and deployments are HYPOTHETICAL until surveyed and authorized — label them in UI and exports.
8. Approximate RF models must state operating conditions and limitations. Never present modeled values as measurements.
9. Tests: synthetic fixtures for math verification (known FSPL/Fresnel values), real Asunción data only for integration tests. Never mix the two.
10. Commit working milestones. Keep changes reviewable. After interruptions, write full handoff to STATE.md.

## Stack (see DECISIONS.md for rationale)
- Backend: Python 3.12 (uv only), FastAPI, Pydantic, NumPy, SciPy, Numba, Rasterio, Shapely, PyProj, DuckDB (+spatial), NetworkX, OR-Tools. Package: `rf_engine` (pure math, no IO) + `asuncion_mesh` (app).
- Frontend: Next.js 15, TypeScript, MapLibre GL JS 5, deck.gl 9, Tailwind CSS 4, Zustand, ECharts.
- Data: GeoParquet + GeoJSONL on disk, MBTiles vector tiles (served via FastAPI), terrarium PNG terrain tiles (static).
- Data dir `data/` is gitignored. Tile formats: MBTiles+static PNG chosen over PMTiles (DECISIONS-002).

## Layout
- `backend/src/rf_engine/` — independently testable RF/math library
- `backend/src/asuncion_mesh/` — API, ingest pipelines, tiles, candidates, optimizer, sim, energy, economics, store
- `backend/tests/` — pytest suite
- `web/` — Next.js command center
- `scripts/` — orchestration CLIs
- `data/` — gitignored datasets (raw/, processed/, tiles/)

## Commands
- Backend: `cd backend && uv sync && uv run pytest -q` ; API: `uv run uvicorn asuncion_mesh.main:app --port 8000`
- Ingest: `uv run python -m asuncion_mesh.ingest.<module> --help`
- Web: `cd web && bun install && bun run dev` (proxies /api and /tiles to :8000)
