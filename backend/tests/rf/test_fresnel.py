import pytest

from rf_engine.fresnel import fresnel_radius_m, max_fresnel_radius_m, wavelength_m
from rf_engine.profile import PathSample, build_profile
from rf_engine.fresnel import fresnel_clearance_report


def test_wavelength_58ghz():
    assert wavelength_m(5.8e9) == pytest.approx(0.0517, rel=1e-3)


def test_fresnel_radius_symmetric_58ghz_500m():
    r1 = fresnel_radius_m(5.8e9, 500.0, 500.0)
    assert r1 == pytest.approx(3.596, rel=1e-3)


def test_max_fresnel_at_midpoint():
    total = 1000.0
    assert max_fresnel_radius_m(5.8e9, total) == pytest.approx(
        fresnel_radius_m(5.8e9, total / 2, total / 2)
    )
    # radius shrinks toward endpoints
    assert fresnel_radius_m(5.8e9, 10.0, 990.0) < max_fresnel_radius_m(5.8e9, total)


def test_report_60pct_pass_and_fail():
    f = 5.8e9
    total = 1000.0
    n = 101
    flat = [0.0] * n
    profile = [
        PathSample(distance_m=i * 10.0, lat=0.0, lon=0.0, ground_elev_m=flat[i])
        for i in range(n)
    ]
    rows = fresnel_clearance_report(profile, f, 5.0, 5.0, k_factor=1.0)
    mid = rows[50]
    required = fresnel_radius_m(f, 500.0, 500.0)
    assert mid.required_radius_m == pytest.approx(required)
    # antennas 5 m up, flat ground: clearance = 5 m minus k=1 bulge at midpoint
    from rf_engine.geometry import earth_bulge_m

    bulge = earth_bulge_m(500.0, 500.0, 1.0)
    assert mid.passes_60pct is True
    assert mid.fraction == pytest.approx((5.0 - bulge) / required)

    low = fresnel_clearance_report(profile, f, 2.0, 2.0, k_factor=1.0)
    assert low[50].passes_60pct is False


def test_report_missing_data_is_not_clear():
    profile = [
        PathSample(distance_m=0.0, lat=0.0, lon=0.0, ground_elev_m=0.0),
        PathSample(distance_m=500.0, lat=0.0, lon=0.0, ground_elev_m=None),
        PathSample(distance_m=1000.0, lat=0.0, lon=0.0, ground_elev_m=0.0),
    ]
    rows = fresnel_clearance_report(profile, 5.8e9, 10.0, 10.0)
    assert rows[1].passes_60pct is False
    assert rows[1].available_clearance_m != rows[1].available_clearance_m  # NaN
