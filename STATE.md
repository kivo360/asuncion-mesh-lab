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
- M0-1 memory files written; git init; dir skeleton.

## In progress
- M0-2 scaffold: backend pyproject, web app shell, .gitignore.

## Next actions (exact)
1. Write `backend/pyproject.toml` + `web` config files; `uv sync` + `bun install`.
2. Fan out wave-1 subagents: rf_engine lib+tests, ingest modules (+execute downloads), web map shell, API skeleton.
3. Tiles phase after ingest; then M2 verification via screenshots (agent-browser).
4. Update TASKS.json statuses after each milestone; TEST_REPORT.md after test runs.

## Handoff notes
- All agent-authored code must live in `backend/src/` + `web/src/`; no files in repo root except memory files listed in AGENTS.md.
- RF math lives ONLY in `rf_engine` (pure, IO-free); app code supplies DEM/building readers as callables.
