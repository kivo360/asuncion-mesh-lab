import math

import pytest

from rf_engine.diffraction import (
    building_diffraction_loss,
    deygout_loss_db,
    knife_edge_loss_db,
    nu_knife_edge,
    single_edge_loss,
)
from rf_engine.profile import PathSample


def test_j_of_v_reference_values():
    # ITU-R P.526 J(v): J(0)=6.02, J(1)=13.92
    assert knife_edge_loss_db(0.0) == pytest.approx(6.02, abs=0.05)
    assert knife_edge_loss_db(1.0) == pytest.approx(13.92, abs=0.05)
    assert knife_edge_loss_db(-0.8) == 0.0
    assert knife_edge_loss_db(-1.0) == 0.0
    assert knife_edge_loss_db(2.0) > knife_edge_loss_db(1.0)


def test_nu_formula():
    lam = 299792458.0 / 5.8e9
    nu = nu_knife_edge(5.8e9, 500.0, 500.0, 1.0)
    expected = 1.0 * math.sqrt(2 * 1000.0 / (lam * 500.0 * 500.0))
    assert nu == pytest.approx(expected, rel=1e-12)


def _profile_with_peak(n=101, total=1000.0, peak_height=20.0, peak_frac=0.5):
    samples = [
        PathSample(distance_m=i * total / (n - 1), lat=0.0, lon=0.0, ground_elev_m=0.0)
        for i in range(n)
    ]
    idx = int(peak_frac * (n - 1))
    samples[idx] = PathSample(
        distance_m=samples[idx].distance_m,
        lat=0.0,
        lon=0.0,
        ground_elev_m=peak_height,
    )
    return samples, idx


def test_single_edge_loss_positive_and_ordering():
    profile, idx = _profile_with_peak()
    low = single_edge_loss(5.8e9, profile, idx, 2.0, 2.0)
    high = single_edge_loss(5.8e9, profile, idx, 40.0, 40.0)
    assert low.loss_db > high.loss_db >= 0.0
    assert low.nu > 0.0


def test_deygout_at_least_single_edge():
    profile, idx = _profile_with_peak()
    single = single_edge_loss(5.8e9, profile, idx, 2.0, 2.0).loss_db
    total = deygout_loss_db(5.8e9, profile, (idx,), 2.0, 2.0)
    assert total == pytest.approx(single, rel=1e-9)


def test_deygout_two_edges_dominant():
    profile = [
        PathSample(distance_m=i * 10.0, lat=0.0, lon=0.0, ground_elev_m=0.0)
        for i in range(101)
    ]
    for i, h in ((30, 15.0), (70, 25.0)):
        profile[i] = PathSample(
            distance_m=profile[i].distance_m, lat=0.0, lon=0.0, ground_elev_m=h
        )
    total = deygout_loss_db(5.8e9, profile, (30, 70), 2.0, 2.0)
    e30 = single_edge_loss(5.8e9, profile, 30, 2.0, 2.0).loss_db
    e70 = single_edge_loss(5.8e9, profile, 70, 2.0, 2.0).loss_db
    assert total >= max(e30, e70)


def test_building_diffraction_tallest_roof_as_edge():
    n = 101
    samples = [
        PathSample(distance_m=i * 10.0, lat=0.0, lon=0.0, ground_elev_m=0.0)
        for i in range(n)
    ]
    samples[40] = PathSample(
        distance_m=400.0, lat=0.0, lon=0.0, ground_elev_m=0.0,
        object_height_m=8.0, is_building=True, building_id="b1",
    )
    samples[60] = PathSample(
        distance_m=600.0, lat=0.0, lon=0.0, ground_elev_m=0.0,
        object_height_m=25.0, is_building=True, building_id="b2",
    )
    loss = building_diffraction_loss(5.8e9, samples, 2.0, 2.0)
    assert loss > 0.0
    no_building = building_diffraction_loss(5.8e9, samples[:40], 2.0, 2.0)
    assert no_building == 0.0
