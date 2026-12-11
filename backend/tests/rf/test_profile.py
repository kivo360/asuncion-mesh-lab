import pytest

from rf_engine.profile import (
    PathSample,
    build_profile,
    building_line_of_sight,
    suggest_mount_heights,
    terrain_line_of_sight,
)


def flat_profile(n=101, total=1000.0, elev=0.0):
    return [
        PathSample(distance_m=i * total / (n - 1), lat=0.0, lon=0.0, ground_elev_m=elev)
        for i in range(n)
    ]


def profile_with_wall(n=101, total=1000.0, wall_height=10.0):
    samples = flat_profile(n, total)
    mid = n // 2
    samples[mid] = PathSample(
        distance_m=samples[mid].distance_m,
        lat=0.0,
        lon=0.0,
        ground_elev_m=0.0,
        object_height_m=wall_height,
        is_building=True,
        building_id="wall-1",
    )
    return samples


def test_flat_profile_clear_los():
    from rf_engine.geometry import earth_bulge_m

    profile = flat_profile()
    result = terrain_line_of_sight(profile, 2.0, 2.0, k_factor=1.333)
    assert result.clear is True
    expected = 2.0 - earth_bulge_m(500.0, 500.0, 4.0 / 3.0)
    assert result.min_clearance_m == pytest.approx(expected, rel=1e-3)
    assert result.blocked_by is None
    assert result.missing_samples == 0


def test_wall_blocks_low_antennas():
    profile = profile_with_wall()
    los = building_line_of_sight(profile, 2.0, 2.0, k_factor=1.333)
    assert los.clear is False
    assert los.blocked_by == "wall-1"
    assert los.min_clearance_m < 0.0
    # terrain-only LOS stays clear: the obstacle is a building, not terrain
    assert terrain_line_of_sight(profile, 2.0, 2.0).clear is True


def test_wall_cleared_by_taller_masts():
    profile = profile_with_wall(wall_height=10.0)
    los = building_line_of_sight(profile, 12.0, 12.0, k_factor=1.333)
    assert los.clear is True


def test_k_factor_curvature_two_30m_masts_40km():
    # flat sea, 40 km, 30 m masts: k=1.0 -> blocked, k=4/3 -> clear (borderline)
    n = 201
    total = 40_000.0
    profile = flat_profile(n=n, total=total)
    blocked = terrain_line_of_sight(profile, 30.0, 30.0, k_factor=1.0)
    clear = terrain_line_of_sight(profile, 30.0, 30.0, k_factor=4.0 / 3.0)
    assert blocked.clear is False
    assert blocked.min_clearance_m == pytest.approx(30.0 - total**2 / (8.0 * 6371000.0), rel=1e-3)
    assert clear.clear is True
    assert clear.min_clearance_m == pytest.approx(
        30.0 - total**2 / (8.0 * (4.0 / 3.0) * 6371000.0), rel=1e-3
    )
    assert 0.0 < clear.min_clearance_m < 10.0  # genuinely borderline


def test_missing_data_reported_not_zeroed():
    samples = flat_profile(n=11, total=100.0)
    samples[5] = PathSample(distance_m=50.0, lat=0.0, lon=0.0, ground_elev_m=None)
    result = terrain_line_of_sight(samples, 2.0, 2.0)
    assert result.missing_samples == 1
    assert result.clear is True


def _sampler_flat(lat, lon):
    return 0.0


def test_build_profile_validates_endpoints():
    with pytest.raises(ValueError):
        build_profile((0.0, 0.0, 10.0), (0.01, 0.01, None), _sampler_flat)


def test_build_profile_samples_match_sampler():
    sampler = _sampler_flat
    def sampler42(lat, lon):
        return 42.5

    profile = build_profile((-25.0, -57.0, 1.0), (-25.05, -57.0, 2.0), sampler42, n_samples=5)
    assert len(profile) == 5
    assert profile[2].ground_elev_m == 42.5
    assert profile[0].ground_elev_m == 1.0
    assert profile[-1].ground_elev_m == 2.0


def test_suggest_mount_heights_clears_wall():
    profile = profile_with_wall(n=41, total=200.0, wall_height=5.0)
    pairs = suggest_mount_heights(profile, 5.8e9)
    assert pairs, "no mount height clears a 5 m wall within 1-6 m over 200 m"
    for h_a, h_b in pairs:
        assert building_line_of_sight(profile, h_a, h_b).clear is True
