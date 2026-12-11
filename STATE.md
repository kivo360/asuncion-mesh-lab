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

## In progress (wave-1 subagents, parallel)
- ingest modules + REAL downloads neighborhood→city (EffectiveToucan)
- web command-center shell (MuteWalrus)
- FastAPI store/tiles/hardware/geo (CrookedOpossum)
- Analytics core DONE (RemoteWhitefish, 2026-12-11): `asuncion_mesh/{candidates,optimizer,netsim,energy,economics}.py` + `tests/analytics/` (37 passed). RF consumed ONLY via the injected `RfHelpers` adapter (no direct rf_engine imports) — app layer wires the adapter to rf_engine's real API at integration. Candidates labeled hypothetical; heuristics never labeled exact optimum (only CP-SAT OPTIMAL may be); all MC/optimization seeded.

## Next actions (exact)
1. Merge wave-1: run `cd backend && uv run pytest -q` + `cd web && bun run typecheck` at the join.
2. Execute real tile generation once ingest lands (tiles CLI ready from CorrespondingDonkey).
3. Boot uvicorn + next dev, screenshot UI via agent-browser, critique, fix.
4. Wave 2: RF API endpoints + link analysis UI, candidates, optimizer, sim, energy.

## Handoff notes
- All agent-authored code must live in `backend/src/` + `web/src/`; no files in repo root except memory files listed in AGENTS.md.
- RF math lives ONLY in `rf_engine` (pure, IO-free); app code supplies DEM/building readers as callables.
