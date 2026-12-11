# ROADMAP.md — Milestones & Dependencies

Dependency-ordered. Each milestone ends with tests executed + real app verified + STATE.md updated + git commit.

| # | Milestone | Depends on | Key outputs |
|---|---|---|---|
| M0 | Foundation | — | Repo, uv/bun env, memory files, pytest+vitest, FastAPI & Next skeletons |
| M1 | Data pipeline | M0 | Resumable ingest: buildings (Overture), GLO-30 terrain, admin/roads/water; neighborhood validation then full city; manifest + validation report |
| TILES | Tile generation | M1 | buildings/context MBTiles (tippecanoe z10-15), terrarium PNG terrain z10-15 |
| M2 | Digital twin | TILES | 3D terrain + extruded buildings, inspector, LOD, layers, offline rendering |
| M3 | Infra editor | M2 | Node placement/editing, hardware profiles, SQLite persistence (projects/nodes/scenarios) |
| M4 | RF engineering | M0 (library), M2 (UI) | rf_engine lib + tests (L1/L2/L3), /api/rf endpoints, link analysis UI with cross-section + Fresnel + budget |
| M5 | Candidate graph | M4 | Pruned+cached candidates, viable edges, UI surfacing |
| M6 | Optimizer | M5 | Greedy/MST/set-cover/MIP, objectives+constraints, baseline comparison, UI |
| M7 | Network simulation | M5/M6 | Routing, congestion, failure scenarios, Monte Carlo, playback timeline UI |
| M8 | Energy & economics | M7 | Battery/solar time-stepped blackout sim, BOM costs USD/PYG, budget-constrained opt |
| M9 | Visualization polish | M3-M8 | Visual command center completion, animations, scenario compare, export workflows |
| M10 | Validation & release | all | Full acceptance suite, benchmarks, limitations documented, release-blocking defects resolved |

## Current position
See STATE.md (authoritative).
