"""RF endpoint tests on the synthetic DEM + buildings fixtures."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.api_analytics.conftest import NODE_A, NODE_B, NODE_C

LINK_PARAMS = {
    "frequency_hz": 5.8e9, "tx_power_dbm": 24.0, "tx_gain_dbi": 20.0,
    "rx_gain_dbi": 20.0, "bandwidth_hz": 20e6, "rx_sensitivity_dbm": -75.0,
}


def _ant(node: dict, ant_h: float = 6.0) -> dict:
    return {**node, "ant_h_m": ant_h}


def test_profile_flat_terrain_clear(client: TestClient):
    # A→C crosses no building: LOS clear, ground = 100 m flat
    r = client.post("/api/rf/profile", json={
        "a": _ant(NODE_A), "b": _ant(NODE_C), "n_samples": 60})
    assert r.status_code == 200
    body = r.json()
    assert body["los"]["clear"] is True
    assert body["los"]["min_clearance_m"] > 0
    assert len(body["samples"]) == 60
    s0 = body["samples"][0]
    assert s0["ground_m"] == pytest.approx(100.0, abs=1.0)
    assert body["distance_m"] > 300


def test_profile_with_building_block(client: TestClient):
    # A→B crosses the 40 m synthetic blocker: building sample + blocked LOS
    r = client.post("/api/rf/profile", json={"a": _ant(NODE_A), "b": _ant(NODE_B)})
    assert r.status_code == 200
    body = r.json()
    assert body["los"]["clear"] is False
    assert body["los"]["blocked_by"] == "bld-blocker"
    hits = [s for s in body["samples"] if s["is_building"]]
    assert hits and any(s["building_id"] == "bld-blocker" for s in hits)
    assert max(s["object_m"] for s in hits) == pytest.approx(8.0)


def test_link_budget_pass_and_fail_reasons(client: TestClient):
    # short link at 5.8 GHz with 40 dB total gain: comfortable pass
    r = client.post("/api/rf/link", json={
        "a": _ant(NODE_A), "b": _ant(NODE_C), "params": LINK_PARAMS})
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["passes"] is True
    assert res["margin_db"] > 10
    assert res["reasons"] == []

    # very long weak link: expect explicit failure reasons, no fabrication
    far = {"lat": -25.2990, "lon": -57.6390, "ant_h_m": 6.0}
    r2 = client.post("/api/rf/link", json={
        "a": _ant(NODE_A), "b": far,
        "params": {**LINK_PARAMS, "tx_power_dbm": 0.0, "tx_gain_dbi": 0.0,
                   "rx_gain_dbi": 0.0, "rx_sensitivity_dbm": -50.0}})
    assert r2.status_code == 200
    res2 = r2.json()["result"]
    assert res2["passes"] is False
    assert res2["reasons"]


def test_link_fresnel_and_suggestions(client: TestClient):
    r = client.post("/api/rf/link", json={
        "a": _ant(NODE_A), "b": _ant(NODE_B), "params": LINK_PARAMS})
    assert r.status_code == 200
    body = r.json()
    assert body["fresnel"] and "d_m" in body["fresnel"][0]
    assert body["building_hits"]
    # blocked link → suggestions are {a_ant_h_m,b_ant_h_m,margin_db,passes}
    for s in body["suggestions"]:
        assert set(s) == {"a_ant_h_m", "b_ant_h_m", "margin_db", "passes"}
        assert s["passes"] is True
    # passing link on the clear path → empty suggestions
    r2 = client.post("/api/rf/link", json={
        "a": _ant(NODE_A), "b": _ant(NODE_C), "params": LINK_PARAMS})
    assert r2.json()["suggestions"] == []


def test_coverage_grid_shape_sentinels(client: TestClient):
    r = client.post("/api/rf/coverage", json={
        "node": _ant(NODE_A),
        "params": {"frequency_hz": 5.8e9, "tx_power_dbm": 24.0,
                   "tx_gain_dbi": 20.0, "rx_sensitivity_dbm": -75.0},
        "range_m": 500, "grid_n": 32})
    assert r.status_code == 200
    body = r.json()
    assert len(body["values"]) == 32 * 32
    assert body["n"] == 32 and body["res_m"] == pytest.approx(1000 / 32)
    assert body["max_dbm"] > -999
    # corners beyond the 500 m range circle are sentinel-masked
    assert -999.0 in body["values"]
    assert body["min_dbm"] >= body["max_dbm"] - 200  # sane dBm span


def test_coverage_cache_hit(client: TestClient):
    payload = {
        "node": _ant(NODE_B),
        "params": {"frequency_hz": 5.8e9, "tx_power_dbm": 24.0,
                   "tx_gain_dbi": 20.0, "rx_sensitivity_dbm": -75.0},
        "range_m": 300, "grid_n": 24}
    first = client.post("/api/rf/coverage", json=payload).json()
    second = client.post("/api/rf/coverage", json=payload).json()
    assert second["values"] == first["values"]
    assert second["computed_in_ms"] <= first["computed_in_ms"]


def test_validation_errors(client: TestClient):
    # bad frequency shape
    r = client.post("/api/rf/link", json={
        "a": _ant(NODE_A), "b": _ant(NODE_B),
        "params": {**LINK_PARAMS, "frequency_hz": 100.0}})
    assert r.status_code == 422
    # outside the ±2° data coverage window
    r2 = client.post("/api/rf/profile", json={
        "a": _ant({"lat": 10.0, "lon": 10.0}), "b": _ant(NODE_B)})
    assert r2.status_code == 422
    assert r2.json()["detail"] == "outside data coverage"
    # coordinates outside the DEM extent are a real coverage error too
    r3 = client.post("/api/rf/profile", json={
        "a": _ant({"lat": -27.0, "lon": -57.6306}), "b": _ant(NODE_B)})
    assert r3.status_code == 422


@pytest.mark.integration
def test_profile_real_centro_rooftops():
    """Real Asunción data: two Centro rooftops ~330 m apart."""
    from asuncion_mesh import config
    from asuncion_mesh.main import create_app, set_store

    if not config.TERRAIN_TIF.exists() or not config.BUILDINGS_PARQUET.exists():
        pytest.skip("real data not downloaded")

    set_store(None)
    app = create_app()
    with TestClient(app) as c:
        r = c.post("/api/rf/profile", json={
            "a": {"lat": -25.2846, "lon": -57.6306, "ant_h_m": 6.0},
            "b": {"lat": -25.2820, "lon": -57.6280, "ant_h_m": 6.0}})
    assert r.status_code == 200
    body = r.json()
    assert 250 < body["distance_m"] < 450
    assert body["samples"][0]["ground_m"] is not None
