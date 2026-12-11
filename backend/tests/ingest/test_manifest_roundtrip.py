"""ManifestStore roundtrip with tmp_path fixtures only (no real data touched)."""

import json

from asuncion_mesh.ingest.common import ManifestStore


def test_roundtrip(tmp_path):
    path = tmp_path / "processed" / "manifest.json"
    store = ManifestStore(path)
    assert store.data == {}

    store.update(
        "terrain_city",
        source_url="https://example.com/t.tif",
        fetched_at="2026-12-11T00:00:00Z",
        sha256="abc123",
        bytes=42,
        license="test",
        status="ok",
    )
    assert (tmp_path / "processed" / "manifest.json").exists()

    reloaded = ManifestStore(path)
    entry = reloaded.get("terrain_city")
    assert entry["sha256"] == "abc123"
    assert entry["bytes"] == 42
    assert entry["status"] == "ok"

    reloaded.update("terrain_city", status="failed")
    final = json.loads(path.read_text())
    assert final["terrain_city"]["status"] == "failed"
    assert final["terrain_city"]["sha256"] == "abc123"

    assert "terrain_city" in reloaded
    assert "nope" not in reloaded
