"""Pure RF/math library for Asunción Mesh Lab.

IO-free by contract (ADR-003): numpy/scipy/numba only; DEM and building
readers are injected as callables. All models are planning
approximations — see each module docstring for operating conditions
and limitations.
"""

from rf_engine.coverage import SENTINEL_DBM, compute_coverage_grid
from rf_engine.diffraction import (
    EdgeResult,
    building_diffraction_loss,
    deygout_loss_db,
    knife_edge_loss_db,
    nu_knife_edge,
    single_edge_loss,
)
from rf_engine.environment import (
    CLUTTER_DENSITY_OFFSETS_DB,
    gaseous_attenuation_db,
    gaseous_attenuation_db_per_km,
    rain_attenuation_db,
    rain_coefficients,
    urban_clutter_loss_db,
    vegetation_loss_db,
)
from rf_engine.fresnel import (
    FresnelSample,
    fresnel_clearance_report,
    fresnel_radius_m,
    max_fresnel_radius_m,
    wavelength_m,
)
from rf_engine.geometry import (
    EARTH_RADIUS_M,
    EFFECTIVE_RADIUS_M,
    angular_difference_deg,
    bearing_deg,
    combined_horizon_m,
    earth_bulge_m,
    geodesic_distance_m,
    horizon_distance_m,
    lerp_points,
    point_at_distance_bearing,
)
from rf_engine.link_budget import (
    LORA_SF_TABLE,
    WIFI5_MCS,
    LinkBudgetParams,
    LinkResult,
    McsRow,
    eirp_dbm,
    fspl_db,
    link_budget,
    noise_floor_dbm,
    pick_lora_sf,
    pick_mcs,
)
from rf_engine.profile import (
    LosResult,
    PathSample,
    build_profile,
    building_line_of_sight,
    suggest_mount_heights,
    terrain_line_of_sight,
)

__all__ = [
    "CLUTTER_DENSITY_OFFSETS_DB",
    "EARTH_RADIUS_M",
    "EFFECTIVE_RADIUS_M",
    "LORA_SF_TABLE",
    "SENTINEL_DBM",
    "WIFI5_MCS",
    "EdgeResult",
    "FresnelSample",
    "LinkBudgetParams",
    "LinkResult",
    "LosResult",
    "McsRow",
    "PathSample",
    "angular_difference_deg",
    "bearing_deg",
    "build_profile",
    "building_diffraction_loss",
    "building_line_of_sight",
    "combined_horizon_m",
    "compute_coverage_grid",
    "deygout_loss_db",
    "earth_bulge_m",
    "eirp_dbm",
    "fresnel_clearance_report",
    "fresnel_radius_m",
    "fspl_db",
    "gaseous_attenuation_db",
    "gaseous_attenuation_db_per_km",
    "geodesic_distance_m",
    "horizon_distance_m",
    "knife_edge_loss_db",
    "lerp_points",
    "link_budget",
    "max_fresnel_radius_m",
    "noise_floor_dbm",
    "nu_knife_edge",
    "pick_lora_sf",
    "pick_mcs",
    "point_at_distance_bearing",
    "rain_attenuation_db",
    "rain_coefficients",
    "single_edge_loss",
    "suggest_mount_heights",
    "terrain_line_of_sight",
    "urban_clutter_loss_db",
    "vegetation_loss_db",
    "wavelength_m",
]
