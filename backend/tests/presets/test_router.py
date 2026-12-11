"""Router tests over a synthetic candidate graph (no file deps, no network):
presets listing, demand endpoint, compare/sweep, optimize preset + bbox +
BOM, feasibility/aviation math."""

from __future__ import annotations

import pytest

from asuncion_mesh.api.routers import planning

METRIC_KEYS = {"coverage", "est_throughput_mbps", "resilience_score",
               "deployment_cost_usd", "fairness", "nodes", "edges",
               "runtime_s"}


def test_list_presets(client):
    r = client.get("/api/presets")
    assert r.status_code == 200
    body = r.json()
    assert len(body["presets"]) == 8
    assert {p["id"] for p in body["presets"]} == {
        "corporate_connectivity", "remote_worker_connectivity",
        "tech_ecosystem_connectivity", "residential_coverage",
        "community_disaster_resilience", "metropolitan_backbone",
        "regional_long_distance", "balanced_universal"}
    assert set(body["time_profiles"]) == {
        "business_hours", "evening", "weekend", "tourism_season"}


def test_demand_endpoint_contract(client):
    r = client.get("/api/presets/tech_ecosystem_connectivity/demand"
                   "?curve=business_hours")
    assert r.status_code == 200
    body = r.json()
    assert body["basis"] in {"tech_ecosystem", "population", "uniform"}
    assert len(body["total_by_hour"]) == 24
    for cluster in body["clusters"]:
        assert len(cluster["demand_mbps_by_hour"]) == 24
        assert "poi_count" in cluster and "population_weight" in cluster
    assert any("0.5 Mbps" in a for a in body["assumptions"])
    assert any("documented" in a for a in body["assumptions"])


def test_demand_endpoint_validates(client):
    assert client.get("/api/presets/nope/demand").status_code == 404
    assert client.get(
        "/api/presets/balanced_universal/demand?curve=nope").status_code == 422


def test_compare_returns_8_rows_with_metrics(client):
    r = client.post("/api/optimize/compare",
                    json={"budget_usd": 3000, "base_params": {}})
    assert r.status_code == 200
    body = r.json()
    assert len(body["rows"]) == 8
    ids = {row["preset_id"] for row in body["rows"]}
    assert len(ids) == 8
    for row in body["rows"]:
        assert set(row["metrics"]) == METRIC_KEYS
        m = row["metrics"]
        assert 0.0 <= m["coverage"] <= 1.0
        assert 0.0 <= m["fairness"] <= 1.0
        assert 0.0 <= m["resilience_score"] <= 1.0
        assert m["runtime_s"] >= 0.0
    assert any("greedy" in a for a in body["assumptions"])


def test_compare_preset_metrics_differ(client):
    body = client.post("/api/optimize/compare",
                       json={"budget_usd": 3000, "base_params": {}}).json()
    # presets carry distinct constraint overrides (margins, redundancy,
    # gateway bonus, budget floor) — at least one metric column must vary
    keys = ("nodes", "edges", "deployment_cost_usd", "resilience_score",
            "coverage")
    assert any(len({row["metrics"][k] for row in body["rows"]}) > 1
               for k in keys)


def test_optimize_applies_resilience_preset(client):
    r = client.post("/api/optimize", json={
        "strategy": "greedy", "budget_usd": 5000,
        "preset": "community_disaster_resilience"})
    assert r.status_code == 200
    body = r.json()
    assert body["preset_applied"]["preset_id"] == "community_disaster_resilience"
    applied = body["preset_applied"]["applied"]
    assert applied["required_redundancy"]["preset"] == 2
    assert applied["gateway_count"]["preset"] == 3


def test_optimize_unknown_preset_422(client):
    r = client.post("/api/optimize", json={
        "strategy": "greedy", "budget_usd": 5000, "preset": "bogus"})
    assert r.status_code == 422


