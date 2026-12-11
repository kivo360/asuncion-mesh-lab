"""Spherical geodesy and radio-horizon geometry.

Model: great-circle (haversine) distance on a mean-Earth sphere,
R = 6371008.8 m (IUGG mean Earth radius). Radio horizon uses the
k-factor effective-Earth-radius model (ITU-R P.453 "standard
refraction" k = 4/3), which approximates normal tropospheric
refraction. Limitations: haversine error grows with distance
(<0.5 % vs. ellipsoidal geodesics below ~500 km); the k-factor
model is a refraction *approximation* — anomalous refraction
(k < 1 ducting / sub-refraction) can invalidate horizon predictions.
"""

from math import asin, atan2, cos, degrees, radians, sin, sqrt

EARTH_RADIUS_M = 6371008.8
EFFECTIVE_RADIUS_M = 6371000.0
DEFAULT_K_FACTOR = 1.333


def geodesic_distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = radians(a[0]), radians(a[1])
    lat2, lon2 = radians(b[0]), radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(sqrt(h))


def bearing_deg(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = radians(a[0]), radians(a[1])
    lat2, lon2 = radians(b[0]), radians(b[1])
    dlon = lon2 - lon1
    x = sin(dlon) * cos(lat2)
    y = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dlon)
    return (degrees(atan2(x, y)) + 360.0) % 360.0


def lerp_points(
    a: tuple[float, float], b: tuple[float, float], fraction: float
) -> tuple[float, float]:
    """Linear (planar) interpolation in lat/lon; valid only for short paths."""
    return (a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction)


def horizon_distance_m(h_m: float, k_factor: float = DEFAULT_K_FACTOR) -> float:
    """Radio-horizon distance for antenna height h_m: sqrt(2*k*R_e*h)."""
    return sqrt(2.0 * k_factor * EFFECTIVE_RADIUS_M * h_m)


def combined_horizon_m(
    h1_m: float, h2_m: float, k_factor: float = DEFAULT_K_FACTOR
) -> float:
    """Max clearance-free distance between two antenna heights over a smooth sphere."""
    return horizon_distance_m(h1_m, k_factor) + horizon_distance_m(h2_m, k_factor)


def point_at_distance_bearing(
    origin: tuple[float, float], distance_m: float, bearing: float
) -> tuple[float, float]:
    lat1 = radians(origin[0])
    lon1 = radians(origin[1])
    brg = radians(bearing)
    delta = distance_m / EARTH_RADIUS_M
    lat2 = asin(sin(lat1) * cos(delta) + cos(lat1) * sin(delta) * cos(brg))
    lon2 = lon1 + atan2(sin(brg) * sin(delta) * cos(lat1), cos(delta) - sin(lat1) * sin(lat2))
    return (degrees(lat2), (degrees(lon2) + 540.0) % 360.0 - 180.0)


def angular_difference_deg(a: float, b: float) -> float:
    """Signed smallest angle b - a in (-180, 180]."""
    return (b - a + 180.0) % 360.0 - 180.0


def earth_bulge_m(d1_m: float, d2_m: float, k_factor: float = DEFAULT_K_FACTOR) -> float:
    """Terrain-equivalent earth-curvature rise at fractional path point d1/d2."""
    return d1_m * d2_m / (2.0 * k_factor * EFFECTIVE_RADIUS_M)
