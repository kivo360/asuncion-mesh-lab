# Asunción Mesh Lab

<div align="center">
  <img src="docs/images/readme-hero.svg" alt="Asunción Mesh Lab — urban digital twin and community wireless network planner" width="100%"/>
</div>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-10b981.svg"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-22d3ee.svg?logo=python&amp;logoColor=white">
  <img alt="Next 15" src="https://img.shields.io/badge/next-15-e6edf3.svg?logo=nextdotjs&amp;logoColor=black">
  <img alt="Tests" src="https://img.shields.io/badge/tests-208%20passing-10b981.svg">
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-f59e0b.svg"></a>
</p>

Urban digital twin and community wireless network planning platform for **Asunción, Paraguay** — local-first, open-data, offline-capable. Explore the city in 3D, design decentralized mesh infrastructure, simulate radio propagation with real terrain and building data, optimize antenna placement under budget, and stress-test resilience against power and hardware failures.

## See it in action

<div align="center">
  <img src="docs/media/demo-preview.gif" alt="26-second product tour: 3D city, link analysis with Fresnel zone, candidates, budget optimizer, coverage-vs-investment sweep, area plan with parts list, preset comparison, demand curves, failure replay, blackout autonomy" width="100%"/>
</div>

<p align="center"><em>17-second animated tour — <a href="docs/media/demo-tour.mp4">download the full 26&nbsp;second MP4</a> for the smooth version with narration pacing.</em></p>

Every panel above is one keyboard key away — see the [user guide](docs/USER_GUIDE.md) for 22 step-by-step scenarios with screenshots.

## Requirements

- macOS (Apple Silicon) or Linux, 8 GB+ RAM
- [uv](https://docs.astral.sh/uv/) (Python 3.12 managed automatically)
- [Bun](https://bun.sh) ≥ 1.2 (or Node ≥ 20 with npm/pnpm equivalents)
- [tippecanoe](https://github.com/felt/tippecanoe) — `brew install tippecanoe` (vector tile generation)
- ~500 MB disk for Asunción datasets (10 GB budget enforced by the pipeline)

## Install & run

```bash
# backend (Python 3.12, deps pinned in backend/pyproject.toml)
cd backend && uv sync

# frontend
cd web && bun install
```

```bash
# terminal 1 — API + tile server on :8000
cd backend && uv run uvicorn asuncion_mesh.main:app --port 8000

# terminal 2 — web on :3000 (proxies /api and /tiles to :8000)
cd web && bun run dev
```

Open **http://localhost:3000**.

## Data pipeline (run once, ~10 min)

All downloads are resumable and recorded with checksums in `data/processed/manifest.json`.

```bash
cd backend

# 1. Buildings (Overture Maps, CDLA-Permissive-2.0) — neighborhood first, then city
uv run python -m asuncion_mesh.ingest.buildings --mode neighborhood
uv run python -m asuncion_mesh.ingest.buildings --mode city

# 2. Terrain (Copernicus GLO-30, 30 m) + hillshade/slope derivatives
uv run python -m asuncion_mesh.ingest.terrain --mode city

# 3. Roads / water / boundaries (Overture + OSM Overpass, ODbL)
uv run python -m asuncion_mesh.ingest.context

# 4. Population (WorldPop constrained 100 m, CC-BY 4.0) — optional, used for coverage weighting
uv run python -m asuncion_mesh.ingest.worldpop --probe   # then --fetch

# 5. Validate everything (writes data/processed/validation_report.md)
uv run python -m asuncion_mesh.ingest.validate --city

# 6. Map tiles: vector (MBTiles via tippecanoe) + terrarium terrain PNGs
uv run python -m asuncion_mesh.tiles.vector_tiles --which buildings
uv run python -m asuncion_mesh.tiles.vector_tiles --which context
uv run python -m asuncion_mesh.tiles.terrain_tiles --zooms 10-15
```

## Tests

```bash
cd backend && uv run pytest -q        # unit + API (synthetic fixtures; integration tests skip if data absent)
cd web && bun run typecheck && bun run build
```

## Application modes

| Mode | What you can do |
|---|---|
| Explore | 3D city: terrain, building extrusions color-coded by height-data confidence, layers, measure tools, search |
| Build | Place rooftop relays / towers / gateways / solar+battery nodes with full RF + power parameters; costs (USD/PYG) |
| Link | Two-node link analysis: terrain cross-section, Fresnel zone, building obstructions, link budget, mount suggestions |
| Optimize | Candidate discovery + budget-constrained deployment (greedy / MST / set-cover / MIP) vs baselines |
| Traffic | Routing, congestion and failure scenarios (single/multi node, gateway, geographically correlated, weather) |
| Blackouts | Battery/solar time-stepped simulation: progressive depletion, solar recovery, autonomy recommendations |
| Compare | Scenario comparison + export |
| Export | Project JSON, GeoJSON plan, hardware BOM CSV, engineering summary MD |

## Scientific honesty

- RF values are **modeled** (Friis FSPL, ITU-R P.526 knife-edge, P.838-3 rain, documented clutter/vegetation fits) — never measurements. Models' operating conditions and limits are stated in `backend/src/rf_engine/` docstrings and RESEARCH.md.
- Building heights carry provenance (`measured` / `floors_estimate` / `class_default`) with confidence; the 3D view color-codes it. Asunción coverage: see `data/processed/validation_report.md`.
- All candidates and deployments are **hypothetical** until surveyed and authorized. No radio transmissions are performed by this software.
- Terrain is Copernicus GLO-30 treated as ground reference (DSM caveats in KNOWN_ISSUES.md).

## Project documentation

`AGENTS.md` (operating protocol) · `SPECIFICATION.md` · `ROADMAP.md` · `STATE.md` (current position) · `DECISIONS.md` · `RESEARCH.md` · `DATA_SOURCES.md` (licenses & provenance) · `TEST_REPORT.md` · `KNOWN_ISSUES.md` · `PERFORMANCE.md`

## License & data

Code: open-source friendly (choose BSD/MIT when publishing). Data: Overture CDLA-Permissive-2.0, Copernicus DEM, OSM ODbL, WorldPop CC-BY-4.0 — see DATA_SOURCES.md for exact sources, dates, and checksums.

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — 22 step-by-step scenarios with screenshots
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — system map, core seams, extension points
- [docs/API.md](docs/API.md) — every endpoint with shapes
- [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- Project memory: [DECISIONS.md](DECISIONS.md) · [RESEARCH.md](RESEARCH.md) · [DATA_SOURCES.md](DATA_SOURCES.md) · [TEST_REPORT.md](TEST_REPORT.md) · [KNOWN_ISSUES.md](KNOWN_ISSUES.md) · [PERFORMANCE.md](PERFORMANCE.md)

## Contributing

PRs welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). The one rule that outranks the rest: **never fabricate data**. Modeled values are labeled modeled, estimates carry uncertainty, and limitations are documented where users can see them.

## License

MIT for the code (see [LICENSE](LICENSE)). Datasets keep their own licenses (Overture CDLA-Permissive-2.0, Copernicus, OSM ODbL, WorldPop CC-BY-4.0) — attributed per dataset in [DATA_SOURCES.md](DATA_SOURCES.md).
