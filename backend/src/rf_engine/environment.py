"""Environmental propagation impairments: rain, gases, vegetation, clutter.

- Rain (ITU-R P.838-3): gamma_R = k * R^alpha with k, alpha from the
  P.838-3 Gaussian-sum coefficient equations in log10(f), valid
  1–1000 GHz, for horizontal/vertical linear polarization (tau = 0/90).
  Implemented exactly per the P.838-3 coefficient equations; behaviour
  verified by tests (monotonicity, H-vs-V ordering) rather than by
  absolute constants. Below ~6 GHz rain attenuation is negligible
  (<~0.5 dB/km even at 100 mm/h) — the model reflects this.
- Gaseous (ITU-R P.676-13, simplified): DEVIATION NOTICE — this is NOT
  the Annex-1 line-by-line method nor the full Annex-2 slant-path
  algorithm. A documented simple fit is used: reference specific
  attenuations for the standard atmosphere (101.3 kPa, 15 °C,
  7.5 g/m³) at 1–40 GHz, log-linearly interpolated, with first-order
  linear scaling in pressure (dry term) and water-vapour density (wet
  term). Expect errors of order ±20–30 % vs. line-by-line in the
  windows; treat as a planning approximation. Dominant features kept:
  water-vapour 22.235 GHz line, rising oxygen towards 60 GHz.
- Vegetation: Weissberger modified exponential model
  L = 0.45 * f_MHz^0.13 * d_m dB, documented valid 230 MHz–95 GHz and
  through-growth depth <= 400 m; outside that, results are extrapolations.
- Clutter: APPROXIMATE empirical excess-loss offsets relative to free
  space based on ITU-R P.1411 urban/suburban ranges; flat per-path
  values, labeled approximate, not a P.1411 implementation.

All values are model estimates, not measurements.
"""

from math import exp, log10

_KH_COEFFS = (
    (-5.33980, -0.10008, 1.13098),
    (-0.35351, 1.26970, 0.45400),
    (-0.23789, 0.86036, 0.15354),
    (-0.94158, 0.64552, 0.16817),
)
_KV_COEFFS = (
    (-3.80595, 0.56934, 0.81061),
    (-3.44965, -0.22911, 0.51059),
    (-0.39902, 0.73042, 0.11899),
    (0.50167, 1.07319, 0.27195),
)
_KH_TAIL = (-0.18961, 0.71147)
_KV_TAIL = (-0.16398, 0.63297)

_AH_COEFFS = (
    (-0.14318, 1.82442, -0.55187),
    (0.29591, 0.77564, 0.19822),
    (0.32177, 0.63773, 0.13164),
    (-5.37610, -0.96230, 1.47828),
    (16.1721, -3.29980, 3.43990),
)
_AV_COEFFS = (
    (-0.07771, 2.33840, -0.76284),
    (0.56727, 0.95545, 0.54039),
    (-0.20238, 1.14520, 0.26809),
    (-48.2991, 0.791669, 0.116226),
    (48.5833, 0.791459, 0.116479),
)
_AH_TAIL = (0.67849, -1.95537)
_AV_TAIL = (-0.053739, 0.83433)

# Approximate reference specific attenuation (dB/km), standard atmosphere
# (101.3 kPa, 15 C, 7.5 g/m3), transcribed from ITU-R P.676-13 Fig. 1 at
# window frequencies; values rounded — the fit is approximate (see module).
_GAS_ANCHORS: tuple[tuple[float, float, float], ...] = (
    # (f_ghz, gamma_oxygen, gamma_water)
    (1.0, 0.0050, 0.00005),
    (2.0, 0.0058, 0.0003),
    (4.0, 0.0068, 0.0012),
    (6.0, 0.0080, 0.0035),
    (8.0, 0.0092, 0.0075),
    (10.0, 0.0105, 0.014),
    (12.0, 0.0125, 0.026),
    (15.0, 0.0170, 0.055),
    (20.0, 0.0240, 0.120),
    (22.235, 0.0250, 0.190),
    (25.0, 0.0300, 0.130),
    (30.0, 0.0400, 0.100),
    (35.0, 0.0500, 0.110),
    (40.0, 0.0620, 0.170),
)

CLUTTER_DENSITY_OFFSETS_DB = {
    "sparse": 10.0,
    "urban": 20.0,
    "dense": 30.0,
}


def _gauss_sum(f_ghz: float, coeffs, tail: tuple[float, float]) -> float:
    lf = log10(f_ghz)
    acc = 0.0
    for a, b, c in coeffs:
        acc += a * exp(-(((lf - b) / c) ** 2))
    return acc + tail[0] * lf + tail[1]


