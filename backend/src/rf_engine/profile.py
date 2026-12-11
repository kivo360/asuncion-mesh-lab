"""Terrain path-profile construction and line-of-sight evaluation.

Model: straight-line LOS between antenna tops with the k-factor
effective-Earth-radius bulge correction d1*d2/(2*k*R_e) added to
terrain height at each sample (ITU-R P.528/P.453 style). Buildings
are treated as vertical prisms at sample points (ground elevation +
object height), intersected against the corrected LOS line.

Limitations: profiles are sampled discretely (a thin obstacle between
samples is missed — use fresnel/report or diffraction for sensitivity);
missing elevation data (sampler returns None) is *never* substituted
with zero; such samples are excluded from terrain clearance evaluation
and reported in ``missing_samples``. The k-factor bulge is a mean
refraction approximation, not a measurement.
"""

from collections.abc import Callable
from dataclasses import dataclass

from rf_engine.geometry import earth_bulge_m, geodesic_distance_m, lerp_points

GroundSampler = Callable[[float, float], float | None]


@dataclass(frozen=True)
class PathSample:
    distance_m: float
    lat: float
    lon: float
    ground_elev_m: float | None
    object_height_m: float = 0.0
    is_building: bool = False
    building_id: str | None = None


@dataclass(frozen=True)
class LosResult:
    clear: bool
    min_clearance_m: float
    worst_sample_distance_m: float
    blocked_by: str | None
    missing_samples: int = 0


def build_profile(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    sampler: GroundSampler,
    n_samples: int = 100,
) -> list[PathSample]:
    """Sample a straight path a->b; a/b carry (lat, lon, ground_elev_m).

    Raises ValueError if endpoints lack ground elevation (boundaries are
    validated explicitly; interior None values pass through in PathSample).
    """
    if n_samples < 2:
        raise ValueError("n_samples must be >= 2")
    lat_a, lon_a, elev_a = a
    lat_b, lon_b, elev_b = b
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    total = geodesic_distance_m((lat_a, lon_a), (lat_b, lon_b))
    samples: list[PathSample] = []
    for i in range(n_samples):
        fraction = i / (n_samples - 1)
        lat, lon = lerp_points((lat_a, lon_a), (lat_b, lon_b), fraction)
        elev = elev_a if i == 0 else (elev_b if i == n_samples - 1 else sampler(lat, lon))
        samples.append(
            PathSample(
                distance_m=fraction * total,
                lat=lat,
                lon=lon,
                ground_elev_m=float(elev) if elev is not None else None,
            )
        )
    return samples


def _line_height(h_a: float, h_b: float, x: float, total: float) -> float:
    return h_a + (h_b - h_a) * x / total


def terrain_line_of_sight(
    profile: list[PathSample],
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float = 1.333,
) -> LosResult:
    """LOS clearance vs terrain with k-factor bulge; missing samples excluded."""
    elev_a = profile[0].ground_elev_m
    elev_b = profile[-1].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    total = profile[-1].distance_m
    h_a = elev_a + a_ant_h
    h_b = elev_b + b_ant_h
    min_clear = float("inf")
    worst_x = 0.0
    missing = 0
    for s in profile:
        if s.ground_elev_m is None:
            missing += 1
            continue
        bulge = earth_bulge_m(s.distance_m, total - s.distance_m, k_factor)
        clearance = _line_height(h_a, h_b, s.distance_m, total) - (s.ground_elev_m + bulge)
        if clearance < min_clear:
            min_clear = clearance
            worst_x = s.distance_m
    return LosResult(
        clear=min_clear >= 0.0,
        min_clearance_m=min_clear,
        worst_sample_distance_m=worst_x,
        blocked_by=None if min_clear >= 0.0 else "terrain",
        missing_samples=missing,
    )


def building_line_of_sight(
    profile: list[PathSample],
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float = 1.333,
) -> LosResult:
    """LOS vs building tops (ground + object height) with bulge correction."""
    elev_a = profile[0].ground_elev_m
    elev_b = profile[-1].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    total = profile[-1].distance_m
    h_a = elev_a + a_ant_h
    h_b = elev_b + b_ant_h
    min_clear = float("inf")
    worst_x = 0.0
    blocker: str | None = None
    for s in profile:
        if not s.is_building or s.ground_elev_m is None:
            continue
        bulge = earth_bulge_m(s.distance_m, total - s.distance_m, k_factor)
        top = s.ground_elev_m + s.object_height_m
        clearance = _line_height(h_a, h_b, s.distance_m, total) - (top + bulge)
        if clearance < min_clear:
            min_clear = clearance
            worst_x = s.distance_m
            blocker = s.building_id
    if blocker is None or min_clear >= 0.0:
        return LosResult(
            clear=True,
            min_clearance_m=min_clear if min_clear != float("inf") else 0.0,
            worst_sample_distance_m=worst_x,
            blocked_by=None,
        )
    return LosResult(
        clear=False,
        min_clearance_m=min_clear,
        worst_sample_distance_m=worst_x,
        blocked_by=str(blocker),
    )


def suggest_mount_heights(
    profile: list[PathSample],
    frequency_hz: float,
    min_height_m: float = 1.0,
    max_height_m: float = 6.0,
    step_m: float = 1.0,
    k_factor: float = 1.333,
    fresnel_fraction: float = 0.6,
) -> list[tuple[float, float]]:
    """Antenna height pairs (a, b) in [min, max] clearing terrain and the
    60% first-Fresnel zone (pure geometry on the given profile).

    Approximation: only geometric clearance is tested (no diffraction
    losses for near-misses); building tops are included as terrain-like
    obstacles.
    """
    from rf_engine.fresnel import fresnel_clearance_report

    heights = [
        min_height_m + i * step_m
        for i in range(int(round((max_height_m - min_height_m) / step_m)) + 1)
    ]
    passing: list[tuple[float, float]] = []
    for h_a in heights:
        for h_b in heights:
            los = terrain_line_of_sight(profile, h_a, h_b, k_factor)
            if not los.clear:
                continue
            report = fresnel_clearance_report(profile, frequency_hz, h_a, h_b, k_factor)
            if all(row.passes_60pct for row in report):
                passing.append((h_a, h_b))
    return passing
