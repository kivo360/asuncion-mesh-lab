"""Fresnel-zone geometry for LOS microwave links.

Model: first Fresnel zone radius r1 = sqrt(lambda*d1*d2/(d1+d2))
(Friis/Maxwell diffraction zone). Clearance rule: the 60% rule —
direct path should stay above 0.6*r1 everywhere (industry practice
for LOS WiFi/LoRa links; consistent with ITU-R P.530 guidance that
clearance of ~0.6 F1 gives negligible diffraction loss). With the
k-factor applied, clearance is measured against the effective-Earth
corrected LOS line.

Limitations: pointwise check on sampled profiles; objects between
samples or sideways (not on the profile plane) are invisible to this
model. Approximations not measurements.
"""

from dataclasses import dataclass

from rf_engine.geometry import earth_bulge_m
from rf_engine.profile import PathSample

SPEED_OF_LIGHT_M_S = 299792458.0


@dataclass(frozen=True)
class FresnelSample:
    distance_m: float
    required_radius_m: float
    available_clearance_m: float
    fraction: float
    passes_60pct: bool


def wavelength_m(f_hz: float) -> float:
    return SPEED_OF_LIGHT_M_S / f_hz

def fresnel_radius_m(f_hz: float, d1_m: float, d2_m: float) -> float:
    lam = wavelength_m(f_hz)
    return (lam * d1_m * d2_m / (d1_m + d2_m)) ** 0.5

def max_fresnel_radius_m(f_hz: float, d_total_m: float) -> float:
    """Maximum r1 over the path, attained at midpoint: sqrt(lambda*D/4)."""
    return fresnel_radius_m(f_hz, d_total_m / 2.0, d_total_m / 2.0)


def fresnel_clearance_report(
    profile: list[PathSample],
    f_hz: float,
    a_ant_h: float,
    b_ant_h: float,
    k_factor: float = 1.333,
) -> list[FresnelSample]:
    """Per-sample 60% clearance check; missing ground data yields a
    FresnelSample with NaN clearance and passes_60pct=False (explicit,
    never treated as clear terrain)."""

    elev_a = profile[0].ground_elev_m
    elev_b = profile[-1].ground_elev_m
    if elev_a is None or elev_b is None:
        raise ValueError("endpoint ground elevations must not be None")
    total = profile[-1].distance_m
    h_a = elev_a + a_ant_h
    h_b = elev_b + b_ant_h
    rows: list[FresnelSample] = []
    for s in profile:
        d1 = s.distance_m
        d2 = total - d1
        required = fresnel_radius_m(f_hz, d1, d2) if d1 > 0.0 and d2 > 0.0 else 0.0
        if s.ground_elev_m is None:
            rows.append(
                FresnelSample(d1, required, float("nan"), float("nan"), False)
            )
            continue
        bulge = earth_bulge_m(d1, d2, k_factor)
        obstacle = s.ground_elev_m + s.object_height_m
        line = h_a + (h_b - h_a) * d1 / total
        available = line - (obstacle + bulge)
        fraction = available / required if required > 0.0 else float("inf")
        rows.append(
            FresnelSample(d1, required, available, fraction, available >= 0.6 * required)
        )
    return rows
