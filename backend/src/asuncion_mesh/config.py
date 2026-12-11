"""Path constants, default AOI, and environment facts for Asunción Mesh Lab."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = Path(os.environ.get("MESH_DATA_ROOT", REPO_ROOT / "data"))
RAW_ROOT = DATA_ROOT / "raw"
PROCESSED_ROOT = DATA_ROOT / "processed"
TILES_ROOT = DATA_ROOT / "tiles"

DEFAULT_DB_PATH = DATA_ROOT / "meshlab.sqlite"
BUILDINGS_PARQUET = PROCESSED_ROOT / "buildings_city.parquet"
TERRAIN_TIF = PROCESSED_ROOT / "terrain.tif"
BUILDINGS_MBTILES = TILES_ROOT / "buildings.mbtiles"
CONTEXT_MBTILES = TILES_ROOT / "context.mbtiles"

# Asunción capital district default AOI (verified extents 2026-12)
AOI_BBOX = (-57.68, -25.36, -57.54, -25.24)  # lon_min, lat_min, lon_max, lat_max
CITY_CENTER = (-57.635, -25.284)  # lon, lat

# Engineering CRS (ADR-006)
WGS84 = "EPSG:4326"
UTM_21S = "EPSG:32721"

# Resource limits (spec §3)
MAX_WORKER_MEMORY_GB = 8
MAX_HEAVY_WORKERS = 4
MIN_FREE_DISK_GB = 20
MAX_DATASET_GB = 10

# Greater Asunción regional expansion (2026-12)
REGION_BBOX = (-57.80, -25.60, -57.23, -25.05)
TIER_BBOXES = {
    "tier1_priority": (-57.625, -25.335, -57.515, -25.245),
    "tier2_asuncion": (-57.68, -25.40, -57.50, -25.20),
    "tier3_region": REGION_BBOX,
}
# Per-tier loading policy: which artifacts are ingested at full fidelity per tier.
TIER_POLICIES = {
    "tier1_priority": {
        "buildings": "full",
        "terrain": "city",
        "places": "full",
        "boundaries": "full",
        "tiles": "z10-16",
    },
    "tier2_asuncion": {
        "buildings": "full",
        "terrain": "city",
        "places": "full",
        "boundaries": "full",
        "tiles": "z10-15",
    },
    "tier3_region": {
        "buildings": "none",  # lazy: not ingested by default
        "terrain": "region",
        "places": "bbox",
        "boundaries": "admin",
        "tiles": "none",
    },
}
REGIONAL_TERRAIN_TIF = PROCESSED_ROOT / "terrain_region.tif"
INE_DIR = RAW_ROOT / "ine2022"

TERRAIN_TILES_DIR = TILES_ROOT / "terrain"
TERRAIN_ZOOM_RANGE = (10, 15)
VECTOR_ZOOM_RANGE = (10, 15)


def ensure_dirs() -> None:
    for path in (RAW_ROOT, PROCESSED_ROOT, TILES_ROOT, TERRAIN_TILES_DIR):
        path.mkdir(parents=True, exist_ok=True)
