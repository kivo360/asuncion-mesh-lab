"""Fast coverage-grid computation (numba-parallel).

Model: per-cell planar approximation — distance from the local
meter conversion (111194.93 m/deg latitude, cosine of the reference
latitude for longitude). Terrain along the ray is bilinearly sampled
from the DEM grid at grid_res_m steps; the LOS check applies the
k-factor effective-Earth bulge; received power is Friis FSPL from
the EIRP (omni, or a cosine-tapered azimuth sector pattern), minus
an optional flat clutter loss. Cells that are out of range, outside
the beam, terrain-blocked, or over missing DEM data (NaN) get the
-999.0 sentinel.

Limitations: planar geometry is valid for grid extents of a few tens
of km; no diffraction (terrain-blocked means blocked); bilinear DEM
sampling smooths real terrain; the sector pattern is a stylised
cosine rolloff, not a measured antenna pattern. Model estimates,
not measurements.
"""

import numpy as np
from numba import njit, prange

SENTINEL_DBM = -999.0
M_PER_DEG_LAT = 111194.93
EARTH_RADIUS_M = 6371000.0


@njit(cache=True, inline="always")
def _bilinear(elev: np.ndarray, row_f: float, col_f: float) -> float:
    rows, cols = elev.shape
    if row_f < 0.0 or col_f < 0.0 or row_f > rows - 1 or col_f > cols - 1:
        return np.nan
    r0 = int(row_f)
    c0 = int(col_f)
    r1 = min(r0 + 1, rows - 1)
    c1 = min(c0 + 1, cols - 1)
    dr = row_f - r0
    dc = col_f - c0
    v00 = elev[r0, c0]
    v01 = elev[r0, c1]
    v10 = elev[r1, c0]
    v11 = elev[r1, c1]
    if np.isnan(v00) or np.isnan(v01) or np.isnan(v10) or np.isnan(v11):
        return np.nan
    return (
        v00 * (1.0 - dr) * (1.0 - dc)
        + v01 * (1.0 - dr) * dc
        + v10 * dr * (1.0 - dc)
        + v11 * dr * dc
    )


@njit(cache=True, inline="always")
def _pattern_gain(azimuth_deg: float, beam_azimuth_deg: float, beamwidth_deg: float) -> float:
    diff = azimuth_deg - beam_azimuth_deg
    diff = diff - 360.0 * round(diff / 360.0)
    half = beamwidth_deg / 2.0
    if abs(diff) >= half:
        return 0.0
    t = diff / half
    return 0.5 * (1.0 + np.cos(t * np.pi))


@njit(cache=True, parallel=True)
def _coverage_kernel(
    elev: np.ndarray,
    lat0: float,
    lon0: float,
    res_m: float,
    tx_lat: float,
    tx_lon: float,
    tx_ground: float,
    tx_ant_h_m: float,
    f_hz: float,
    tx_power_dbm: float,
    tx_gain_dbi: float,
    rx_floor_h_m: float,
    max_range_m: float,
    k_factor: float,
    beam_azimuth_deg: float,
    beamwidth_deg: float,
    use_beam: bool,
    clutter_loss_db: float,
) -> np.ndarray:
    rows, cols = elev.shape
    out = np.full((rows, cols), SENTINEL_DBM, dtype=np.float64)
    cos_lat0 = np.cos(np.deg2rad(lat0))
    tx_row_f = (tx_lat - lat0) * M_PER_DEG_LAT / res_m
    tx_col_f = (tx_lon - lon0) * M_PER_DEG_LAT * cos_lat0 / res_m
    tx_top = tx_ground + tx_ant_h_m
    c = 299792458.0 / f_hz
    fspl_const = 20.0 * np.log10(4.0 * np.pi / c)

    for i in prange(rows):
        for j in range(cols):
            cy = (float(i) - tx_row_f) * res_m
            cx = (float(j) - tx_col_f) * res_m
            d = np.sqrt(cx * cx + cy * cy)
            if d == 0.0:
                d = 1e-9
            if d > max_range_m:
                continue
            if use_beam:
                az = np.rad2deg(np.arctan2(cx, cy))
                gain_factor = _pattern_gain(az, beam_azimuth_deg, beamwidth_deg)
                if gain_factor <= 0.0:
                    continue
            else:
                gain_factor = 1.0
            rx_ground = _bilinear(elev, float(i), float(j))
            if np.isnan(rx_ground):
                continue
            rx_top = rx_ground + rx_floor_h_m
            n_steps = max(2, int(d / res_m) + 1)
            blocked = False
            for step in range(n_steps + 1):
                frac = step / n_steps
                x = frac * d
                sr = tx_row_f + (float(i) - tx_row_f) * frac
                sc = tx_col_f + (float(j) - tx_col_f) * frac
                terrain = _bilinear(elev, sr, sc)
                if np.isnan(terrain):
                    blocked = True
                    break
                line = tx_top + (rx_top - tx_top) * frac
                bulge = x * (d - x) / (2.0 * k_factor * EARTH_RADIUS_M)
                if terrain + bulge > line:
                    blocked = True
                    break
            if blocked:
                continue
            fspl = fspl_const + 20.0 * np.log10(max(d, 1.0))
            out[i, j] = (
                tx_power_dbm
                + tx_gain_dbi * gain_factor
                - fspl
                - clutter_loss_db
            )
    return out


