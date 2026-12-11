# SPECIFICATION.md — Asunción Mesh Lab

Condensed binding product specification (full source directive preserved in git history; this file governs).

## 1. Product
A local-first urban digital twin and wireless network planning platform for Asunción, Paraguay. Users explore the city in 3D, design decentralized telecom infrastructure (community mesh), simulate RF propagation, auto-optimize antenna placement, estimate deployment cost (USD/PYG), and evaluate resilience under infrastructure/power failures.

## 2. Geographic scope
AOI system accepting bbox / polygon / admin boundary / custom selection. Default: Asunción capital district; extensible to Greater Asunción. WGS84 (EPSG:4326) for interchange; EPSG:32721 (UTM 21S) for engineering math. Start with one neighborhood for pipeline validation, then full city.

## 3. Data
- **Buildings**: Overture Maps `buildings` (release 2026-11-18.0 or later). Per building: stable id, footprint, ground elevation (from DEM), height, roof elevation, floors, class, source, source date, height-estimation method, confidence. Distinction between observed / estimated / inferred / missing is mandatory. Missing heights use documented estimation (floors→3.0 m per floor, class defaults, area-imputed from same-class distribution) with uncertainty bounds. Deduplicate overlapping geometries.
- **Terrain**: Copernicus GLO-30 (30 m, EPSG:4326 COG from AWS Open Data). Treated as ground reference (DSM caveats documented). Derived: hillshade, slope, contours, profiles, terrarium tiles.
- **Context**: Overture transportation segments (roads), water theme, admin divisions (city + barrios via OSM fallback). Optional if licensed-available: population (WorldPop constrained 100 m), land cover, flood susceptibility. Unavailable data is never represented as observed.
- Engineering: incremental downloads, checksums, manifests (DATA_SOURCES.md), spatial indexes, CRS transforms, dedup, geometry validation, LOD, cache + disk monitoring, resumability after interruption.

## 4. Digital twin (map = center)
MapLibre GL + deck.gl: smooth pan/zoom/rotate/pitch, 3D terrain (exaggeration control), building extrusion with real/estimated heights, LOD (zoom-appropriate tiles), hillshade + elevation coloring, terrain/building selection with full provenance inspector (source, confidence, relay suitability heuristics), geographic search, distance/area/elevation measure tools, layer visibility/opacity, saved cameras, flyovers, fullscreen, offline rendering. City-scale datasets must be tiled — never a single unbounded GeoJSON.

## 5. Infrastructure editor
Node types: rooftop relay, freestanding tower, directional/omni/sector antennas, Wi-Fi AP, LoRa gateway, internet gateway, solar repeater, battery router. Parameters per installation: location, mount height (ground/rooftop offset), antenna height, frequency, TX power, antenna gain, azimuth/elevation, beamwidth, RX sensitivity, channel bandwidth, equipment cost, power draw, battery capacity, solar capacity, hardware failure probability, install/maintenance cost. Hardware profiles from documented manufacturer specs; hypothetical profiles clearly labeled. Regulatory limits configurable and marked unverified.

## 6. RF engine (`rf_engine`, independently testable)
- L1 geometry: geodesic + 3D distance, terrain profiles (DEM sampling), LOS detection, building obstruction, earth curvature with configurable effective radius (default k=4/3).
- L2 links: Fresnel zone geometry + minimum clearance (0.6 rule), FSPL, antenna gains, EIRP, full link budget, noise floor (kTB+NF), SNR, fade margin, modulation/throughput table (802.11ac 5 GHz + LoRa profiles).
- L3 environment: knife-edge diffraction (ITU-R P.526), Deygout multi-edge, building penetration, vegetation, gaseous (P.676 simplified), rain (P.838-3), urban clutter, antenna patterns, co-channel interference. Each model states operating conditions and limits. Modeled ≠ measured — always labeled.
- Link UI: two-node inspection with terrain cross-section, building hits, ray path, Fresnel zone, obstructions, RSSI, margin, failure reasons, suggested mount-height adjustments. Coverage heatmaps + connectivity maps.

