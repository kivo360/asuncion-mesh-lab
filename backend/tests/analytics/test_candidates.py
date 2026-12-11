"""Synthetic-fixture tests for candidate discovery. No file IO, no real data."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from asuncion_mesh.candidates import (
    Candidate,
    CandidateCache,
    CandidateParams,
    RfHelpers,
    build_candidate_graph,
    select_rooftop_candidates,
    with_candidates_cache,
)


def synthetic_buildings(n=120, seed=3):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        lat = -25.28 + rng.uniform(-0.01, 0.01)
        lon = -57.63 + rng.uniform(-0.01, 0.01)
        out.append({
            "id": f"b{i}", "lat": float(lat), "lon": float(lon),
            "height_m": float(rng.uniform(4, 24)),
            "height_method": "floors_estimate", "height_confidence": "medium",
            "area_m2": float(rng.uniform(60, 400)), "class": "residential",
        })
    return out


def flat_dem(lat, lon):
    return 50.0


def tiny_buildings():
    return synthetic_buildings(12, seed=5)


class StubRf(RfHelpers):
    """Synthetic RF stub: clean LOS, FSPL-only budget — matches RfHelpers
    adapter contract; NOT real rf_engine values."""

    def geodesic_distance_m(self, lat1, lon1, lat2, lon2):
        return math.hypot((lat2 - lat1) * 111320.0,
                          (lon2 - lon1) * 111320.0 * math.cos(math.radians(lat1)))

    def build_profile(self, lat1, lon1, lat2, lon2, dem_sampler):
        return {"flat": True}

    def terrain_line_of_sight(self, profile):
        return True

    def fresnel_radius_m(self, distance_m, freq_mhz):
        return 5.0

    def fspl_db(self, distance_m, freq_mhz):
        return 32.44 + 20 * math.log10(freq_mhz) + 20 * math.log10(distance_m / 1000.0)

    def noise_floor_dbm(self, bandwidth_mhz, noise_figure_db):
        return -174 + 10 * math.log10(bandwidth_mhz * 1e6) + noise_figure_db

    def link_budget(self, d, freq, tx_power, tx_gain, rx_gain, nf):
        rssi = tx_power + tx_gain + rx_gain - self.fspl_db(d, freq)
        snr = rssi - nf
        return SimpleNamespace(rssi_dbm=rssi, snr_db=snr, margin_db=snr - (-70.0),
                               passes=snr - (-70.0) >= 0)

    def capacity_from_snr(self, snr_db):
        return min(433.0, max(6.5, snr_db * 5.0))


PARAMS = CandidateParams(max_candidates=50, grid_bin_meters=500, min_spacing_m=200,
                         max_link_distance_m=2500, min_link_margin_db=10)


def test_grid_binning_respects_max_candidates():
    cands = select_rooftop_candidates(iter(synthetic_buildings(300)), flat_dem,
                                      CandidateParams(max_candidates=30,
                                                      min_roof_height_m=5))
    assert len(cands) <= 30
    assert all(isinstance(c, Candidate) and c.hypothetical for c in cands)


def test_min_spacing_enforced():
    cands = select_rooftop_candidates(iter(synthetic_buildings(300)), flat_dem,
                                      CandidateParams(max_candidates=200,
                                                      min_roof_height_m=5,
                                                      min_spacing_m=300))
    for i, a in enumerate(cands):
        for b in cands[i + 1:]:
            d = math.hypot((a.lat - b.lat) * 111320.0,
                           (a.lon - b.lon) * 111320.0 * math.cos(math.radians(a.lat)))
            assert d >= 300.0 - 1e-6, f"candidates {a.id},{b.id} too close: {d:.1f} m"


def test_ground_fallback_when_rooftops_sparse():
    # a handful of short buildings → rooftop pool tiny → ground grid added
    few = synthetic_buildings(4, seed=1)
    for b in few:
        b["height_m"] = 3.0
    cands = select_rooftop_candidates(
        iter(few), flat_dem,
        CandidateParams(max_candidates=40, min_roof_height_m=6, grid_bin_meters=400,
                        min_spacing_m=300))
    ground = [c for c in cands if c.attrs.get("kind") == "ground_fallback"]
    assert len(ground) >= 3
    assert all(c.roof_height_m == 0.0 for c in ground)


def test_kdtree_edge_count_below_all_pairs():
    cands = select_rooftop_candidates(iter(synthetic_buildings(200)), flat_dem,
                                      CandidateParams(max_candidates=200,
                                                      min_roof_height_m=5,
                                                      min_spacing_m=20))
    graph = build_candidate_graph(cands, StubRf(), PARAMS)
    n = len(cands)
    all_pairs = n * (n - 1) // 2
    assert graph["pairs_evaluated"] < all_pairs
    assert all(e.passes for e in graph["edges"])


def test_edge_fields_and_latency_formula():
    cands = select_rooftop_candidates(iter(tiny_buildings()), flat_dem, PARAMS)
    graph = build_candidate_graph(cands, StubRf(), PARAMS)
    for e in graph["edges"]:
        assert e.latency_ms_est == pytest.approx(e.distance_m / 200000.0 * 1000.0 + 2.0)
        assert e.failure_prob >= 0.01
        assert e.capacity_mbps_est > 0
        assert e.required_mount_boost_m == 0.0  # stub LOS always clear


def test_cache_hit_returns_identical_result():
    buildings = synthetic_buildings(150)
    store: dict = {}
    cache = CandidateCache(store, CandidateCache.aoi_hash(buildings))
    p = CandidateParams(max_candidates=40, min_roof_height_m=5)
    first = with_candidates_cache(iter(buildings), flat_dem, p, cache)
    assert len(store) == 1
    second = with_candidates_cache(iter(buildings), flat_dem, p, cache)
    assert first == second
    assert len(store) == 1  # still one entry — cache hit, no rebuild


def test_building_confidence_key_contract():
    """Regression: assignment building dicts carry `confidence` (ADR-004
    ingest writes height_confidence) — both keys must score, never default
    to low silently."""
    from asuncion_mesh.candidates import score_candidate
    base = {"lat": 0, "lon": 0, "height_m": 10.0, "area_m2": 100.0, "class": "commercial"}
    b_assignment = {**base, "confidence": "high"}
    b_ingest = {**base, "height_confidence": "high"}
    assert score_candidate(b_assignment, 50.0, [60.0], [100.0]) == \
        score_candidate(b_ingest, 50.0, [60.0], [100.0])
    b_low = {**base, "confidence": "low"}
    assert score_candidate(b_assignment, 50.0, [60.0], [100.0]) > \
        score_candidate(b_low, 50.0, [60.0], [100.0])
