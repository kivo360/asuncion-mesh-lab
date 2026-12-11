# TEST_REPORT.md — Executed tests and results

Format: date | suite | command | result | notes. Only executed runs are recorded.

| Date | Suite | Command | Result | Notes |
|---|---|---|---|---|
| 2026-12-11 | tiles unit | `uv run pytest tests/tiles` | 15 passed | png round-trip incl. odd widths + terrarium values (max representable ≈32767.996 m); tile math, bilinear gradient ±3 m at tile center; tippecanoe buildings/merge/context-wiring (merge test asserts both layer bodies in raw blob concat + `typeof(tile_data)='blob'`) |
| 2026-12-11 | tiles in full suite | `uv run pytest tests` | 0 tiles failures | remaining 13 failures are analytics/rf/api files under concurrent wave-1 work by other agents — not tiles scope |
| 2026-12-11 | ruff | `uv run ruff check src/asuncion_mesh/tiles tests/tiles` | clean | |
| 2026-12-11 | real CLI: terrain | `python -m asuncion_mesh.tiles.terrain_tiles` (terrain.tif, zooms 10-15, city AOI) | 111 tiles / 7,647,801 B | z10:2 z11:4 z12:4 z13:9 z14:20 z15:72; pixel-center sampling + nodata masking applied before generation |
| 2026-12-11 | real CLI: buildings | `python -m asuncion_mesh.tiles.vector_tiles --which buildings` | 882 tiles / 77,529,088 B | minzoom 10, maxzoom 16 (extend-zooms-if-still-dropping); name=buildings_city (no local path leak) |
| 2026-12-11 | real CLI: context | `python -m asuncion_mesh.tiles.vector_tiles --which context` | 2,484 tiles / 12,046,336 B | layers roads+water+boundaries, zooms 10-15; verified all tile_data stored as BLOB |