def test_optimize_bbox_filter_and_bom(client):
    bbox = [-57.625, -25.315, -57.60, -25.28]  # western slice of the grid
    r = client.post("/api/optimize", json={
        "strategy": "greedy", "budget_usd": 5000, "bbox": bbox})
    assert r.status_code == 200
    body = r.json()
    assert body["area_filter"]["bbox"] == bbox
    assert body["area_filter"]["candidates_in"] < body["area_filter"]["candidates_total"]
    # every selected node inside the bbox
    w, s, e, n = bbox
    for node in body["result"]["selected_nodes"]:
        info = next(c for c in
                    client.get("/api/candidates").json()["candidates"]
                    if c["id"] == node)
        assert w <= info["lon"] <= e and s <= info["lat"] <= n
    bom = body["bom_summary"]
    assert bom["total_usd"] > 0
    assert bom["total_pyg"] > bom["total_usd"]  # PYG > USD numerically
    assert bom["bom"], "aggregated BOM lines must be present"
    for line in bom["bom"]:
        assert {"item", "category", "qty", "unit_cost_usd",
                "subtotal_usd"} <= set(line)


def test_optimize_install_vs_demand_separation(client):
    body = client.post("/api/optimize", json={
        "strategy": "greedy", "budget_usd": 5000}).json()
    assert body["install_sites"]["count"] == len(
        body["result"]["selected_nodes"])
    assert body["install_sites"]["hypothetical"] is True
    assert body["demand_sites"]["basis"] in {
        "tech_ecosystem", "population", "uniform"}
    assert body["demand_sites"]["count"] >= 0


def test_sweep_rows_and_bounds(client):
    budgets = [1000, 2500, 5000, 10000]
    r = client.post("/api/optimize/sweep",
                    json={"budgets": budgets, "preset": "balanced_universal"})
    assert r.status_code == 200
    body = r.json()
    assert body["method"] == "greedy_heuristic"
    assert len(body["rows"]) == len(budgets)
    for row, budget in zip(body["rows"], budgets):
        assert row["budget_usd"] == budget
        assert 0.0 <= row["coverage"] <= 1.0
        assert row["cost_usd"] >= 0
    assert any("MODELED" in a for a in body["assumptions"])


def test_sweep_bbox_filter(client):
    r = client.post("/api/optimize/sweep", json={
        "budgets": [2000], "bbox": [-57.615, -25.305, -57.59, -25.28]})
    assert r.status_code == 200
    body = r.json()
    assert body["area_filter"]["bbox"] == [-57.615, -25.305, -57.59, -25.28]
    assert body["area_filter"]["candidates"] > 0


def test_sweep_validates(client):
    assert client.post("/api/optimize/sweep",
                       json={"budgets": []}).status_code == 422
    assert client.post("/api/optimize/sweep", json={
        "budgets": [1000], "preset": "nope"}).status_code == 404


def test_feasibility_aviation_math():
    # 1 km from the airport reference point: inside a 6 km zone
    near = planning._feasibility(-25.2400 + 0.009, -57.5200, 6000.0)
    far = planning._feasibility(-25.2400 + 0.09, -57.5200, 6000.0)
    assert near["aviation_zone"] is True
    assert far["aviation_zone"] is False
    assert far["aviation_distance_m"] > 6000.0
    # radius is honored exactly at the boundary scaling
    tiny = planning._feasibility(-25.2400 + 0.009, -57.5200, 500.0)
    assert tiny["aviation_zone"] is False
    # honest nulls + always-required permission
    assert near["permission_required"] is True
    assert near["land_use_ok"] is None  # no cached landuse data in tmp config
    assert near["power_available"] is None
    assert "permission" in near["constraint_note"].lower()


def test_candidates_endpoint_has_feasibility(client):
    body = client.get("/api/candidates?aviation_radius_m=1000").json()
    assert body["candidates"], "synthetic graph must yield candidates"
    for c in body["candidates"]:
        assert c["feasibility"]["permission_required"] is True
        assert c["feasibility"]["aviation_zone"] is False  # grid is far away
