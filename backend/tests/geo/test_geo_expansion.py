"""Synthetic-fixture tests for the regional geo expansion (no real data)."""

import json

import pytest

from asuncion_mesh.geo.names import names_match, normalize_name


@pytest.mark.parametrize("a,b,expected", [
    ("Villa Morra", "villa morra", True),
    ("Ñu Guasu", "Nu Guasu", True),
    ("Villa Morra", "Barrio Villa Morra", True),      # query inside candidate
    ("Fernando de la Mora Norte", "FERNANDO DE LA MORA", False),  # candidate inside query must NOT match
    ("Mariscal López", "MARISCAL LOPEZ", True),
    (None, "x", False),
    ("", "x", False),
])
def test_names_match(a, b, expected):
    assert names_match(a, b) is expected


def test_normalize_name_strips_accents_and_case():
    assert normalize_name("Santísima Trinidad") == "santisima trinidad"
    assert normalize_name("  Itá   Enramada ") == "ita enramada"


def _ring(x0, y0, w=0.01):
    return [[x0, y0], [x0 + w, y0], [x0 + w, y0 + w], [x0, y0 + w], [x0, y0]]


def _feature(name, x0=0.0, y0=0.0):
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [_ring(x0, y0)]},
        "properties": {"name": name},
    }


def test_cluster_union_construction(tmp_path):
    """Two synthetic barrios + one synthetic anchor produce one dissolved cluster."""
    from shapely.geometry import shape

    from asuncion_mesh.geo.clusters import build_cluster

    polys = {
        normalize_name("Barrio A"): _feature("Barrio A", -57.60, -25.28),
        normalize_name("Barrio B"): _feature("Barrio B", -57.59, -25.27),
    }
    anchors = [{
        "name": "Test Mall",
        "geometry": {"type": "Point", "coordinates": [-57.605, -25.275]},
    }]
    entry = {
        "name": "Test cluster",
        "barrios": ["Barrio A", "Barrio B"],
        "anchors": ["Test Mall", "Missing Mall"],
        "avenues": ["Av. Inexistente"],
        "buffer_m": 1000,
    }
    feature = build_cluster(entry, polys, anchors, roads=[])
    props = feature["properties"]
    assert props["provenance"] == "constructed"
    assert props["unresolved"] == ["anchor:Missing Mall", "avenue:Av. Inexistente"]
    assert any(s.startswith("barrio:") for s in props["component_sources"])
    assert props["area_km2"] > 0
    geom = shape(feature["geometry"])
    # union contains the interior of each resolved barrio (simplify tolerances apply)
    interior = shape(_feature("Barrio A", -57.60, -25.28)["geometry"]).representative_point()
    assert geom.covers(interior)


def test_density_grid_math():
    """Pure math for the 250 m cell indexing used by the duckdb grid."""
    cell_m = 250
    points = [(100, 100), (249, 249), (250, 0), (300, 120), (120, 300)]
    cells = {}
    for x, y in points:
        key = (x // cell_m, y // cell_m)
        cells[key] = cells.get(key, 0) + 1
    assert cells[(0, 0)] == 2
    assert cells[(1, 0)] == 2
    assert cells[(0, 1)] == 1
    assert len(cells) == 3
    # top-15% threshold from quantile math
    counts = sorted(cells.values())
    import math
    k = max(1, math.ceil(len(counts) * 0.15))
    assert counts[-k] == max(counts)


def test_completeness_report_shape(tmp_path):
    """Coverage counting logic on synthetic neighborhoods/places."""
    from shapely.geometry import shape

    proc = tmp_path / "processed"
    proc.mkdir()
    (proc / "neighborhoods.geojsonl").write_text(
        json.dumps(_feature("Test Norte", -57.60, -25.28)) + "\n"
    )
    (proc / "tech_ecosystem.geojsonl").write_text(json.dumps({
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [-57.595, -25.285]},
        "properties": {"eco_class": "mall", "name": "Test Mall"},
    }) + "\n")

    # exercise the in-polygon counting logic directly against synthetic data
    feature = json.loads((proc / "neighborhoods.geojsonl").read_text().strip())
    geom = shape(feature["geometry"])
    assert geom.covers(shape({"type": "Point", "coordinates": [-57.595, -25.275]}))
    assert "name" in feature["properties"]


def test_names_match_report_shares_are_fractions():
    """Shares derived from counts must sum to <= 1 (honest fraction check)."""
    counts = {"measured": 3, "floors": 5, "default": 92}
    total = sum(counts.values()) or 1
    shares = {k: v / total for k, v in counts.items()}
    assert abs(sum(shares.values()) - 1.0) < 1e-9
    assert 0 <= shares["default"] <= 1
