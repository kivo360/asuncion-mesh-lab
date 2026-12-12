"""Router fail-soft tests with synthetic PROCESSED_ROOT fixtures."""

import json

import pytest
from fastapi.testclient import TestClient

from asuncion_mesh import config


@pytest.fixture()
def client(monkeypatch, tmp_path):
    proc = tmp_path / "processed"
    proc.mkdir()
    monkeypatch.setattr(config, "PROCESSED_ROOT", proc)
    from fastapi import FastAPI

    from asuncion_mesh.api.routers import geo as geo_router

    app = FastAPI()
    app.include_router(geo_router.router, prefix="/api")
    return TestClient(app), proc


def _feature(name):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [-57.6, -25.3]},
        "properties": {"name": name, "eco_class": "mall"},
    }


def test_neighborhoods_404_fail_soft(client):
    c, _ = client
    r = c.get("/api/geo/neighborhoods")
    assert r.status_code == 404
    assert "not generated yet" in r.json()["detail"]


def test_clusters_404_fail_soft(client):
    c, _ = client
    r = c.get("/api/geo/clusters")
    assert r.status_code == 404


def test_completeness_404_fail_soft(client):
    c, _ = client
    r = c.get("/api/geo/completeness")
    assert r.status_code == 404


def test_export_unknown_404(client):
    c, _ = client
    r = c.get("/api/geo/export/nope")
    assert r.status_code == 404
    assert "unknown export" in r.json()["detail"]


def test_export_missing_file_404(client):
    c, _ = client
    r = c.get("/api/geo/export/priority_zones")
    assert r.status_code == 404


def test_metropolitan_extent_always_available(client):
    c, _ = client
    r = c.get("/api/geo/export/metropolitan_extent")
    assert r.status_code == 200
    fc = json.loads(r.content)
    assert fc["features"][0]["properties"]["bbox"] == list(config.REGION_BBOX)


def test_neighborhoods_served_from_geojsonl(client):
    c, proc = client
    (proc / "neighborhoods.geojsonl").write_text(json.dumps(_feature("Villa Morra")) + "\n")
    r = c.get("/api/geo/neighborhoods")
    assert r.status_code == 200
    assert r.json()["features"][0]["properties"]["name"] == "Villa Morra"


def test_eco_filter_and_summary(client):
    c, proc = client
    lines = "\n".join(json.dumps(_feature(f"Mall {i}")) for i in range(3))
    (proc / "tech_ecosystem.geojsonl").write_text(lines + "\n")
    r = c.get("/api/geo/eco")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["counts"]["mall"] == 3
    assert body["summary"]["cap"] == 5000
    r2 = c.get("/api/geo/eco", params={"eco_class": "office"})
    assert r2.status_code == 200
    assert r2.json()["features"] == []
    r3 = c.get("/api/geo/eco", params={"eco_class": "not_a_class"})
    assert r3.status_code == 422


def test_tiers_endpoint(client):
    c, _ = client
    r = c.get("/api/geo/tiers")
    assert r.status_code == 200
    body = r.json()
    assert set(body["bboxes"]) == {"tier1_priority", "tier2_asuncion", "tier3_region"}
    assert body["policy"]["tier3_region"]["buildings"] == "none"
