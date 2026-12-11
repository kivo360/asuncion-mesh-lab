import math

import pytest

from rf_engine.geometry import (
    angular_difference_deg,
    bearing_deg,
    combined_horizon_m,
    geodesic_distance_m,
    horizon_distance_m,
    lerp_points,
    point_at_distance_bearing,
)

ASUNCION = (-25.2847, -57.6304)


def test_haversine_one_degree_north():
    north = (ASUNCION[0] + 1.0, ASUNCION[1])
    d = geodesic_distance_m(ASUNCION, north)
    # mean-Earth 1 deg latitude = R * pi/180 = 111194.9 m
    assert abs(d - 111194.9) < 500.0


def test_haversine_known_city_pair_symmetry():
    a = (-25.28, -57.63)
    b = (-25.31, -57.60)
    assert geodesic_distance_m(a, b) == pytest.approx(geodesic_distance_m(b, a))
    assert geodesic_distance_m(a, a) == 0.0


def test_bearing_due_north_east_south_west():
    assert bearing_deg(ASUNCION, (ASUNCION[0] + 1, ASUNCION[1])) == pytest.approx(0.0, abs=1e-6)
    assert bearing_deg(ASUNCION, (ASUNCION[0], ASUNCION[1] + 1)) == pytest.approx(90.0, abs=0.5)
    assert bearing_deg(ASUNCION, (ASUNCION[0] - 1, ASUNCION[1])) == pytest.approx(180.0, abs=1e-6)
    assert bearing_deg(ASUNCION, (ASUNCION[0], ASUNCION[1] - 1)) == pytest.approx(270.0, abs=0.5)


def test_lerp_points_midpoint():
    a = (-25.0, -57.0)
    b = (-25.2, -57.4)
    mid = lerp_points(a, b, 0.5)
    assert mid == pytest.approx((-25.1, -57.2))


def test_horizon_distance_100m_k43():
    d = horizon_distance_m(100.0, 4.0 / 3.0)
    # sqrt(2 * (4/3) * 6371000 * 100) = 41243 m
    assert d == pytest.approx(math.sqrt(2 * 4 / 3 * 6371000 * 100), rel=1e-9)


def test_horizon_distance_100m_k1_geometric():
    # ~35.7 km is the k=1 geometric-horizon figure for 100 m
    assert horizon_distance_m(100.0, 1.0) == pytest.approx(35696.0, rel=1e-3)


def test_combined_horizon_additive():
    h1, h2, k = 30.0, 45.0, 1.333
    assert combined_horizon_m(h1, h2, k) == pytest.approx(
        horizon_distance_m(h1, k) + horizon_distance_m(h2, k)
    )


def test_point_at_distance_bearing_roundtrip():
    target = point_at_distance_bearing(ASUNCION, 10000.0, 45.0)
    d = geodesic_distance_m(ASUNCION, target)
    assert d == pytest.approx(10000.0, rel=1e-6)
    assert bearing_deg(ASUNCION, target) == pytest.approx(45.0, abs=1e-6)


def test_angular_difference():
    assert angular_difference_deg(10.0, 350.0) == pytest.approx(-20.0)
    assert angular_difference_deg(350.0, 10.0) == pytest.approx(20.0)
