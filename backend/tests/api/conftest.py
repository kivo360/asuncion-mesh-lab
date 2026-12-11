"""Shared fixtures: tmp_path DB and data root, TestClient factory."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from asuncion_mesh import config
from asuncion_mesh.main import create_app, set_store
from asuncion_mesh.store import MeshStore


@pytest.fixture()
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point every config data path at tmp_path so tests never touch real data/."""
    data_root = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_ROOT", data_root)
    monkeypatch.setattr(config, "RAW_ROOT", data_root / "raw")
    monkeypatch.setattr(config, "PROCESSED_ROOT", data_root / "processed")
    monkeypatch.setattr(config, "TILES_ROOT", data_root / "tiles")
    monkeypatch.setattr(config, "DEFAULT_DB_PATH", data_root / "meshlab.sqlite")
    monkeypatch.setattr(config, "BUILDINGS_PARQUET", data_root / "processed" / "buildings_city.parquet")
    monkeypatch.setattr(config, "TERRAIN_TIF", data_root / "processed" / "terrain.tif")
    monkeypatch.setattr(config, "BUILDINGS_MBTILES", data_root / "tiles" / "buildings.mbtiles")
    monkeypatch.setattr(config, "CONTEXT_MBTILES", data_root / "tiles" / "context.mbtiles")
    monkeypatch.setattr(config, "TERRAIN_TILES_DIR", data_root / "tiles" / "terrain")
    monkeypatch.setenv("MESH_DB_PATH", str(data_root / "meshlab.sqlite"))
    return data_root


@pytest.fixture()
def store(isolated_config: Path) -> Iterator[MeshStore]:
    with MeshStore() as mesh_store:
        yield mesh_store


@pytest.fixture()
def client(isolated_config: Path) -> Iterator[TestClient]:
    set_store(None)  # force lazy init against the isolated config
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    set_store(None)
