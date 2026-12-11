"""Vector tile CLI tests: tippecanoe over tiny geojsonl, merge correctness."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from asuncion_mesh.tiles.vector_tiles import (
    build_buildings,
    merge_mbtiles,
    run_tippecanoe,
    verify_mbtiles,
)

pytestmark = pytest.mark.skipif(
    shutil.which("tippecanoe") is None, reason="tippecanoe binary not installed"
)


def make_geojsonl(tmp_path: Path, name: str, lons: list[float]) -> Path:
    lines = [
        json.dumps(
            {
                "type": "Feature",
                "properties": {"kind": name, "i": i},
                "geometry": {"type": "Point", "coordinates": [lon, -25.28]},
            }
        )
        for i, lon in enumerate(lons)
    ]
    path = tmp_path / f"{name}.geojsonl"
    path.write_text("\n".join(lines) + "\n")
    return path


def tile_layers(path: Path) -> set[str]:
    """Parse vector_layers from metadata json."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        meta = dict(conn.execute("SELECT name, value FROM metadata"))
    finally:
        conn.close()
    return {layer["id"] for layer in json.loads(meta["json"])["vector_layers"]}


def test_buildings_points(tmp_path):
    input_path = make_geojsonl(tmp_path, "buildings", [-57.65, -57.64, -57.63])
    out = tmp_path / "buildings.mbtiles"
    stats = build_buildings(input_path, out)
    assert out.exists()
    assert stats["tiles"] >= 1
    assert stats["minzoom"] >= 10
    assert stats["maxzoom"] <= 15
    assert tile_layers(out) == {"buildings"}
    # round-trip through verify
    again = verify_mbtiles(out)
    assert again["format"] == "pbf"
    # properties kept: kind attribute survives into the layer spec
    conn = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    layer_json = dict(conn.execute("SELECT name, value FROM metadata"))["json"]
    conn.close()
    fields = json.loads(layer_json)["vector_layers"][0]["fields"]
    assert "kind" in fields


def test_merge_overlap_concatenates_layers(tmp_path):
    """Two single-layer mbtiles sharing a (z,x,y) tile must merge to a
    multi-layer tile — blob concat, no rows dropped."""
    tile_a = -57.655
    roads = make_geojsonl(tmp_path, "roads", [tile_a])
    water = make_geojsonl(tmp_path, "water", [tile_a])
    roads_mb = tmp_path / "roads.mbtiles"
    water_mb = tmp_path / "water.mbtiles"
    run_tippecanoe(roads_mb, roads, "roads")
    run_tippecanoe(water_mb, water, "water")
    out = tmp_path / "merged.mbtiles"
    merge_mbtiles({"roads": roads_mb, "water": water_mb}, out)

    assert tile_layers(out) == {"roads", "water"}
    conn_check = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    stored_types = {
        t[0]
        for t in conn_check.execute("SELECT DISTINCT typeof(tile_data) FROM tiles")
    }
    conn_check.close()
    assert stored_types == {"blob"}, stored_types

    # both inputs fall in the same tile at every zoom; assert the merged
    # row for the maxzoom tile contains BOTH layer bodies (blob concat)
    conn = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    try:
        zoom, col, row = conn.execute(
            "SELECT zoom_level, tile_column, tile_row FROM tiles "
            "ORDER BY zoom_level DESC LIMIT 1"
        ).fetchone()
        blob = conn.execute(
            "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
            (zoom, col, row),
        ).fetchone()[0]
        conn.close()
    except TypeError:
        conn.close()
        pytest.fail("no tiles in merged output")
    # MVT proto: layer field = tag 0x0A + varint length + name bytes;
    # --no-tile-compression keeps bodies plain, so raw scan is valid
    name_a = len("roads").to_bytes(1, "big")
    name_b = len("water").to_bytes(1, "big")
    assert b"\n" + name_a + b"roads" in blob
    assert b"\n" + name_b + b"water" in blob


def test_context_wiring_end_to_end(tmp_path, monkeypatch):
    """Full context path: three overlapping inputs → one multi-layer mbtiles."""
    import asuncion_mesh.tiles.vector_tiles as vt

    for layer, lons in (
        ("roads", [-57.65, -57.64]),
        ("water", [-57.65]),
        ("boundaries", [-57.65, -57.63]),
    ):
        path = make_geojsonl(tmp_path, layer, lons)
        monkeypatch.setitem(vt.CONTEXT_INPUTS, layer, path)
    out = tmp_path / "context.mbtiles"
    stats = vt.build_context(out)
    assert tile_layers(out) == {"roads", "water", "boundaries"}
    assert stats["tiles"] >= 1
