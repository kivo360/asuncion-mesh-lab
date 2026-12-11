"""Demand modeling tests: time-profile shapes, documented assumptions,
and the honest basis fallback chain. No network, no real data files."""

from __future__ import annotations

import json

import pytest

from asuncion_mesh import geo_readers
from asuncion_mesh.demand import (
    MBPS_PER_POI_PEAK,
    MBPS_PER_POP_CELL,
    TIME_PROFILES,
    DemandSite,
    build_demand_sites,
    cluster_demand,
    demand_by_hour,
    load_tech_places,
)


def test_business_peak_exceeds_night_trough():
    m = TIME_PROFILES["business_hours"].multipliers
    assert len(m) == 24
    assert max(m) == 1.0
    assert m[12] > m[2] * 3  # midday strongly above night trough
    assert min(m) < 0.3


def test_evening_curve_peaks_late():
    m = TIME_PROFILES["evening"].multipliers
    assert max(m) == 0.8
    assert m[20] > m[8] + 0.3  # evening peak well above morning trough


def test_all_profiles_have_24_multipliers_in_range():
    for tp in TIME_PROFILES.values():
        assert len(tp.multipliers) == 24
        assert all(0.0 <= v <= 1.0 for v in tp.multipliers)


def test_cluster_demand_documented_assumption_math():
    curve = TIME_PROFILES["business_hours"]
    out = cluster_demand(curve, {"A": 4}, {"A": 10})
    peak = MBPS_PER_POI_PEAK * 4 + MBPS_PER_POP_CELL * 10
    # peak hour multiplier is 1.0 → cluster peak equals the documented sum
    assert out["A"][12] == pytest.approx(peak, abs=1e-3)
    assert out["A"][2] == pytest.approx(peak * curve.multipliers[2], abs=1e-3)


def test_demand_by_hour_totals_match_clusters():
    sites = [
        DemandSite(id="p1", lat=-25.3, lon=-57.6, kind="tech",
                   weight_mbps=MBPS_PER_POI_PEAK, poi_class="tech", cluster="A"),
        DemandSite(id="p2", lat=-25.3, lon=-57.6, kind="population_cell",
                   weight_mbps=MBPS_PER_POP_CELL, cluster="B"),
    ]
    out = demand_by_hour("tech_ecosystem_connectivity", "business_hours",
                         sites=sites)
    assert set(out["clusters"]) == {"A", "B"}
    for h in range(24):
        total = sum(c[h] for c in out["clusters"].values())
        assert out["total_by_hour"][h] == pytest.approx(total)


def test_tourism_season_multiplies_tourism_sites():
    sites = [
        DemandSite(id="t1", lat=-25.3, lon=-57.6, kind="hotel",
                   weight_mbps=MBPS_PER_POI_PEAK, poi_class="hotel",
                   tourism=True, cluster="A"),
        DemandSite(id="o1", lat=-25.3, lon=-57.6, kind="office",
                   weight_mbps=MBPS_PER_POI_PEAK, poi_class="office",
                   cluster="A"),
    ]
    base = demand_by_hour("balanced_universal", "weekend", sites=sites)
    season = demand_by_hour("balanced_universal", "tourism_season", sites=sites)
    # cluster A holds 1 tourism + 1 non-tourism POI:
    # peak = 0.5 * (1.5 + 1) = 1.25, scaled by the tourism curve multiplier
    mult = TIME_PROFILES["tourism_season"].multipliers[10]
    assert season["clusters"]["A"][10] == pytest.approx(1.25 * mult, abs=1e-3)
    assert base["clusters"]["A"][10] < season["clusters"]["A"][10]


def test_basis_fallback_uniform_when_no_data(isolated_config, monkeypatch):
    # no tech file, no population raster under the isolated tmp config
    sites, basis = build_demand_sites()
    assert basis == "uniform"
    assert sites, "uniform fallback must still yield labeled nominal sites"


def test_basis_fallback_tech_ecosystem_file(isolated_config):
    path = isolated_config / "processed" / "tech_ecosystem.geojsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        for i in range(5):
            fh.write(json.dumps({
                "geometry": {"type": "Point",
                             "coordinates": [-57.6 + i * 0.001, -25.3]},
                "properties": {"class": "tech"},
            }) + "\n")
    points, exists = load_tech_places()
    assert exists and len(points) == 5
    sites, basis = build_demand_sites()
    assert basis == "tech_ecosystem"
    assert sum(1 for s in sites if s.kind == "tech") == 5


def test_basis_fallback_population_raster(isolated_config, monkeypatch):
    class FakePop:
        # bbox covering the synthetic candidate area
        class _B:
            left, bottom, right, top = -57.63, -25.32, -57.60, -25.29
        _bounds = _B()

        def sample(self, lat, lon):
            return 100.0 if lat < -25.305 else 0.0

    monkeypatch.setattr(geo_readers, "get_population", lambda: FakePop())
    sites, basis = build_demand_sites()
    assert basis == "population"
    assert all(s.kind == "population_cell" for s in sites)
    assert all(s.weight_mbps == MBPS_PER_POP_CELL for s in sites)


def test_missing_tech_file_is_honest_zero(isolated_config):
    points, exists = load_tech_places()
    assert points == [] and exists is False
