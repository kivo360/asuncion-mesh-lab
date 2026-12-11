"""HTTP API tests: health, lifecycle, hardware seed, search/tile 404-safety, AOI."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["counts"] == {"projects": 0, "nodes": 0}
    assert isinstance(body["dataRootExists"], bool)


def test_project_node_lifecycle(client: TestClient) -> None:
    created = client.post("/api/projects", json={"name": "core"})
    assert created.status_code == 201
    project_id = created.json()["id"]

    node = client.post(
        f"/api/projects/{project_id}/nodes",
        json={"name": "relay-1", "type": "rooftop_relay", "lat": -25.28, "lon": -57.63},
    )
    assert node.status_code == 201
    assert node.json()["params"]["frequencyMHz"] == 5800.0
    node_id = node.json()["id"]

    listed = client.get(f"/api/projects/{project_id}/nodes")
    assert listed.status_code == 200
    assert [n["id"] for n in listed.json()] == [node_id]

    patched = client.patch(f"/api/projects/{project_id}", json={"note": "main build"})
    assert patched.status_code == 200 and patched.json()["note"] == "main build"

    bad_node = client.post(
        f"/api/projects/{project_id}/nodes",
        json={"name": "bad", "type": "rooftop_relay", "lat": 91.0, "lon": 0.0},
    )
    assert bad_node.status_code == 422

    deleted = client.delete(f"/api/projects/{project_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/projects/{project_id}").status_code == 404


def test_scenario_crud(client: TestClient) -> None:
    project_id = client.post("/api/projects", json={"name": "p"}).json()["id"]
    created = client.post(
        f"/api/projects/{project_id}/scenarios",
        json={"name": "outage", "kind": "power_outage", "seed": 7},
    )
    assert created.status_code == 201
    scenario_id = created.json()["id"]
    assert client.get(f"/api/scenarios/{scenario_id}").json()["seed"] == 7
    assert client.delete(f"/api/scenarios/{scenario_id}").status_code == 204


def test_hardware_seed_idempotent(client: TestClient) -> None:
    first = client.post("/api/hardware/seed-defaults").json()
    first_count = len(first)
    assert first_count >= 14
    second_count = len(client.post("/api/hardware/seed-defaults").json())
    assert first_count == second_count
    listed = client.get("/api/hardware").json()
    assert len(listed) == first_count


def test_custom_hardware_profile(client: TestClient) -> None:
    response = client.post(
        "/api/hardware",
        json={"name": "custom dish", "category": "ptp_dish_5ghz", "cost_usd": 55.0},
    )
    assert response.status_code == 201
    profile = response.json()
    assert profile["verified"] is False
    assert client.get(f"/api/hardware/{profile['id']}").status_code == 200


def test_search_404_safe_without_data(client: TestClient) -> None:
    response = client.get("/api/search", params={"q": "la encarnación"})
    assert response.status_code == 200
    assert response.json() == []


def test_tiles_404_without_mbtiles(client: TestClient) -> None:
    response = client.get("/tiles/vector/buildings/12/3800/6200.pbf")
    assert response.status_code == 404
    assert client.get("/tiles/vector/unknown/1/0/0.pbf").status_code == 404
    assert client.get("/tiles/terrain/12/3800/6200.png").status_code == 404


def test_tiles_serve_gzipped_blob(client: TestClient, isolated_config) -> None:
    import gzip
    import sqlite3

    from asuncion_mesh import config

    mbtiles = config.BUILDINGS_MBTILES
    mbtiles.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(mbtiles)
    con.execute(
        "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, "
        "tile_data BLOB)"
    )
    # MBTiles stores TMS y (from bottom); the handler flips XYZ→TMS, so the
    # fixture inserts the TMS row for XYZ y=2048 (z12 max is 4095; the old
    # fixture's y=6200 was out of range and could never be served)
    con.execute(
        "INSERT INTO tiles VALUES (12, 3800, 2047, ?)", (gzip.compress(b"<map"),)
    )
    con.commit()
    con.close()

    response = client.get("/tiles/vector/buildings/12/3800/2048.pbf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert response.headers["content-encoding"] == "gzip"
    # tile_row is TMS: a missing row 404s cleanly
    assert client.get("/tiles/vector/buildings/12/3800/6199.pbf").status_code == 404


def test_terrain_tile_served_when_present(client: TestClient, isolated_config) -> None:
    from asuncion_mesh import config

    tile = config.TERRAIN_TILES_DIR / "12" / "3800" / "6200.png"
    tile.parent.mkdir(parents=True, exist_ok=True)
    tile.write_bytes(b"\x89PNG fake")
    response = client.get("/tiles/terrain/12/3800/6200.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"


def test_aoi_shape(client: TestClient) -> None:
    response = client.get("/api/aoi")
    assert response.status_code == 200
    body = response.json()
    assert body["bbox"] == [-57.68, -25.36, -57.54, -25.24]
    assert body["center"] == [-57.635, -25.284]
    assert body["boundary"] is None


def test_relay_suitability_handles_missing_height_value() -> None:
    from asuncion_mesh.api.routers.geo import _relay_suitability

    result = _relay_suitability(None, True, 120.0, "residential")
    assert 0 <= result["score"] <= 100
    assert any("value missing" in reason for reason in result["reasons"])
    known = _relay_suitability(15.0, True, 150.0, "residential")
    assert known["score"] > result["score"]
