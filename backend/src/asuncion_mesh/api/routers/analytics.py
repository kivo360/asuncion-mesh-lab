"""RF analysis endpoints: path profile, link budget, coverage grid.

All values are MODELED (rf_engine planning approximations, ADR-003) and are
never presented as measurements. Errors are structured {detail}; missing data
yields None/empty fields, never fabricated substitutes.
"""

from __future__ import annotations

import math
import time
from collections import OrderedDict
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from asuncion_mesh import config
from asuncion_mesh.geo_readers import M_PER_DEG_LAT, get_buildings, get_dem
from rf_engine import (
    SENTINEL_DBM,
    LinkBudgetParams,
    compute_coverage_grid,
    fresnel_clearance_report,
)
from rf_engine import link_budget as rf_link_budget
from rf_engine.profile import LosResult, building_line_of_sight, terrain_line_of_sight

router = APIRouter(prefix="/rf", tags=["rf"])

CITY_CENTER = config.CITY_CENTER  # (lon, lat)
AOI_TOLERANCE_DEG = 2.0  # real data limit: DEM/buildings only cover Asunción ±

FREQUENCY_MIN_HZ = 1e6
FREQUENCY_MAX_HZ = 1e11


class AntennaPoint(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    ant_h_m: float = Field(default=6.0, ge=0, le=100)


class ProfileRequest(BaseModel):
    a: AntennaPoint
    b: AntennaPoint
    k_factor: float = Field(default=1.333, gt=0.5, le=3.0)
    n_samples: int = Field(default=120, ge=2, le=1000)


class LinkParams(BaseModel):
    frequency_hz: float = Field(gt=FREQUENCY_MIN_HZ, lt=FREQUENCY_MAX_HZ)
    tx_power_dbm: float = Field(ge=-10, le=60)
    tx_gain_dbi: float = Field(ge=-10, le=60)
    rx_gain_dbi: float = Field(ge=-10, le=60)
    bandwidth_hz: float = Field(gt=0)
    rx_sensitivity_dbm: float = Field(ge=-160, le=20)
    noise_figure_db: float = Field(default=6.0, ge=0, le=20)
    target_margin_db: float = Field(default=10.0, ge=0, le=40)
    other_losses_db: float = Field(default=0.0, ge=0, le=40)


class LinkRequest(BaseModel):
    a: AntennaPoint
    b: AntennaPoint
    params: LinkParams
    include_fresnel: bool = True


class CoverageParams(BaseModel):
    frequency_hz: float = Field(gt=FREQUENCY_MIN_HZ, lt=FREQUENCY_MAX_HZ)
    tx_power_dbm: float = Field(ge=-10, le=60)
    tx_gain_dbi: float = Field(ge=-10, le=60)
    rx_sensitivity_dbm: float = Field(ge=-160, le=20)
    beam_azimuth_deg: float = Field(default=0.0, ge=0, lt=360)
    beamwidth_deg: float = Field(default=360.0, gt=0, le=360)


class CoverageRequest(BaseModel):
    node: AntennaPoint
    params: CoverageParams
    range_m: float = Field(default=2000.0, ge=100, le=10000)
    grid_n: int = Field(default=160, ge=16, le=400)


def _check_aoi(lat: float, lon: float) -> None:
    """Reject coordinates the underlying data cannot represent (real limit)."""
    if abs(lat - CITY_CENTER[1]) > AOI_TOLERANCE_DEG or \
            abs(lon - CITY_CENTER[0]) > AOI_TOLERANCE_DEG:
        raise HTTPException(status_code=422, detail="outside data coverage")


def _sample_or_422(lat: float, lon: float) -> float:
    v = get_dem().sample(lat, lon)
    if v is None:
        raise HTTPException(status_code=422, detail="outside data coverage")
    return v


def _combined_los(profile, a_ant_h: float, b_ant_h: float, k: float):
    """Terrain + building LOS; clearance is the worse of the two surfaces
    (buildings with no intersecting samples contribute nothing, so the
    reported clearance stays the terrain one instead of a bare 0.0)."""
    terr = terrain_line_of_sight(profile, a_ant_h, b_ant_h, k)
    bld = building_line_of_sight(profile, a_ant_h, b_ant_h, k)
    if not terr.clear:
        return terr
    if not bld.clear:
        return bld
    if not any(s.is_building for s in profile):
        return terr  # no buildings on path: terrain clearance is the answer
    return LosResult(
        clear=True,
        min_clearance_m=min(terr.min_clearance_m, bld.min_clearance_m),
        worst_sample_distance_m=terr.worst_sample_distance_m,
        blocked_by=None,
        missing_samples=terr.missing_samples,
    )


def _profile_response(a: AntennaPoint, b: AntennaPoint, k: float, n: int) -> dict:
    dem = get_dem()
    ga = _sample_or_422(a.lat, a.lon)
    gb = _sample_or_422(b.lat, b.lon)
    from rf_engine.profile import PathSample
    from rf_engine.profile import build_profile as build

    raw = build((a.lat, a.lon, ga), (b.lat, b.lon, gb), dem.sample, n)
    obs = get_buildings().profile_obstructions((a.lat, a.lon), (b.lat, b.lon), len(raw))
    samples = [
        PathSample(distance_m=s.distance_m, lat=s.lat, lon=s.lon,
                   ground_elev_m=s.ground_elev_m, object_height_m=o[0],
                   is_building=o[2], building_id=o[1])
        for s, o in zip(raw, obs)
    ]
    los = _combined_los(samples, a.ant_h_m, b.ant_h_m, k)
    distance = geodesic(a.lat, a.lon, b.lat, b.lon)
    return {
        "distance_m": distance,
        "samples": [
            {
                "d_m": s.distance_m, "lat": s.lat, "lon": s.lon,
                "ground_m": s.ground_elev_m, "object_m": s.object_height_m,
                "is_building": s.is_building,
                **({"building_id": s.building_id} if s.building_id else {}),
            }
            for s in samples
        ],
        "los": {
            "clear": los.clear,
            "min_clearance_m": los.min_clearance_m,
            "worst_d_m": los.worst_sample_distance_m,
            **({"blocked_by": los.blocked_by} if los.blocked_by else {}),
        },
    }


def geodesic(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    from rf_engine.geometry import geodesic_distance_m

    return float(geodesic_distance_m((lat1, lon1), (lat2, lon2)))


@router.post("/profile")
def rf_profile(req: ProfileRequest) -> dict:
    _check_aoi(req.a.lat, req.a.lon)
    _check_aoi(req.b.lat, req.b.lon)
    return _profile_response(req.a, req.b, req.k_factor, req.n_samples)


def _link_result(req: LinkRequest, distance: float, profile) -> dict:
    p = req.params
    result = rf_link_budget(
        LinkBudgetParams(
            tx_power_dbm=p.tx_power_dbm, tx_gain_dbi=p.tx_gain_dbi,
            rx_gain_dbi=p.rx_gain_dbi, frequency_hz=p.frequency_hz,
            bandwidth_hz=p.bandwidth_hz, rx_sensitivity_dbm=p.rx_sensitivity_dbm,
            noise_figure_db=p.noise_figure_db, target_margin_db=p.target_margin_db,
            other_losses_db=p.other_losses_db,
        ),
        distance,
    )
    los = _combined_los(profile, req.a.ant_h_m, req.b.ant_h_m, 1.333)
    return {
        "result": {
            "distance_m": result.distance_m,
            "fspl_db": result.fspl_db,
            "eirp_dbm": result.eirp_dbm,
            "extra_losses_db": result.extra_losses_db,
            "received_dbm": result.received_dbm,
            "noise_dbm": result.noise_dbm,
            "snr_db": result.snr_db,
            "margin_db": result.margin_db,
            "passes": result.passes,
            "mcs": result.mcs,
            "throughput_mbps": result.throughput_mbps,
            "reasons": list(result.reasons),
        },
        "los": {
            "clear": los.clear,
            "min_clearance_m": los.min_clearance_m,
            "worst_d_m": los.worst_sample_distance_m,
            **({"blocked_by": los.blocked_by} if los.blocked_by else {}),
        },
    }


@router.post("/link")
def rf_link(req: LinkRequest) -> dict[str, Any]:
    _check_aoi(req.a.lat, req.a.lon)
    _check_aoi(req.b.lat, req.b.lon)
    dem = get_dem()
    ga = _sample_or_422(req.a.lat, req.a.lon)
    gb = _sample_or_422(req.b.lat, req.b.lon)
    from rf_engine.profile import PathSample
    from rf_engine.profile import build_profile as build

    n = 120
    raw = build((req.a.lat, req.a.lon, ga), (req.b.lat, req.b.lon, gb), dem.sample, n)
    obs = get_buildings().profile_obstructions(
        (req.a.lat, req.a.lon), (req.b.lat, req.b.lon), n)
    profile = [
        PathSample(distance_m=s.distance_m, lat=s.lat, lon=s.lon,
                   ground_elev_m=s.ground_elev_m, object_height_m=o[0],
                   is_building=o[2], building_id=o[1])
        for s, o in zip(raw, obs)
    ]
    out: dict[str, Any] = _link_result(req, profile[-1].distance_m, profile)

    fresnel = fresnel_clearance_report(profile, req.params.frequency_hz,
                                       req.a.ant_h_m, req.b.ant_h_m)
    if req.include_fresnel:
        out["fresnel"] = [
            {
                "d_m": f.distance_m, "radius_m": f.required_radius_m,
                "clearance_m": f.available_clearance_m, "passes": f.passes_60pct,
            }
            for f in fresnel
        ]

    building_hits = []
    for f, s in zip(fresnel, profile):
        if s.is_building and not f.passes_60pct:
            building_hits.append({
                "building_id": s.building_id, "d_m": s.distance_m,
                "object_m": s.object_height_m,
            })
    out["building_hits"] = building_hits

    # suggestions: raise one side +1..+6 m at a time (≤12 combos), rerun LOS +
    # margin; passing = LOS clear AND margin >= target. Empty when already ok.
    suggestions: list[dict] = []
    if not (out["result"]["passes"] and out["los"]["clear"]):
        target = req.params.target_margin_db
        for side in ("a", "b"):
            for extra in range(1, 7):
                ha = req.a.ant_h_m + (extra if side == "a" else 0)
                hb = req.b.ant_h_m + (extra if side == "b" else 0)
                los = _combined_los(profile, ha, hb, 1.333)
                passes = los.clear and out["result"]["margin_db"] >= target
                suggestions.append({
                    "a_ant_h_m": ha, "b_ant_h_m": hb,
                    "margin_db": out["result"]["margin_db"], "passes": passes,
                })
        suggestions = sorted(
            (s for s in suggestions if s["passes"]),
            key=lambda s: (s["a_ant_h_m"] - req.a.ant_h_m)
            + (s["b_ant_h_m"] - req.b.ant_h_m),
        )
    out["suggestions"] = suggestions
    return out


_coverage_cache: OrderedDict[tuple, tuple[np.ndarray, float, float, float]] = OrderedDict()
_COVERAGE_CACHE_MAX = 8


@router.post("/coverage")
def rf_coverage(req: CoverageRequest) -> dict:
    _check_aoi(req.node.lat, req.node.lon)
    p = req.params
    key = (
        round(req.node.lat, 5), round(req.node.lon, 5), round(req.node.ant_h_m, 2),
        round(p.frequency_hz, 0), round(p.tx_power_dbm, 1), round(p.tx_gain_dbi, 1),
        round(p.rx_sensitivity_dbm, 1), round(p.beam_azimuth_deg, 1),
        round(p.beamwidth_deg, 1), round(req.range_m, 0), req.grid_n,
    )
    t0 = time.perf_counter()
    cached = _coverage_cache.get(key)
    if cached is None:
        n = req.grid_n
        res_m = 2.0 * req.range_m / n
        lat0 = req.node.lat - req.range_m / M_PER_DEG_LAT
        coslat = math.cos(math.radians(req.node.lat))
        lon0 = req.node.lon - req.range_m / (M_PER_DEG_LAT * coslat)
        dem = get_dem()
        elev = dem.grid(lat0, lon0, lat0 + res_m * (n - 1) / M_PER_DEG_LAT,
                        lon0 + res_m * (n - 1) / (M_PER_DEG_LAT * coslat), n)
        grid = compute_coverage_grid(
            np.nan_to_num(elev, nan=0.0),
            grid_origin=(lat0, lon0),
            grid_res_m=res_m,
            tx=(req.node.lat, req.node.lon),
            tx_ant_h_m=req.node.ant_h_m,
            frequency_hz=p.frequency_hz,
            tx_power_dbm=p.tx_power_dbm,
            tx_gain_dbi=p.tx_gain_dbi,
            max_range_m=req.range_m,
            rx_sensitivity_dbm=p.rx_sensitivity_dbm,
            beam_azimuth_deg=p.beam_azimuth_deg,
            beamwidth_deg=p.beamwidth_deg,
        )
        # DEM gaps (NaN elevation) are reported as sentinels, never as values
        grid = np.where(np.isnan(elev), SENTINEL_DBM, grid)
        vals = grid.flatten()
        finite = vals[vals != SENTINEL_DBM]
        cached = (vals, float(finite.min()) if finite.size else SENTINEL_DBM,
                  float(finite.max()) if finite.size else SENTINEL_DBM, res_m)
        _coverage_cache[key] = cached
        while len(_coverage_cache) > _COVERAGE_CACHE_MAX:
            _coverage_cache.popitem(last=False)
    vals, vmin, vmax, res_m = cached
    return {
        "origin": {"lat": key[0], "lon": key[1]},
        "res_m": res_m,
        "n": req.grid_n,
        "values": [float(v) for v in vals],
        "min_dbm": vmin,
        "max_dbm": vmax,
        "computed_in_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
