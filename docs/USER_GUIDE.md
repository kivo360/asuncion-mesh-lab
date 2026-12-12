# Asunción Mesh Lab — User Guide

22 scenarios. Every scenario: **Goal → Steps → What you get**, with screenshots at each step. Keyboard shortcuts: `E` explore, `B` build, `L` link, `O` optimize, `T` traffic, `K` blackout, `C` compare, `X` export, `N` economy & hardware, `?` this guide, `Esc` deselect.

The map is the center of everything. Left rail = modes. Left panel = layers/region. Right panel = inspector (what you clicked). Bottom = simulation timeline. Right dock (in analysis modes) = the tool for that mode.

![In-app guide drawer — press ? anytime](images/guide-drawer.jpg)

---

## A. Explore the city

### 1. Fly around the 3D city
Goal: see Asunción in 3D.
Steps: You start in Explore (`E`). Drag = pan. Right-drag or Ctrl-drag = rotate. Scroll = zoom. Right panel → CAMERA → CENTRO / PUERTO / FLY HERE for cinematic flights. Layer panel → EXAGGERATION slider exaggerates terrain.
You get: the real city — buildings colored by height-data confidence (teal = measured, green = estimated floors, slate = default estimate).

![The 3D city: terrain, extruded buildings, context layers](images/ug-01-explore-city.jpg)

### 2. Know what a building is
Goal: inspect any building's real data.
Steps: `E`, click any building. The right panel opens the inspector.
You get: name/class, height + confidence badge, floors, area, data source + date, ground elevation, relay-suitability score.

![Building inspector with height provenance and relay suitability](images/ug-02-building-inspector.jpg)

You always know if a height is measured or estimated, and by how much it could be off.

### 3. Search a place
Goal: find a barrio or landmark.
Steps: top bar search box → type "Villa Morra" → Enter/click a result.
You get: the map flies there.

![Search with live results dropdown](images/ug-03-search.jpg)

### 4. Measure anything
Goal: distance or area.
Steps: layer panel → MEASURE → DISTANCE (click points, read the live total; Esc cancels) or AREA (click a ring, read m²/ha).
You get: geodesic distance/area readouts.

![Measure mode with live distance readout](images/ug-04-measure.jpg)

### 5. Switch region detail (tiers)
Goal: work on the metro region vs priority core.
Steps: layer panel → REGION TIER → Tier 1 Priority / Tier 2 Asunción / Tier 3 Region.
You get: the map flies to that extent; heavier data stays lazy — Tier 3 shows regional context (terrain, boundaries) without bulk building downloads.

---

## B. Design a network

### 6. Put a relay on a roof
Goal: add a hypothetical rooftop node.
Steps: `B` → pick "Rooftop relay" in the node palette (bottom-left card) → click a rooftop on the map.

![Build mode: ten-type node palette with defaults](images/ug-05-build-palette.jpg)

The node appears (emerald dot). Click the node → right panel → tune mast height, TX power, antenna gain, frequency, battery, solar, cost.

![A rooftop relay placed on the map](images/ug-06-node-placed.jpg)

You get: a node with full RF + power parameters, saved into the active project (autosaves to the backend).

### 7. Place other hardware
Goal: towers, LoRa gateways, internet gateways, solar repeaters.
Steps: `B` → palette has 10 types (tower, directional, omni, sector, Wi-Fi AP, LoRa gateway, internet gateway, solar repeater, battery router). Each has sensible defaults shown in the palette.
You get: mixed infrastructure; gateways matter for traffic sims.

### 8. Check a radio link between two roofs
Goal: will point A reach point B?
Steps: `L` → the LINK ANALYSIS panel opens with slots and RF parameters.

![Link analysis panel: slots and RF parameters](images/ug-07-link-panel.jpg)

Set Slot A and Slot B ("USE NODE" picks a placed node; "USE COORDS" accepts lat/lon/antenna height) → the distance computes as you type.

![Slots filled with coordinates and computed distance](images/ug-08-link-slots-filled.jpg)

Click **ANALYZE**.
You get: terrain cross-section (buildings drawn as amber blocks), Fresnel zone around the ray, and a verdict banner: "LINK VIABLE — margin +39.5 dB" or "LINK FAILS" with the reasons.

![Cross-section, verdict and budget after analysis](images/ug-09-link-cross-section.jpg)

Below: the full budget (EIRP, FSPL, RX level, SNR, margin, MCS, throughput) and suggested mast-height raises if the link fails.

![Full budget grid with verdict banner](images/ug-10-link-budget-verdict.jpg)

### 9. Coverage of one node
Goal: see how far a node reaches.
Steps: click a node → inspector → "Simulate coverage" (Coverage layer toggle on in the layer panel first).
You get: a heatmap disc — emerald strong, cyan ok, amber weak, red marginal — computed on real terrain with obstructions.

