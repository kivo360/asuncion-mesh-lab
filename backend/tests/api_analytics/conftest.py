"""Fixtures for the analytics API tests: synthetic DEM + buildings parquet
in tmp_path (same isolation pattern as tests/api/conftest.py)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import duckdb
import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from rasterio.transform import from_origin

from asuncion_mesh import config
from asuncion_mesh.main import create_app, set_store
from asuncion_mesh.store import MeshStore

# Synthetic AOI: flat 100 m terrain, 30x30 pixels at 0.001° (~111 m) posting,
# spanning lon [-57.640, -57.610], lat [-25.300, -25.270] (city-center scale).
DEM_LEFT = -57.640
DEM_TOP = -25.270
DEM_RES = 0.001
DEM_SHAPE = (30, 30)

# Test nodes inside the synthetic DEM (near Centro lat/lon but within data).
NODE_A = {"lat": -25.2846, "lon": -57.6306}
NODE_B = {"lat": -25.2820, "lon": -57.6280}
NODE_C = {"lat": -25.2846, "lon": -57.6240}  # due east of A (clear reference path)

# Geometry contract (verified against the geodesic paths):
# - A→B (~360 m, NE) crosses ONLY bld-blocker (8 m: blocked at 6 m antennas,
#   clearable with +4..+6 m on one side — exercises mount suggestions).
# - A→C (~720 m, due east at lat -25.2846) crosses NO building (all buildings
#   are ≥100 m off that latitude) — flat-terrain clear-LOS reference path.
BUILDINGS = [
    # id, height_m, confidence, class, wkt polygon
    ("bld-a", 12.0, "high", "residential",
     "POLYGON((-57.63120 -25.28530, -57.63050 -25.28530, -57.63050 -25.28500, "
     "-57.63120 -25.28500, -57.63120 -25.28530))"),
    ("bld-b", 12.0, "high", "commercial",
     "POLYGON((-57.62800 -25.28090, -57.62730 -25.28090, -57.62730 -25.28060, "
     "-57.62800 -25.28060, -57.62800 -25.28090))"),
    ("bld-blocker", 8.0, "high", "public",
     "POLYGON((-57.62965 -25.28360, -57.62895 -25.28360, -57.62895 -25.28300, "
     "-57.62965 -25.28300, -57.62965 -25.28360))"),
    ("bld-c", 15.0, "medium", "residential",
     "POLYGON((-57.62635 -25.27835, -57.62565 -25.27835, -57.62565 -25.27765, "
     "-57.62635 -25.27765, -57.62635 -25.27835))"),
]


@pytest.fixture()
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_root = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_ROOT", data_root)
    monkeypatch.setattr(config, "RAW_ROOT", data_root / "raw")
    monkeypatch.setattr(config, "PROCESSED_ROOT", data_root / "processed")
    monkeypatch.setattr(config, "TILES_ROOT", data_root / "tiles")
    monkeypatch.setattr(config, "DEFAULT_DB_PATH", data_root / "meshlab.sqlite")
    monkeypatch.setattr(config, "BUILDINGS_PARQUET",
                        data_root / "processed" / "buildings_city.parquet")
    monkeypatch.setattr(config, "TERRAIN_TIF", data_root / "processed" / "terrain.tif")
    monkeypatch.setattr(config, "BUILDINGS_MBTILES", data_root / "tiles" / "buildings.mbtiles")
    monkeypatch.setattr(config, "CONTEXT_MBTILES", data_root / "tiles" / "context.mbtiles")
    monkeypatch.setattr(config, "TERRAIN_TILES_DIR", data_root / "tiles" / "terrain")
    monkeypatch.setenv("MESH_DB_PATH", str(data_root / "meshlab.sqlite"))
    return data_root


@pytest.fixture()
def synthetic_data(isolated_config: Path) -> Path:
    """Tiny flat DEM (100 m) + four synthetic buildings incl. a 40 m blocker
    on the A→B segment."""
    processed = isolated_config / "processed"
    processed.mkdir(parents=True, exist_ok=True)

    tif = processed / "terrain.tif"
    transform = from_origin(DEM_LEFT, DEM_TOP, DEM_RES, DEM_RES)
    with rasterio.open(
        tif, "w", driver="GTiff", height=DEM_SHAPE[0], width=DEM_SHAPE[1],
        count=1, dtype="float32", crs="EPSG:4326", transform=transform,
        nodata=-32767.0,
    ) as dst:
        dst.write(np.full(DEM_SHAPE, 100.0, dtype=np.float32), 1)

    con = duckdb.connect()
    try:
        con.execute("INSTALL spatial")
        con.execute("LOAD spatial")
        values = ", ".join(
            f"('{bid}', {h}, '{conf}', '{klass}', 200.0, ST_GeomFromText('{wkt}'))"
            for bid, h, conf, klass, wkt in BUILDINGS
        )
        con.execute(
            f"COPY (SELECT * FROM (VALUES {values}) "
            "t(id, height_m, height_confidence, class, area_m2, geometry_wkb)) "
            f"TO '{config.BUILDINGS_PARQUET.as_posix()}'"
        )
    finally:
        con.close()
    return isolated_config


@pytest.fixture()
def store(synthetic_data: Path) -> Iterator[MeshStore]:
    with MeshStore() as mesh_store:
        yield mesh_store


@pytest.fixture()
def client(synthetic_data: Path) -> Iterator[TestClient]:
    set_store(None)  # force lazy init against the isolated config
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    set_store(None)


def pytest_configure(config):
    # registered here (not pyproject, which is frozen for this task) to clear
    # the PytestUnknownMarkWarning on @pytest.mark.integration
    config.addinivalue_line(
        "markers", "integration: reads real Asunción data files (skip if missing)")
