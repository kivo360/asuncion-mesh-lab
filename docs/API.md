# API Reference

Base: `http://127.0.0.1:8000`. All bodies JSON unless noted. Failures return `{detail: "…"}` with 404/422. Interactive docs at `/docs` (Swagger) and `/redoc`.

## Health & metadata

| Method | Path | Notes |
|---|---|---|
| GET | `/api/health` | status, version, data-root presence, project/node counts |
| GET | `/api/aoi` | default bbox, center, boundary FeatureCollection (404-safe empty pre-ingest) |

## Projects & nodes

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/api/projects` | list / create `{name, note?}` |
| GET / PUT / DELETE | `/api/projects/{pid}` | read / update / cascade-delete |
| GET / POST | `/api/projects/{pid}/nodes` | list / create (see Node below) |
| PUT / DELETE | `/api/projects/{pid}/nodes/{nid}` | update / delete |

**Node**: `{name, type, lat, lon, elevation_m, mast_height_m, params{…}}` — `type` accepts kebab-case (`rooftop-relay`) or snake_case (`rooftop_relay`); values: rooftop relay, freestanding tower, wifi AP, LoRa gateway, internet gateway, solar repeater, battery router. `params` (all optional, defaults documented in `models.py`): `frequencyMHz, txPowerDbm, antennaGainDbi, azimuthDeg, beamwidthDeg, rxSensitivityDbm, channelBandwidthMHz, powerWatts, batteryWh, solarWatts, hardwareFailureProb, costUsd`.

## RF

| Method | Path | Body (abridged) |
|---|---|---|
| POST | `/api/rf/profile` | `{a:{lat,lon,ant_h_m}, b:{…}, k_factor?, n_samples?}` → path samples + LOS |
| POST | `/api/rf/link` | `{a, b, params:{frequency_hz, tx_power_dbm, tx_gain_dbi, rx_gain_dbi, bandwidth_hz, rx_sensitivity_dbm, …}}` → budget, Fresnel report, building hits, mount suggestions |
| POST | `/api/rf/coverage` | `{node:{lat,lon,ant_h_m}, params{…}, range_m?, grid_n?}` → row-major dBm grid (`-999` = no signal), LRU-cached |

Coordinates must be within ±2° of Asunción — outside that the API answers 422 "outside data coverage" (real limit, not artificial).

## Candidates, optimization, simulation

| Method | Path | Notes |
|---|---|---|
| GET | `/api/candidates` | `?max_candidates&min_margin_db&max_link_distance_m` → pruned rooftop candidates + viable edges (cached by params) |
| POST | `/api/optimize` | `{strategy, budget_usd, gateway_count?, bbox?, preset?, …}` → selection, edges, objective values, baselines, `bom_summary`, `area_filter`/`area_scoped` echo. `bbox` scopes candidates AND demand to the area (+500 m buffer) |
| POST | `/api/optimize/compare` | `{budget_usd}` → all 8 presets scored (coverage, throughput, resilience, cost, fairness) — cold ~44 s, warm ~10 s |
| POST | `/api/optimize/sweep` | `{budgets:[…]}` → coverage-per-budget curve (greedy fast path, ≤2.5 s/solve warm) |
| POST | `/api/simulate/traffic` | `{gateway_ids, demands:'auto'|[…], seed, duration_s, failure:{kind,…}}` → time series, partitions, events |
| POST | `/api/simulate/blackout` | `{hours, grid_restore_hour, cloud, seed, nodes:'auto'|[…]}` → per-node SOC timelines, availability curve, recommendations |

**Presets** (`GET /api/presets`, `GET /api/presets/{id}/demand?curve=business_hours|evening|weekend|tourism_season`): corporate connectivity, remote-worker, tech ecosystem, residential coverage, community disaster resilience, metropolitan backbone, regional long-distance, balanced universal.

## Geography

| Method | Path | Notes |
|---|---|---|
| GET | `/api/geo/tiers` | the 3 adaptive-resolution extents + loading policy |
| GET | `/api/geo/neighborhoods` · `/anchors` · `/clusters` · `/priority-zones` | FeatureCollections |
| GET | `/api/geo/eco?eco_class=` | tech-ecosystem POIs (capped 5,000) + class histogram |
| GET | `/api/geo/completeness` | per-neighborhood data coverage + unresolved names |

## Hardware, costs, exports

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/api/hardware` | catalog; POST creates (accepts `verified`, `specs{power_watts, antenna_gain_dbi, beamwidth_deg}`) |
| POST | `/api/hardware/import` | `{rows:[{name, category, cost_usd, power_watts, antenna_gain_dbi?, beamwidth_deg?, source_url, verified}]}` → per-row accepted/rejected with reasons |
| GET | `/api/costs/summary?project_id=` | per-node BOM + totals (USD + PYG at configurable rate) |
| GET | `/api/export/{pid}/plan.geojson` · `bom.csv` · `summary.md` | downloads |

## Tiles (un-prefixed)

| Path | Notes |
|---|---|
| `/tiles/terrain/{z}/{x}/{y}.png` | terrarium-encoding DEM tiles, z10–15 |
| `/tiles/vector/{set}/{z}/{x}/{y}.pbf` | `set` = `buildings` (z10–16) or `context` (roads/water/boundaries, z10–15); XYZ y-order (TMS flip applied server-side) |