### 10. Auto-find relay candidates
Goal: let the tool propose good rooftops.
Steps: layer panel → CANDIDATE RELAYS → FETCH CANDIDATES (once; then it's cached). Toggle it on.
You get: amber rings = candidate rooftops scored by height/data confidence, emerald lines = viable links ("354 candidates · 8450 links · 8450 viable"). These are **hypothetical** until surveyed — the UI says so, everywhere.

![Candidate overlay: 354 rooftops, 8450 viable links](images/ug-11-candidates.jpg)

### 11. Optimize a deployment under a budget
Goal: best network for my money.
Steps: `O` → set BUDGET (slider), strategy (Greedy is fast; MIP exact on small graphs), gateways count, min margin → RUN OPTIMIZATION.

![Optimizer configuration: budget, strategy, constraints](images/ug-12-optimize-config.jpg)

You get: selected nodes + backbone edges drawn on the map, objective values, baselines (tallest-N, random-N) for comparison, and an honest method note ("heuristic — not proven optimal" unless MIP proved it).

![Optimizer result: selected nodes and backbone edges](images/ug-13-optimize-result.jpg)

### 12. Coverage vs money (the headline graph)
Goal: how much coverage do I get per dollar?
Steps: in `O` (or the Economy mode) find "Coverage vs investment" → RUN SWEEP (default budgets 2k/5k/8k/12k/20k).
You get: the curve — coverage % vs budget — plus the knee. This is the "what does my money buy" answer.

![Coverage vs investment sweep with knee chip](images/ug-14-coverage-vs-budget.jpg)

### 13. Plan ONE neighborhood/area
Goal: network plan for a specific area.
Steps: `O` or `N` → "Plan this area": pick a neighborhood from the list (or type a bbox) + budget → RUN.

You get: coverage %, nodes/edges for that area, cost, and **Parts needed** — the BOM table (radios, mounts, cables, solar, batteries, totals in USD + PYG).

![Villa Morra plan: 81.7% coverage, 10 nodes, parts list](images/ug-15-area-plan-parts.jpg)

### 14. Compare strategies (presets)
Goal: corporate vs residential vs resilience… which plan wins?
Steps: `N` (Economy & Hardware) → PRESET COMPARISON → budget → RUN COMPARE.
You get: 8 presets scored on coverage, throughput, resilience, deployment cost, and geographic fairness — table + radar chart. Presets: Corporate connectivity, Remote-worker, Tech ecosystem, Residential coverage, Community disaster resilience, Metropolitan backbone, Regional long-distance, Balanced universal.

![Preset comparison radar and cost bars](images/ug-17-preset-compare.jpg)

### 15. Demand over a day
Goal: when is the network busy?
Steps: `N` → DEMAND BY HOUR → pick a preset + curve (business hours / evening / weekend / tourism season).
You get: hourly demand curves per economic cluster (CBD peaks at noon; residential peaks in the evening; tourism zones swell in season). The "demand basis" chip tells you honestly whether this used tech-ecosystem POIs, population, or uniform.

![Hourly demand curves per cluster with basis chip](images/ug-16-demand-by-hour.jpg)

### 16. Break the network on purpose
Goal: what happens when a relay or gateway dies?
Steps: `T` → FAILURE KIND (single node / multi-node / random / gateway / geo-correlated = neighborhood outage / city power / weather) → RUN TRAFFIC SIM → press Play on the timeline.
You get: replay of routing over time — links colored by utilization (cyan), failed nodes red, partitions flagged; chips for routed/dropped Mbps and p50/p95 latency; event log.

![Traffic replay: slice stats and utilization-colored links](images/ug-18-traffic-replay.jpg)

### 17. Blackouts: batteries and solar
Goal: how long does the network survive without grid power?
Steps: `K` → outage duration (24–168 h), grid restore hour, cloud cover, per-node battery/solar (or AUTO defaults) → RUN BLACKOUT SIM.

![Blackout configuration: duration, restore hour, cloud, node power](images/ug-19-blackout-config.jpg)

Press Play on the timeline.
You get: nodes fading emerald→amber→red as batteries drain, gray when dead, recovering as solar/grid return; availability-over-time chart; **Recommendations** ("add 225 Wh usable battery for full autonomy") computed from the actual run.

![Blackout replay: nodes fading as batteries deplete](images/ug-20-blackout-replay.jpg)

### 18. Associate hardware to costs
Goal: what hardware, at what price, per node?
Steps: `N` → HARDWARE LIBRARY (filter by radio/antenna/solar/battery/mount…) — every entry shows cost, power draw, gain, and whether specs are verified or approximate. Click a placed node → inspector → HARDWARE BASIS shows its bill of materials. "Associate hardware" applies a catalog item to the node's params.
You get: the explicit hardware↔cost link, in USD and PYG.

![Hardware library: costs, power, gain, provenance badges](images/ug-21-hardware-library.jpg)

### 19. Import real costs
Goal: replace approximate prices with quotes.
Steps: `N` → HARDWARE LIBRARY → IMPORT COSTS → paste CSV lines (`name,category,cost_usd,power_watts,source_url`) → import.
You get: "imported N, rejected M with reasons" — rejected rows are shown honestly.

### 20. Economic heatmap + clusters
Goal: where is the economic/tech activity?
Steps: `N` → toggle Economic heatmap, Clusters, Anchors, Priority zones (also in layer panel).
You get: tech POIs as colored dots (software cyan, coworking violet, universities amber, malls pink), named cluster polygons (Aviadores del Chaco corporate, Centro Histórico, Lake Ypacaraí tourism…), mall anchors, and priority planning zones.

![Economic overlays: clusters, anchors, POI dots, priority zones](images/ug-23-economic-overlays.jpg)

### 21. Data completeness
Goal: how good is the data in each barrio?
Steps: layer panel (or econ dock) → CHECK COMPLETENESS.
You get: per-neighborhood buildings count, measured-height share, POI count, plus amber chips listing unresolved names — never hidden.

![Per-neighborhood data completeness](images/ug-22-completeness.jpg)

### 22. Save / export everything
Goal: take the plan out of the tool.
Steps: projects autosave; `X` (Export mode) or per-run download buttons → project JSON, plan GeoJSON, BOM CSV, engineering summary MD.
You get: files that trace inputs → parameters → seed → results.

---

## Reading the colors
Emerald = healthy/selected/coverage-strong. Cyan = traffic/ok coverage. Amber = degraded/estimate/weak. Red = failed/marginal. Gray = offline/dead.
