"""Knife-edge diffraction (ITU-R P.526-15 §4.2) and multi-edge models.

Model: the J(v) approximation of the uniform-theory knife-edge loss
J(v) = 6.9 + 20*log10(sqrt((v-0.1)^2 + 1) + v - 0.1) dB for v > -0.78,
else 0 dB, with v = h*sqrt(2*(d1+d2)/(lambda*d1*d2)). Multi-edge:
Deygout (1964) dominant-edge recursion. Building diffraction: the
tallest intersecting building roof is modelled as a single knife
edge at its top height.

Limitations: single-edge/UTD is exact only for one absorbing half-
plane; Deygout is known to *overestimate* loss when several comparable
edges exist (it ignores edge-to-edge interactions) — conservative for
planning; the building-as-knife-edge approximation ignores roof shape,
walls and multiple-building paths. All outputs are model estimates,
not measurements.
"""

import math
from dataclasses import dataclass

from rf_engine.fresnel import wavelength_m
from rf_engine.geometry import earth_bulge_m
from rf_engine.profile import PathSample


@dataclass(frozen=True)
class EdgeResult:
    nu: float
    loss_db: float
    distance_m: float
    obstruction_height_m: float


def knife_edge_loss_db(nu: float) -> float:
    """ITU-R P.526 J(v); 0 dB below v = -0.78 (fully clear path)."""
    if nu <= -0.78:
        return 0.0
    return 6.9 + 20.0 * math.log10(math.sqrt((nu - 0.1) ** 2 + 1.0) + nu - 0.1)


def nu_knife_edge(f_hz: float, d1_m: float, d2_m: float, h_obstruction_m: float) -> float:
    lam = wavelength_m(f_hz)
    return h_obstruction_m * math.sqrt(2.0 * (d1_m + d2_m) / (lam * d1_m * d2_m))


def _segment_loss(
    f_hz: float,
    profile: list[PathSample],
    edge_index: int,
    seg_start: int,
    seg_end: int,
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float,
) -> float:
    """Knife-edge loss of profile[edge_index] against the straight line from
    profile[seg_start] top to profile[seg_end] top (with bulge correction).
    Segment endpoints use the antenna heights only for the outermost
    segment; for inner segments the endpoints are edge tops (handled by
    the caller passing modified antenna heights)."""
    elev_a = profile[seg_start].ground_elev_m
    elev_b = profile[seg_end].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("segment endpoint ground elevations must not be None")
    edge = profile[edge_index]
    if edge.ground_elev_m is None:
        raise ValueError("edge sample has no ground elevation")
    d0 = profile[seg_start].distance_m
    d1 = profile[seg_end].distance_m
    x = edge.distance_m
    h0 = elev_a + a_ant_h
    h1 = elev_b + b_ant_h
    line = h0 + (h1 - h0) * (x - d0) / (d1 - d0)
    bulge = earth_bulge_m(x - d0, d1 - x, k_factor)
    h = (edge.ground_elev_m + edge.object_height_m + bulge) - line
    nu = nu_knife_edge(f_hz, x - d0, d1 - x, h)
    return knife_edge_loss_db(nu)


def single_edge_loss(
    f_hz: float,
    profile: list[PathSample],
    obstruction_index: int,
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float = 1.333,
) -> EdgeResult:
    """Knife-edge loss of one interior profile sample against the straight
    LOS line between antenna tops (k-factor bulge included)."""
    if not (0 < obstruction_index < len(profile) - 1):
        raise ValueError("obstruction_index must be an interior sample")
    s = profile[obstruction_index]
    if s.ground_elev_m is None:
        raise ValueError("obstruction sample has no ground elevation")
    elev_a = profile[0].ground_elev_m
    elev_b = profile[-1].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    total = profile[-1].distance_m
    h0 = elev_a + a_ant_h
    h1 = elev_b + b_ant_h
    x = s.distance_m
    line = h0 + (h1 - h0) * x / total
    bulge = earth_bulge_m(x, total - x, k_factor)
    h = (s.ground_elev_m + s.object_height_m + bulge) - line
    nu = nu_knife_edge(f_hz, x, total - x, h)
    return EdgeResult(nu=nu, loss_db=knife_edge_loss_db(nu), distance_m=x, obstruction_height_m=h)


def deygout_loss_db(
    f_hz: float,
    profile: list[PathSample],
    edge_indices: tuple[int, ...] | list[int],
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float = 1.333,
) -> float:
    """Deygout (1964) dominant-edge recursion over candidate interior
    samples. Overestimates when several comparable edges exist
    (documented limitation)."""
    if not edge_indices:
        return 0.0
    elev_a = profile[0].ground_elev_m
    elev_b = profile[-1].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    indices = sorted(set(edge_indices))
    if indices[0] <= 0 or indices[-1] >= len(profile) - 1:
        raise ValueError("edge indices must be interior samples")

    def recurse(seg_start: int, seg_end: int, h_a: float, h_b: float, candidates: tuple[int, ...]) -> float:
        if not candidates:
            return 0.0
        losses = {
            i: _segment_loss(f_hz, profile, i, seg_start, seg_end, h_a, h_b, k_factor)
            for i in candidates
        }
        dominant = max(losses, key=lambda i: losses[i])
        dom_top = _top_height(profile[dominant])
        rest = tuple(i for i in candidates if i != dominant)
        left = tuple(i for i in rest if i < dominant)
        right = tuple(i for i in rest if i > dominant)
        return (
            losses[dominant]
            + recurse(seg_start, dominant, h_a, dom_top, left)
            + recurse(dominant, seg_end, dom_top, h_b, right)
        )

    return recurse(0, len(profile) - 1, elev_a + a_ant_h, elev_b + b_ant_h, tuple(indices))


def _top_height(s: PathSample) -> float:
    if s.ground_elev_m is None:
        raise ValueError("sample has no ground elevation")
    return s.ground_elev_m + s.object_height_m


def building_diffraction_loss(
    f_hz: float,
    profile: list[PathSample],
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float = 1.333,
) -> float:
    """Approximate diffraction loss over buildings: the tallest building
    whose top intersects the LOS line is modelled as a single knife edge.
    Returns 0.0 when no building intersects. Documented approximation:
    ignores roof shape, wall penetration and multi-building paths."""
    elev_a = profile[0].ground_elev_m
    elev_b = profile[-1].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    total = profile[-1].distance_m
    h0 = elev_a + a_ant_h
    h1 = elev_b + b_ant_h
    best_top = float("-inf")
    best_idx = -1
    for i, s in enumerate(profile):
        if not s.is_building or s.ground_elev_m is None:
            continue
        top = s.ground_elev_m + s.object_height_m
        if top > best_top:
            best_top = top
            best_idx = i
    if best_idx < 0:
        return 0.0
    s = profile[best_idx]
    x = s.distance_m
    line = h0 + (h1 - h0) * x / total
    bulge = earth_bulge_m(x, total - x, k_factor)
    h = (s.ground_elev_m + s.object_height_m + bulge) - line
    nu = nu_knife_edge(f_hz, x, total - x, h)
    return knife_edge_loss_db(nu)