def rain_coefficients(f_ghz: float, polarization: str = "horizontal") -> tuple[float, float]:
    """ITU-R P.838-3 k and alpha (Gaussian-sum coefficient equations)."""
    if not 1.0 <= f_ghz <= 1000.0:
        raise ValueError("P.838-3 coefficient fit is valid for 1–1000 GHz")
    if polarization == "horizontal":
        k = 10.0 ** (_gauss_sum(f_ghz, _KH_COEFFS, _KH_TAIL))
        alpha = _gauss_sum(f_ghz, _AH_COEFFS, _AH_TAIL)
    elif polarization == "vertical":
        k = 10.0 ** (_gauss_sum(f_ghz, _KV_COEFFS, _KV_TAIL))
        alpha = _gauss_sum(f_ghz, _AV_COEFFS, _AV_TAIL)
    else:
        raise ValueError("polarization must be 'horizontal' or 'vertical'")
    return k, alpha


def rain_attenuation_db(
    f_ghz: float,
    distance_km: float,
    rain_rate_mmh: float,
    polarization: str = "horizontal",
) -> float:
    """Path rain attenuation gamma_R = k * R^alpha, times distance."""
    if rain_rate_mmh < 0 or distance_km < 0:
        raise ValueError("rain rate and distance must be non-negative")
    if rain_rate_mmh == 0.0 or distance_km == 0.0:
        return 0.0
    k, alpha = rain_coefficients(f_ghz, polarization)
    return k * (rain_rate_mmh**alpha) * distance_km


def gaseous_attenuation_db_per_km(
    f_ghz: float,
    pressure_kpa: float = 101.3,
    water_vapor_g_m3: float = 7.5,
    t_c: float = 15.0,
) -> float:
    """Simplified gaseous specific attenuation (see module deviation note).

    Temperature enters only as a first-order water-vapour density
    normalisation already captured by the caller-supplied density;
    t_c is accepted for API completeness and logged into the dry-term
    scaling via theta = 288/(273+t_c), per P.676 convention, applied
    weakly (theta^2). Approximate.
    """
    if not 1.0 <= f_ghz <= 40.0:
        raise ValueError("simple gaseous fit is valid for 1–40 GHz")
    anchors = _GAS_ANCHORS
    lf = log10(f_ghz)
    lower = anchors[0]
    upper = anchors[-1]
    for i in range(len(anchors) - 1):
        if anchors[i][0] <= f_ghz <= anchors[i + 1][0]:
            lower, upper = anchors[i], anchors[i + 1]
            break
    span = log10(upper[0]) - log10(lower[0])
    w = (lf - log10(lower[0])) / span if span > 0 else 0.0
    gamma_o = lower[1] + (upper[1] - lower[1]) * w
    gamma_w = lower[2] + (upper[2] - lower[2]) * w
    theta = 288.0 / (273.0 + t_c)
    return (
        gamma_o * (pressure_kpa / 101.3) * theta**2
        + gamma_w * (water_vapor_g_m3 / 7.5)
    )


def gaseous_attenuation_db(f_ghz: float, distance_km: float, **kwargs) -> float:
    return gaseous_attenuation_db_per_km(f_ghz, **kwargs) * distance_km


def vegetation_loss_db(distance_through_m: float, f_ghz: float) -> float:
    """Weissberger modified exponential model: 0.45 * f_MHz^0.13 * d_m dB.
    Valid 230 MHz–95 GHz, depth <= 400 m (extrapolation beyond)."""
    if distance_through_m < 0:
        raise ValueError("distance must be non-negative")
    if not 0.23 <= f_ghz <= 95.0:
        raise ValueError("Weissberger model is documented for 0.23–95 GHz")
    depth = min(distance_through_m, 400.0)
    return 0.45 * ((f_ghz * 1000.0) ** 0.13) * depth


def urban_clutter_loss_db(
    f_ghz: float,
    distance_km: float,
    building_density: str,
) -> float:
    """Approximate excess clutter loss vs free space (P.1411-style ranges,
    flat offset per density class). Deliberately simple; labeled approximate."""
    if distance_km < 0:
        raise ValueError("distance must be non-negative")
    if building_density not in CLUTTER_DENSITY_OFFSETS_DB:
        raise ValueError("building_density must be 'sparse', 'urban' or 'dense'")
    _ = f_ghz  # kept in signature; offsets are frequency-insensitive approximations
    return CLUTTER_DENSITY_OFFSETS_DB[building_density]
