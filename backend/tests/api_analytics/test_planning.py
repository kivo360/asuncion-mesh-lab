"""Planning endpoint tests on synthetic fixtures (candidates, optimize,
traffic, blackout, exports) + real-data integration markers."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tests.api_analytics.conftest import NODE_A


def _gateways(client: TestClient) -> list[str]:
    r = client.get("/api/candidates", params={"max_candidates": 50})
    assert r.status_code == 200
    body = r.json()
    assert body["candidates"], "synthetic data must yield candidates"
    assert all(c["hypothetical"] is True for c in body["candidates"])
    assert body["stats"]["candidate_count"] == len(body["candidates"])
    return [c["id"] for c in body["candidates"]][:2]


def test_candidates_on_synthetic_grid(client: TestClient):
    r = client.get("/api/candidates",
                   params={"max_candidates": 50, "min_margin_db": 10})
    assert r.status_code == 200
    body = r.json()
    for c in body["candidates"]:
        assert {"id", "lat", "lon", "ground_elev_m", "roof_height_m",
                "mount_height_m", "height_asl_m", "score",
                "height_confidence", "hypothetical"} <= set(c)
        # mount is above ground; ASL total is ground + mount
        assert c["height_asl_m"] == pytest.approx(
            c["ground_elev_m"] + c["mount_height_m"], abs=1.0)
    for e in body["edges"]:
        assert {"a", "b", "distance_m", "rssi_dbm", "snr_db", "margin_db",
                "passes", "fresnel_ok", "capacity_mbps", "latency_ms",
                "install_cost_usd", "failure_prob"} <= set(e)
    # cached second call is identical
    r2 = client.get("/api/candidates", params={"max_candidates": 50,
                                               "min_margin_db": 10})
    assert r2.json() == body


def test_optimize_greedy_under_budget_with_baselines(client: TestClient):
    gateways = _gateways(client)
    r = client.post("/api/optimize", json={
        "strategy": "greedy", "budget_usd": 5000.0,
        "gateway_count": len(gateways) or 2, "seed": 7})
    assert r.status_code == 200
    body = r.json()
    res = body["result"]
    # honest label: heuristic pipeline, never labeled exact optimum
    assert res["method"].startswith("greedy")
    assert "mip_exact" not in res["method"]
    assert any("population weights" in n for n in res["notes"])
    assert res["objective_values"]["min_cost"] <= 5000.0
    assert len(res["baseline_comparison"]) >= 2
    assert all("objective_values" in b and "cost_usd" in b
               for b in res["baseline_comparison"])


def test_optimize_selection_grows_with_budget(client: TestClient):
    sizes = []
    for budget in (500.0, 3000.0):
        r = client.post("/api/optimize", json={
            "strategy": "greedy", "budget_usd": budget,
            "gateway_count": 1, "max_relays": 20, "seed": 7})
        assert r.status_code == 200
        res = r.json()["result"]
        assert res["objective_values"]["min_cost"] <= budget + 1e-6
        sizes.append((len(res["selected_nodes"]), len(res["selected_edges"])))
    assert sizes[1][0] >= sizes[0][0], f"selection must not shrink with budget: {sizes}"


def test_traffic_auto_gateways_and_default_epicenter(client: TestClient):
    r = client.post("/api/simulate/traffic", json={
        "gateway_ids": [], "demands": "auto", "seed": 7, "duration_s": 5,
        "failure": {"kind": "geo_correlated", "radius_m": 400.0}})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["gateway_ids"]
    assert any("auto-derived" in n for n in body["summary"]["notes"])
    assert any("centroid" in n for n in body["summary"]["notes"])


def test_optimize_mip_label_is_honest(client: TestClient):
    r = client.post("/api/optimize", json={
        "strategy": "mip", "budget_usd": 5000.0, "gateway_count": 2})
    assert r.status_code == 200
    assert r.json()["result"]["method"] in (
        "mip_exact", "mip_feasible", "mip_fallback_greedy", "mip_infeasible",
        "infeasible", "greedy")


def test_traffic_seeded_reproducibility(client: TestClient):
    gateways = _gateways(client)
    payload = {
        "gateway_ids": gateways, "demands": "auto", "seed": 7, "duration_s": 10}
    r1 = client.post("/api/simulate/traffic", json=payload)
    r2 = client.post("/api/simulate/traffic", json=payload)
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["time_series"] == r2.json()["time_series"]
    body = r1.json()
    ts = body["time_series"]
    assert ts and {"t_s", "routed_mbps", "dropped_mbps", "latency_ms_p50",
                   "latency_ms_p95", "active_nodes", "active_links",
                   "utilization", "events"} <= set(ts[0])
    assert body["partitions"] == [
        {"nodes": p["nodes"], "has_gateway": False} for p in body["partitions"]]


def test_traffic_failure_and_unknown_gateway(client: TestClient):
    gateways = _gateways(client)
    r = client.post("/api/simulate/traffic", json={
        "gateway_ids": gateways, "demands": [{"node_id": gateways[0],
                                              "demand_mbps": 5.0}],
        "seed": 3, "duration_s": 5,
        "failure": {"kind": "random_nodes", "p": 0.5}})
    assert r.status_code == 200
    r2 = client.post("/api/simulate/traffic", json={
        "gateway_ids": ["nope"], "demands": "auto"})
    assert r2.status_code == 422


def test_blackout_battery_depletion_hand_check(client: TestClient):
    # 10 W load, 200 Wh battery, no solar, grid far beyond the window:
    # usable 200·0.9 = 180 Wh ÷ (10/0.95) W ≈ 17.1 h → shutdown ≈ 17–18
    r = client.post("/api/simulate/blackout", json={
        "hours": 24, "grid_restore_hour": 48, "cloud": "clear", "seed": 7,
        "nodes": [{"id": "n1", "power_watts": 10.0, "battery_wh": 200.0,
                   "solar_watts": 0.0}]})
    assert r.status_code == 200
    body = r.json()
    tl = body["node_timelines"]["n1"]
    shutdown = next(s["shutdown_hour"] for s in tl if "shutdown_hour" in s)
    assert 15 <= shutdown <= 19
    assert all("availability_frac" in a and "coverage_pct" in a
               for a in body["availability"])
    assert len(body["availability"]) == 24
    # availability actually drops during the outage (battery depletes ~h17)
    assert body["availability"][0]["availability_frac"] == 1.0
    assert body["availability"][-1]["availability_frac"] == pytest.approx(0.0)
    # recommendations carry real Wh numbers, never absurd / zero-divided text
    text = " ".join(body["recommendations"])
    assert "deficit" in text
    assert "200" in text or "battery" in text


def test_blackout_auto_nodes_documented(client: TestClient):
    r = client.post("/api/simulate/blackout", json={
        "hours": 30, "grid_restore_hour": 24, "cloud": "overcast",
        "nodes": "auto"})
    assert r.status_code == 200
    body = r.json()
    assert body["recommendations"]
    assert any("auto nodes" in rec for rec in body["recommendations"])
    text = " ".join(body["recommendations"])
    # honesty guards: no absurd magnitudes from zero-division, and battery-0
    # nodes are described as battery-less rather than "shut down"
    assert "e+" not in text and "000000" not in text
    assert "no battery" in text or "shut down at hour" not in text


def _make_project(client: TestClient) -> str:
    r = client.post("/api/projects",
                    json={"name": "Costs test", "note": ""})
    assert r.status_code in (200, 201)
    pid = r.json()["id"]
    rn = client.post(f"/api/projects/{pid}/nodes", json={
        "name": "Centro rooftop", "type": "rooftop_relay",
        "lat": NODE_A["lat"], "lon": NODE_A["lon"]})
    assert rn.status_code == 201
    return pid


def test_costs_summary(client: TestClient):
    pid = _make_project(client)
    r = client.get("/api/costs/summary", params={"project_id": pid})
    assert r.status_code == 200
    body = r.json()
    assert body["per_node"] and body["bom_lines"]
    line = body["bom_lines"][0]
    assert {"node_name", "item", "category", "qty", "unit_cost_usd",
            "subtotal_usd"} <= set(line)
    assert body["project_total_usd"] > 0
    assert body["exchange_rate"] > 0
    assert "PYG rate configurable" in body["note"]
    assert body["project_total_pyg"] == pytest.approx(
        body["project_total_usd"] * body["exchange_rate"], rel=0.01)
    r2 = client.get("/api/costs/summary", params={"project_id": "missing"})
    assert r2.status_code == 404


def test_exports_geojson_csv_md(client: TestClient):
    pid = _make_project(client)
    r = client.get(f"/api/export/{pid}/plan.geojson")
    assert r.status_code == 200
    assert "attachment" in r.headers.get("content-disposition", "")
    fc = json.loads(r.text)
    assert fc["type"] == "FeatureCollection"
    points = [f for f in fc["features"] if f["geometry"]["type"] == "Point"]
    assert points and points[0]["properties"]["name"] == "Centro rooftop"
    assert "params" in points[0]["properties"]

    rc = client.get(f"/api/export/{pid}/bom.csv")
    assert rc.status_code == 200
    assert "attachment" in rc.headers.get("content-disposition", "")
    rows = rc.text.strip().splitlines()
    assert rows[0].startswith("node_name,item,category")
    assert len(rows) > 1 and "Centro rooftop" in rc.text

    rm = client.get(f"/api/export/{pid}/summary.md")
    assert rm.status_code == 200
    assert "attachment" in rm.headers.get("content-disposition", "")
    text = rm.text
    assert "Stored nodes: 1" in text
    assert "MODELED" in text and "HYPOTHETICAL" in text
    assert "GLO-30" in text


@pytest.mark.integration
def test_candidates_real_data():
    """Real Asunción buildings: candidate discovery over 320k rooftops."""
    from asuncion_mesh import config
    from asuncion_mesh.main import create_app, set_store

    if not config.BUILDINGS_PARQUET.exists() or not config.TERRAIN_TIF.exists():
        pytest.skip("real data not downloaded")
    set_store(None)
    app = create_app()
    with TestClient(app) as c:
        r = c.get("/api/candidates",
                  params={"max_candidates": 200, "min_margin_db": 10,
                          "max_link_distance_m": 2500})
    assert r.status_code == 200
    body = r.json()
    assert 1 <= body["stats"]["candidate_count"] <= 200
    assert body["stats"]["computed_pairs"] > 0
    assert all(-25.4 < c["lat"] < -25.2 for c in body["candidates"])
