# RESEARCH.md — Technical research & sources

## RF models (to be validated by rf_engine tests)
- FSPL (Friis): `32.44 + 20log10(f_MHz) + 20log10(d_km)` dB. Anchors: 5.8 GHz @ 1 km ≈ 107.7 dB; 2.4 GHz @ 100 m ≈ 80.0 dB; 915 MHz @ 10 km ≈ 111.6 dB.
- Fresnel r1(m) = sqrt(λ·d1·d2/(d1+d2)); clearance rule ≥ 60% of r1 (LoRa/WiFi practice; ITU guidance).
- Effective Earth radius: k-factor (4/3 standard); culling horizon distance d_horizon = sqrt(2 k R h1)+sqrt(2 k R h2).
- Knife-edge diffraction: ITU-R P.526-15 §4.2 — ν = h·sqrt(2(d1+d2)/(λ d1 d2)); loss curve ≥0 dB for ν≤0, ≈6+... recommended polynomial (P.526 eq. series / ITU-R P.526 tables). Deygout 1964 for multi-edge with main-edge selection.
- Rain: ITU-R P.838-3 k,α coefficient formulas vs frequency; use rain rate R0.01 for PY (Asunción ITU-R P.837 zone ≈ 30-42 mm/h; to verify locally — mark UNVERIFIED until P.837 lookup executed; below 6 GHz rain negligible → document).
- Gaseous: ITU-R P.676-13 simplified (Annex 2) or ITU-R P.676 fit for 0.5-40 GHz; dominant terms: water vapor 22.235 GHz line (irrelevant <6 GHz), dry air oxygen 60 GHz band.
- Noise floor: N = -174 dBm/Hz + 10log10(BW_Hz) + NF.
- 802.11ac MCS→SNR table: use standard published receiver sensitivity/SNR-per-MCS approximations (documented per-row source).
- LoRa: SNR limits per spreading factor SF7..SF12 (-7.5..-20 dB); link budget from documented gateway specs.
- Sources: ITU-R P.526/P.676/P.838/P.837 PDFs (itu.int), TAP/Longley-Rice (NTIA ITS) noted as heavier alternative not required for LOS-dominant mesh links.

## Geospatial
- Overture schema: buildings theme `building` type columns (id, geometry, bbox, height, num_floors, class, subtype, names, sources, confidence); release discovery via S3 list (`overturemaps-us-west-2` bucket, `release/` prefix). Bbox predicate pushdown via `bbox.xmin/xmax/ymin/ymax` struct.
- Copernicus GLO-30: AWS Open Data `copernicus-dem-30m` bucket; COG naming `Copernicus_DSM_COG_10_{lat}_{lon}_DEM/...tif`; EPSG:4326 native; ~30 m posts.
- Terrarium encoding: elevation = (R*256 + G + B/256) - 32768, PNG 256px XYZ tiles; MapLibre `raster-dem` `encoding:"terrarium"`.
- tippecanoe flags: `-zg --minimum-zoom=10 --maximum-zoom=15 --coalesce-densest-as-needed --extend-zooms-if-still-dropping` (LOD via zoom dropping).
- WorldPop constrained 2000-2020 at `data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/` (file layout to confirm at download time).

## Libraries
- duckdb httpfs direct parquet reads with hive partitioning (no CLI install needed; python package).
- numba `@njit(parallel=True)` for coverage grids/profile sampling (dem window cached per node).
- scipy cKDTree for candidate neighbor pruning.
- MapLibre GL JS 5: native terrain-3D, `queryTerrainElevation`, fill-extrusion from vector source; deck.gl MapboxOverlay for heatmaps/mesh layers.

## Verified-by-execution (fill as done)
- [ ] Overture buildings clip: counts + height coverage % (M1)
- [ ] GLO-30 download + terrain tile spot-check vs rasterio (TILES)
- [ ] rf_engine known-value suite green (M4)
