import time

import numpy as np
import pytest

from rf_engine.coverage import SENTINEL_DBM, compute_coverage_grid


def _hill_dem_with_ridge(n=20, res=50.0):
    """Synthetic DEM: central hilltop, a carved high ridge south-east of it."""
    grid = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            r2 = (i - 10) ** 2 + (j - 10) ** 2
            grid[i, j] = 80.0 * np.exp(-r2 / 40.0)
    # ridge across rows 15-16, tall enough to block from the hilltop
    grid[15:17, :] += 120.0
    return grid


def test_hilltop_tx_ridge_blocks_beyond():
    grid = _hill_dem_with_ridge()
    lat0, lon0 = -25.3, -57.6
    res = 50.0
    m_per_deg_lon = 111194.93 * np.cos(np.deg2rad(lat0))
    tx = (lat0 + 10 * res / 111194.93, lon0 + 10 * res / m_per_deg_lon)
    out = compute_coverage_grid(
        elev_grid=grid,
        grid_origin=(lat0, lon0),
        grid_res_m=res,
        tx=tx,
        tx_ant_h_m=10.0,
        frequency_hz=5.8e9,
        tx_power_dbm=20.0,
        tx_gain_dbi=20.0,
        rx_floor_h_m=1.5,
        max_range_m=1200.0,
        rx_sensitivity_dbm=-85.0,
    )
    # near cells (hill top itself) must be finite
    assert out[10, 10] > SENTINEL_DBM + 1
    assert np.isfinite(out[9, 10]) or out[9, 10] == SENTINEL_DBM
    # cells beyond the ridge (rows 18-19, near columns) get blocked sentinel
    assert (out[18:20, 8:13] == SENTINEL_DBM).all()
    # and somewhere cells within 900m unobstructed must have real dBm values
    assert (out[11:14, 8:13] > SENTINEL_DBM + 1).any()


def test_determinism():
    grid = _hill_dem_with_ridge()
    lat0, lon0 = -25.3, -57.6
    m_per_deg_lon = 111194.93 * np.cos(np.deg2rad(lat0))
    tx = (lat0 + 500.0 / 111194.93, lon0 + 500.0 / m_per_deg_lon)
    kwargs = {
        "elev_grid": grid,
        "grid_origin": (lat0, lon0),
        "grid_res_m": 50.0,
        "tx": tx,
        "tx_ant_h_m": 10.0,
        "frequency_hz": 5.8e9,
        "tx_power_dbm": 20.0,
        "tx_gain_dbi": 20.0,
        "max_range_m": 1200.0,
    }
    a = compute_coverage_grid(**kwargs)
    b = compute_coverage_grid(**kwargs)
    assert np.array_equal(a, b)


def test_nan_dem_gives_sentinel():
    grid = np.zeros((10, 10))
    grid[5, :] = np.nan
    out = compute_coverage_grid(
        grid,
        (-25.3, -57.6),
        100.0,
        (-25.3, -57.6),
        2.0,
        5.8e9,
        20.0,
        20.0,
        max_range_m=1500.0,
    )
    assert (out[5:, :] == SENTINEL_DBM).all()
    assert (out[:3, 0] > SENTINEL_DBM).all()


def test_beam_sector_masks_off_axis():
    grid = np.zeros((10, 10))
    omni = compute_coverage_grid(
        grid, (-25.3, -57.6), 100.0, (-25.3, -57.6), 2.0, 5.8e9, 20.0, 20.0, max_range_m=1500.0
    )
    beam = compute_coverage_grid(
        grid,
        (-25.3, -57.6),
        100.0,
        (-25.3, -57.6),
        2.0,
        5.8e9,
        20.0,
        20.0,
        max_range_m=1500.0,
        beam_azimuth_deg=0.0,
        beamwidth_deg=30.0,
    )
    # rows extend north; tx at cell (0,0): azimuth 0 is due north (col 0),
    # azimuth 90 is due east (row 0)
    assert beam[9, 0] == pytest.approx(omni[9, 0])
    assert beam[0, 9] == SENTINEL_DBM


def test_200x200_runs_fast():
    rng = np.random.default_rng(42)
    grid = rng.uniform(0.0, 50.0, size=(200, 200))
    start = time.perf_counter()
    out = compute_coverage_grid(
        grid,
        (-25.3, -57.6),
        25.0,
        (-25.3, -57.6),
        15.0,
        5.8e9,
        25.0,
        18.0,
        max_range_m=3000.0,
    )
    elapsed = time.perf_counter() - start
    assert out.shape == (200, 200)
    assert elapsed < 10.0, f"coverage grid too slow: {elapsed:.1f}s"


def test_tx_interior_symmetric_cells_equal_power():
    """Regression: distance/azimuth must be tx-relative, not grid-corner-relative.

    An interior tx must see equal received power at equal geometric
    distance in any direction (flat DEM, omni antenna).
    """
    grid = np.zeros((11, 11))  # 100 m cells -> tx at cell (5, 5) center
    lat0, lon0 = -25.3, -57.6
    m_lat = 111194.93
    m_lon = m_lat * np.cos(np.deg2rad(lat0))
    tx = (lat0 + 5 * 100.0 / m_lat, lon0 + 5 * 100.0 / m_lon)
    out = compute_coverage_grid(
        grid,
        (lat0, lon0),
        100.0,
        tx,
        2.0,
        5.8e9,
        20.0,
        20.0,
        rx_floor_h_m=2.0,
        max_range_m=500.0,
    )
    # two cells 200 m away from the tx in different directions
    east = out[5, 7]
    north = out[3, 5]
    assert east > SENTINEL_DBM + 1
    assert north == pytest.approx(east, abs=0.01)
    # corner cell is ~707 m from the tx -> beyond max_range, sentinel
    assert out[0, 0] == SENTINEL_DBM
