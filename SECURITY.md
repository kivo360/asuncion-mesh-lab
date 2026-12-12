# Security Policy

## Scope

Asunción Mesh Lab is a **local, single-user planning tool**. It runs on your machine (FastAPI on `127.0.0.1:8000`, Next on `localhost:3000`), stores data in `data/` and a local SQLite file, and performs no authentication by design — it is not a multi-tenant service.

## Reporting

Email **security@autoworkz.org** or open a GitHub Security Advisory (do **not** open a public issue for exploitable bugs). You'll get a response within 7 days.

## What matters here

- **Supply chain**: dependencies come from PyPI/npm pinned in `uv.lock` / `bun.lock`. Dependency updates are welcome; justify them in the PR.
- **Data integrity**: datasets are checksummed in `data/processed/manifest.json`. If you find a path where fabricated or unlicensed data can enter the pipeline silently, that's a real bug — report it.
- **Local exposure**: the API binds loopback. If you deploy it on a LAN/server, you're adding auth yourself (out of scope upstream). Don't expose :8000 publicly.
- **No radio**: the tool plans hypothetical networks; it never transmits. Changes that add hardware control are out of scope for this repo.

## Known non-issues

- No HTTPS/auth on localhost endpoints (by design, loopback only).
- Tile/geo endpoints serve static files from `data/` — they reveal only what you downloaded onto your own machine.
