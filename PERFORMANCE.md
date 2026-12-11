# PERFORMANCE.md — Measured resource consumption

All values measured on: macOS arm64, M-series 8 cores, 24 GB RAM, local NVMe. Nothing estimated.

| Date | Operation | Size | Duration | Notes |
|---|---|---|---|---|
| 2026-12-11 | Overture city buildings clip (DuckDB httpfs, bbox pushdown) | 320,585 rows | ~30 s | no bulk download; predicate pushdown |
| 2026-12-11 | Copernicus GLO-30 downloads | 2 tiles × 44.7 MB | seconds each | resumable downloader |
| 2026-12-11 | WorldPop PRY constrained fetch+clip | 8.1 MB | ~8 s | |
| 2026-12-11 | tippecanoe buildings z10-16 | 882 tiles / 77.5 MB | — | extend-zooms-if-still-dropping |
| 2026-12-11 | context merge (roads+water+boundaries) | 2,484 tiles / 12 MB | — | per-layer temp mbtiles + sqlite merge |
| 2026-12-11 | terrarium terrain tiles z10-15 | 269 tiles / 26.8 MB | 3.6 s | pure numpy + stdlib PNG writer |
| 2026-12-11 | candidate graph first compute | 262 cands / 4,221 edges (300 cap) | 15.3 s | KD-tree pruning, Numba-free path; cached after |
| 2026-12-11 | candidate graph full (cache warm) | 354 cands / 8,450 edges | <1 s served | module-level cache keyed by params |
| 2026-12-11 | greedy optimize | 354-node graph | 0.29-0.33 s | incl MST + set-cover + baselines |
| 2026-12-11 | traffic sim | 30 slices, 340 active nodes | ~2 s server (after graph warm) | seeded, deterministic |
| 2026-12-11 | blackout sim | 354 nodes × 48 h | ~2-5 s server | population-weighted coverage |
| 2026-12-11 | /api/rf/link full (profile+fresnel+suggestions) | 390 m path | 1.25 s | cold readers |
| 2026-12-11 | coverage grid (rf_engine numba) | 200×200 | ~1.5 s | njit(parallel=True), 8 cores |
| 2026-12-11 | data/ footprint | 441 MB total | — | budget 10 GB ✓; raw GLO-30 2×44.7 MB dominates |

Frontend: production build ~30.8 s; First Load JS ≈ 985 kB (deck.gl+echarts+maplibre — acceptable for a desktop ops console; no mobile target). Map interaction is local-tile-bound (no network).