## 7. Candidate discovery
Pruned, cached candidate graph from real data: rooftop/terrain elevation, mount height, neighbor density, coverage estimate, LOS matrix, distribution, solar potential, confidence. NO all-pairs over every building: KD-tree (SciPy cKDTree) neighbor pruning, H3-style grid binning, max-distance filter, parallel profiles (Numba), cached visibility. Candidates labeled hypothetical/unverified in UI and exports.

## 8. Topology optimization
Weighted graph: nodes = potential/installed infra; edges = viable links (distance, RSSI, capacity, failure probability, latency, install cost, required antenna config). Baselines: greedy max-coverage, MST, min-cost connectivity, facility location, set cover, redundant paths. Advanced: MIP (OR-Tools), genetic/simulated-annealing where beneficial, multi-objective + Pareto. Objectives: min cost, max population/building coverage, max capacity, min SPOFs, max resilience, min energy. Constraints: budget, heights, relay count, power availability, min link margin, redundancy. Always compare vs simple baselines with objective values + compute cost. Heuristics never labeled as exact optima.

## 9. Network simulation
Graph-based + time-stepped: traffic routing, link utilization, congestion, bandwidth sharing, latency, gateway capacity, bottlenecks, rerouting, node/link failures, partitions, recovery. Scenarios: normal, single/multi relay failure, random failures (seeded), neighborhood/city power outage, gateway failure, emergency traffic surge, weather-degraded links, battery depletion. Geographically correlated failures. Reproducible seeds. Simulated ≠ measured.

## 10. Energy & blackout resilience
Per-node power model: consumption (idle/variable), battery capacity + usable DoD + charging efficiency + degradation, solar production (time of day, clearness/cloud assumptions, configurable irradiance), grid availability. Hourly-step sims over hours/days/weeks showing progressive depletion and recovery. Report: autonomy, remaining energy, time-to-shutdown, availability over time, coverage lost, recommended capacity additions.

## 11. Economics
BOM engine: radios, antennas, routers, mounts/towers, cabling, grounding, solar, batteries, enclosures, install labor, maintenance, internet service. USD + PYG with configurable rate. Equipment vs install vs OPEX separated. Interactive budget → re-optimization. Investment vs coverage/capacity/resilience relationships shown.

## 12. UI
Dark charcoal geospatial command center. Emerald healthy links, cyan traffic, amber degraded, red failed. Subtle topographic texture, restrained technical typography (IBM Plex Sans + JetBrains Mono), smooth motion, high information density without clutter. Fullscreen 3D map, layer panel, creation tools, context inspector, bottom simulation timeline + playback, network stats, charts, search, scenario comparison, hardware library, optimization panel, cost breakdown, project management. 8 modes: Explore City / Build Network / Analyze Radio Links / Optimize Deployment / Simulate Traffic / Simulate Blackouts / Compare Scenarios / Export Report. Screenshot-verified UI iteration.

## 13. Storage & export
Multiple projects, named scenarios, reproducible configs (inputs, params, versions, seeds), import/export (project JSON, GeoJSON, GeoPackage, CSV BOM, graph export, sim results, engineering summary MD).

## 14. Testing
Known-value FSPL/Fresnel tests, synthetic terrain/building fixtures, CRS tests, missing-data handling, graph connectivity/alt-routing/partition tests, battery math, small known-solution optimizations, seeded reproducibility, ingestion interruption recovery, project persistence, frontend interaction tests, runtime error checks. Synthetic ≠ real observations.

## 15. Definition of done (acceptance)
User can: install+start via documented commands; download/process real datasets; explore Asunción in 3D with terrain+buildings; inspect heights+uncertainty; place nodes; evaluate links with terrain/building data; inspect Fresnel+budgets; auto-generate candidates; optimize under budget; simulate failures+rerouting; simulate battery/solar; compare scenarios; save/reopen projects; export plans+BOM; run the test suite green. No critical defects, fabricated data, fake outputs, or undisclosed scientific limitations.