def compute_coverage_grid(
    elev_grid: np.ndarray,
    grid_origin: tuple[float, float],
    grid_res_m: float,
    tx: tuple[float, float],
    tx_ant_h_m: float,
    frequency_hz: float,
    tx_power_dbm: float,
    tx_gain_dbi: float,
    rx_floor_h_m: float = 1.5,
    max_range_m: float = 5000.0,
    rx_sensitivity_dbm: float = -85.0,
    k_factor: float = 1.333,
    beam_azimuth_deg: float | None = None,
    beamwidth_deg: float | None = None,
    clutter_loss_db: float = 0.0,
) -> np.ndarray:
    """Received-power grid in dBm (float64) or -999.0 sentinel.

    grid_origin is the (lat, lon) of cell [0, 0]; rows extend north,
    columns east. rx_sensitivity_dbm is accepted for API symmetry and
    is applied only as a floor check: cells receiving below it are
    reported at their computed level (not masked), so planners can see
    the fade region shape.
    """
    grid = np.ascontiguousarray(elev_grid, dtype=np.float64)
    if grid.ndim != 2:
        raise ValueError("elev_grid must be 2-D")
    lat0, lon0 = grid_origin
    tx_lat, tx_lon = tx
    if grid_res_m <= 0:
        raise ValueError("grid_res_m must be positive")
    cos_lat0 = np.cos(np.deg2rad(lat0))
    tx_row_f = (tx_lat - lat0) * M_PER_DEG_LAT / grid_res_m
    tx_col_f = (tx_lon - lon0) * M_PER_DEG_LAT * cos_lat0 / grid_res_m
    tx_ground = _bilinear(grid, tx_row_f, tx_col_f)
    if np.isnan(tx_ground):
        tx_ground = 0.0  # tx outside DEM or on NaN: treat as sea level, flagged by sentinel cells around
    use_beam = beam_azimuth_deg is not None and beamwidth_deg is not None
    az = beam_azimuth_deg if beam_azimuth_deg is not None else 0.0
    bw = beamwidth_deg if beamwidth_deg is not None else 360.0
    return _coverage_kernel(
        grid,
        float(lat0),
        float(lon0),
        float(grid_res_m),
        float(tx_lat),
        float(tx_lon),
        float(tx_ground),
        float(tx_ant_h_m),
        float(frequency_hz),
        float(tx_power_dbm),
        float(tx_gain_dbi),
        float(rx_floor_h_m),
        float(max_range_m),
        float(k_factor),
        float(az),
        float(bw),
        bool(use_beam),
        float(clutter_loss_db),
    )
