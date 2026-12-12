"""Synthetic fixtures for preset/router tests — no network, no real data."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from asuncion_mesh import candidates as cand_mod
from asuncion_mesh import config
from asuncion_mesh.api.routers import planning
from asuncion_mesh.api.routers import presets as presets_router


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
    monkeypatch.setenv("MESH_DB_PATH", str(data_root / "meshlab.sqlite"))
    # caches keyed on real data paths must never leak across tests
    planning._landuse_cache.clear()
    planning._demand_cache.clear()
    planning._graph_cache.clear()
    presets_router._demand_cache.clear()
    return data_root


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def make_synthetic_graph() -> dict:
    """12 candidates on a ~800 m grid near Asunción, viable edges to every
    neighbor within 1200 m, margin 15 dB (passes the default 10 dB and the
    12/14 dB preset floors)."""
    cands = []
    i = 0
    for r in range(3):
        for c in range(4):
            i += 1
            cands.append(cand_mod.Candidate(
                id=f"syn-{i:02d}",
                lat=-25.30 + r * 0.007, lon=-57.62 + c * 0.0075,
                ground_elev_m=100.0, roof_height_m=10.0,
                antenna_h_m=112.0, score=0.6, height_confidence="high",
                power="grid",
            ))
    edges = []
    for a in range(len(cands)):
        for b in range(a + 1, len(cands)):
            ca, cb = cands[a], cands[b]
            d = _haversine_m(ca.lat, ca.lon, cb.lat, cb.lon)
            if d <= 1200.0:
                edges.append(cand_mod.ViableEdge(
                    candidate_a=ca.id, candidate_b=cb.id, distance_m=d,
                    rssi_dbm=-60.0, snr_db=25.0, margin_db=15.0,
                    passes=True, fresnel_ok=True, required_mount_boost_m=0.0,
                    capacity_mbps_est=87.0, latency_ms_est=6.0,
                    install_cost_usd=45.0, failure_prob=0.02,
                ))
    return {"nodes": cands, "edges": edges, "pairs_evaluated": len(edges)}


@pytest.fixture()
def synthetic_graph(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    graph = make_synthetic_graph()
    monkeypatch.setattr(planning, "get_candidate_graph",
                        lambda *a, **k: graph)
    yield graph


@pytest.fixture()
def client(isolated_config: Path, synthetic_graph: dict) -> Iterator[TestClient]:
    from asuncion_mesh.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
