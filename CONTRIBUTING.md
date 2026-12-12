# Contributing to Asunción Mesh Lab

Thanks for helping build an honest, local-first planning tool for Asunción. This guide covers the conventions that keep the project coherent.

## Ground rules

1. **Never fabricate data.** Every number the app shows must come from a downloaded dataset, a documented model, or a user. Estimated/inferred values carry provenance labels (`measured` / `floors_estimate` / `class_default`, confidence grades). If you add a model, state its operating conditions and limitations in the module docstring and in the UI where it surfaces.
2. **RF is modeled, never measured.** New propagation work must reference the standard it implements (ITU-R P.x, Weissberger, …) and include known-value tests (see `backend/tests/rf/` for the pattern: FSPL anchors, J(ν)=6.02/13.92 dB, …).
3. **Test before you claim.** A PR that says "works" includes the command output that proves it. Backend: `cd backend && uv run python -m pytest tests -q`. Web: `cd web && bun run typecheck && bun run build`.
4. **Local-first and license-clean.** No paid APIs, no proprietary data sources, nothing that requires a network connection after the initial data download. New datasets need a row in `DATA_SOURCES.md` (source URL, license, fetch date, checksum) before the code that reads them lands.

## Setup

See [README.md](README.md) — `uv sync` for the backend, `bun install` for the web app, tippecanoe via brew for tile generation.

## Layout

```
backend/
  src/rf_engine/        # pure RF/math library — IO-free, pytest-covered, reusable in other cities
  src/asuncion_mesh/    # application: api/, ingest/, tiles/, geo/, analytics modules
  tests/                # mirrors src/; synthetic fixtures by default, @pytest.mark.integration for real-data tests
web/
  src/components/       # mode panels + map; zustand stores in src/state/
  src/lib/              # typed API client, chart kit, geo layer builders
docs/                   # USER_GUIDE.md, ARCHITECTURE.md, API.md, images/
data/                   # gitignored — datasets, tiles, manifests
```

## Conventions

- **Python**: uv only (`uv add`, `uv run`); ruff clean (`line-length = 100`); type hints on public functions; dataclasses (frozen where sensible) for result objects.
- **TypeScript**: strict; small files; kebab-case filenames; zustand actions return new state (no mutation); all fetches fail-soft with honest UI states ("unavailable · retry"), never fake data.
- **Naming**: files kebab-case; names reveal intent (`candidate_discovery`, not `utils`). Banned: `utils`, `helpers`, `misc`, `manager` as names.
- **Commits**: imperative subject ≤72 chars, body explains *why*. One logical change per commit. The repo history is the review artifact.
- **Comments**: only for non-obvious *why* (a hidden constraint, a workaround). The code explains the what.

## Testing expectations

- New backend behavior → tests in the matching `tests/` folder. Pure math goes in `rf_engine` with known-value assertions. API work uses the tmp-path fixture pattern in `tests/api/conftest.py` (no real `data/` files, no network).
- Real-data integration tests are marked `@pytest.mark.integration` and must skip cleanly when `data/` artifacts are absent.
- UI changes: `typecheck` + `build` must pass, and behavior should be verifiable in the running app (screenshots welcome in the PR description).

## Documentation duties

- Changed architecture → `DECISIONS.md` gets a new ADR (context → decision → consequences).
- Changed endpoints → `docs/API.md`.
- New dataset → `DATA_SOURCES.md` row + `manifest.json` entry (the pipeline writes this — don't hand-edit).
- Found a limitation → `KNOWN_ISSUES.md` (LI-### entries, severity + workaround). Honest limitations are features; hidden ones are bugs.

## PR process

1. Fork/branch from `main`.
2. Keep changes reviewable (< ~400 lines of diff is a good target).
3. Run the gates (backend pytest, web typecheck + build).
4. Describe what you verified and how.

If your change touches height provenance, RF models, cost estimates, or anything shown to users as fact, call it out explicitly in the PR — those get a second look.
