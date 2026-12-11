"""Time-varying demand modeling and demand-site construction.

Everything here rests on DOCUMENTED ASSUMPTIONS, stated wherever used:

- 0.5 Mbps peak demand per tech-ecosystem / places POI.
- 0.15 Mbps per populated grid cell (population.tif sample basis).
- Time profiles are 24-value hourly multiplier curves, hand-documented
  shapes (NOT measured traffic data):
    business_hours : office peak 08:00–18:00, peak multiplier 1.0
    evening        : residential-weighted 18:00–24:00, peak 0.8
    weekend        : midday-shifted leisure curve, peak 0.7
    tourism_season : weekend-like base curve; tourism-area demand is
                     additionally multiplied 1.5x (Dec–Feb high season,
                     Asunción summer)
- demand values are MODELED planning figures, never measurements.

Honest fallback chain for the demand basis (reported to callers):
  1. tech_ecosystem : data/processed/tech_ecosystem.geojsonl POI points
  2. population     : population.tif cell weights (POI file absent/empty)
  3. uniform        : neither present → uniform synthetic buckets, clearly
                      labeled (no fabricated POI counts)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from asuncion_mesh import config

# Documented default AOI when no data extent is available (Asunción bounding
# box, W,S,E,N — coarse, only used to lay out uniform fallback buckets).
DEFAULT_AOI = (-57.68, -25.35, -57.52, -25.23)

# paths resolved at CALL time so tests can repoint config.PROCESSED_ROOT
TECH_ECO_NAME = "tech_ecosystem.geojsonl"
NEIGHBORHOODS_NAME = "neighborhoods.geojsonl"

MBPS_PER_POI_PEAK = 0.5      # DOCUMENTED ASSUMPTION
MBPS_PER_POP_CELL = 0.15     # DOCUMENTED ASSUMPTION
POP_CELL_SPACING_M = 500.0   # population demand-site grid spacing
TOURISM_CLASSES = {"tourism", "hotel", "hostel", "restaurant", "attraction"}
TOURISM_SEASON_MULTIPLIER = 1.5  # Dec–Feb high season (documented)


# --- time profiles -----------------------------------------------------------

@dataclass
class TimeProfile:
    id: str
    description: str
    multipliers: list[float]  # 24 hourly multipliers, index = hour of day


def _curve(peak_hours: list[int], peak: float, base: float) -> list[float]:
    """Circular-distance interpolation: peak at the peak hours, base at the
    midpoint of the largest gap between them, linear in between (24h wrap)."""
    m = []
    dists = [min(min(abs(h - p) for p in peak_hours),
                 min(24 - abs(h - p) for p in peak_hours)) for h in range(24)]
    max_dist = max(dists)
    for d in dists:
        f = 1.0 - d / max_dist if max_dist else 1.0
        m.append(base + (peak - base) * f)
    return [round(v, 3) for v in m]


TIME_PROFILES: dict[str, TimeProfile] = {
    "business_hours": TimeProfile(
        "business_hours",
        "office peak 08:00–18:00, peak 1.0, night trough 0.15 "
        "(documented shape, not measured traffic)",
        _curve(list(range(8, 19)), 1.0, 0.15),
    ),
    "evening": TimeProfile(
        "evening",
        "residential-weighted 18:00–24:00, peak 0.8 at 19–22, "
        "night trough 0.1 (documented shape)",
        _curve(list(range(18, 24)), 0.8, 0.1),
    ),
    "weekend": TimeProfile(
        "weekend",
        "midday-shifted leisure curve, broad 10:00–20:00 shoulder, "
        "peak 0.7 (documented shape)",
        _curve(list(range(10, 21)), 0.7, 0.12),
    ),
    "tourism_season": TimeProfile(
        "tourism_season",
        "weekend-like base curve PLUS 1.5x multiplier on tourism-area "
        "demand (Dec–Feb high season, documented assumption)",
        _curve(list(range(10, 22)), 0.75, 0.15),
    ),
}



# --- clustering --------------------------------------------------------------

@dataclass
class ClusterPoly:
    name: str
    polygon: object  # shapely polygon


@dataclass
class DemandSite:
    """Demand location — SEPARATE from install candidates (candidates are
    where we COULD build; demand sites are what we want to SERVE)."""
    id: str
    lat: float
    lon: float
    kind: str          # poi_class name | "population_cell"
    weight_mbps: float  # peak demand contribution (before time profile)
    poi_class: str = ""  # class name for POI sites; "" for population cells
    tourism: bool = False
    cluster: str = ""


def load_tech_places(path: Path | None = None) -> tuple[list[dict], bool]:
    """Load tech-ecosystem POI points from geojsonl. Returns (points, exists).
    Points: {lat, lon, poi_class}. Honest empty list when the file is
    missing — no fabricated POI counts."""
    path = path or config.PROCESSED_ROOT / TECH_ECO_NAME
    if not path.exists():
        return [], False
    points = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            geom = rec.get("geometry") or {}
            coords = geom.get("coordinates") or [None, None]
            props = rec.get("properties") or {}
            lat, lon = coords[1], coords[0]
            if lat is None or lon is None:
                continue
            points.append({
                "lat": float(lat), "lon": float(lon),
                # real files carry the eco class under `eco_class` (ingest
                # convention); `class`/`poi_class` accepted as aliases
                "poi_class": str(props.get("eco_class")
                                 or props.get("class")
                                 or props.get("poi_class") or "tech"),
            })
    return points, True


def load_neighborhood_polygons(path: Path | None = None) -> list[ClusterPoly]:
    """Neighborhood polygons for cluster assignment + fairness buckets.
    Empty list when the file is absent (caller falls back to grid clusters)."""
    path = path or config.PROCESSED_ROOT / NEIGHBORHOODS_NAME
    if not path.exists():
        return []
    from shapely.geometry import shape

    polys = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            name = str((rec.get("properties") or {}).get(
                "name", f"nb-{len(polys) + 1:02d}"))
            polys.append(ClusterPoly(name, shape(rec["geometry"])))
    return polys


def grid_clusters(aoi: tuple[float, float, float, float] | None = None,
                  n_side: int = 3) -> list[ClusterPoly]:
    """Fallback clustering: uniform n_side×n_side buckets over the AOI
    (population.tif extent when available, else the documented DEFAULT_AOI).
    Clearly labeled as uniform buckets wherever reported."""
    from shapely.geometry import box

    aoi = aoi or _aoi_extent()
    w, s, e, n = aoi
    dlon = (e - w) / n_side
    dlat = (n - s) / n_side
    polys = []
    for r in range(n_side):
        for c in range(n_side):
            polys.append(ClusterPoly(
                f"grid-{r}{c}",
                box(w + c * dlon, s + r * dlat, w + (c + 1) * dlon,
                    s + (r + 1) * dlat)))
    return polys


def _aoi_extent() -> tuple[float, float, float, float]:
    try:
        from asuncion_mesh.geo_readers import get_population

        pop = get_population()
    except Exception:  # noqa: BLE001 — missing/unreadable raster is honest absence
        pop = None
    if pop is not None:
        b = pop._bounds
        return (b.left, b.bottom, b.right, b.top)
    return DEFAULT_AOI


def assign_cluster(lat: float, lon: float, clusters: list[ClusterPoly]) -> str | None:
    """Name of the cluster polygon containing the point; None if outside all.
    Point-in-polygon via shapely `covers` (boundary-inclusive)."""
    from shapely.geometry import Point

    pt = Point(lon, lat)
    for cp in clusters:
        if cp.polygon.covers(pt):
            return cp.name
    return None


# --- demand-site construction ------------------------------------------------

def build_clusters() -> tuple[list[ClusterPoly], str]:
    """Cluster polygons with an honest source label:
    neighborhoods file → else uniform grid buckets over the data extent."""
    polys = load_neighborhood_polygons()
    if polys:
        return polys, "neighborhoods.geojsonl"
    return grid_clusters(), "uniform grid buckets (no neighborhood polygons)"


def build_demand_sites(
    tech_points: list[dict] | None = None,
    tech_available: bool | None = None,
    clusters: list[ClusterPoly] | None = None,
) -> tuple[list[DemandSite], str]:
    """Build demand sites from real data with the documented fallback chain.
    Returns (sites, basis) where basis ∈ {'tech_ecosystem','population','uniform'}.

    - tech_ecosystem: POI sites at 0.5 Mbps peak each (documented assumption)
    - population: population.tif sampled on a 500 m grid, 0.15 Mbps per
      populated cell (documented assumption); population weight from raster
    - uniform: neither data source present → uniform sites on a coarse grid
      with a tiny nominal weight, CLEARLY labeled; no fabricated counts
    """
    if tech_points is None or tech_available is None:
        tech_points, tech_available = load_tech_places()
    if clusters is None:
        clusters, _ = build_clusters()

    if tech_available and tech_points:
        sites = []
        for i, p in enumerate(tech_points):
            cls = p["poi_class"]
            sites.append(DemandSite(
                id=f"poi-{i}", lat=p["lat"], lon=p["lon"], kind=cls,
                weight_mbps=MBPS_PER_POI_PEAK, poi_class=cls,
                tourism=cls.lower() in TOURISM_CLASSES,
                cluster=assign_cluster(p["lat"], p["lon"], clusters) or "unclustered",
            ))
        return sites, "tech_ecosystem"

    try:
        from asuncion_mesh.geo_readers import get_population

        pop = get_population()
    except Exception:  # noqa: BLE001 — missing/unreadable raster is honest absence
        pop = None
    if pop is not None:
        w, s, e, n = (pop._bounds.left, pop._bounds.bottom,
                      pop._bounds.right, pop._bounds.top)
        step_lat = POP_CELL_SPACING_M / 111320.0
        sites: list[DemandSite] = []
        i = 0
        lat = s
        while lat <= n:
            step_lon = POP_CELL_SPACING_M / (111320.0 * math.cos(math.radians(lat)))
            lon = w
            while lon <= e:
                v = pop.sample(lat, lon)
                if v is not None and float(v) > 0:
                    i += 1
                    sites.append(DemandSite(
                        id=f"popcell-{i}", lat=lat, lon=lon,
                        kind="population_cell",
                        weight_mbps=MBPS_PER_POP_CELL,
                        cluster=assign_cluster(lat, lon, clusters) or "unclustered",
                    ))
                lon += step_lon
            lat += step_lat
        if sites:
            return sites, "population"

    # uniform fallback — nominal sites, honestly labeled
    w, s, e, n = _aoi_extent()
    sites = []
    i = 0
    lat = s
    while lat <= n:
        lon = w
        while lon <= e:
            i += 1
            sites.append(DemandSite(
                id=f"uniform-{i}", lat=lat, lon=lon, kind="population_cell",
                weight_mbps=MBPS_PER_POP_CELL,
                cluster=assign_cluster(lat, lon, clusters) or "unclustered",
            ))
            lon += (e - w) / 6
        lat += (n - s) / 6
    return sites, "uniform"


# --- aggregation ---------------------------------------------------------------

def cluster_demand(
    curve: TimeProfile | list[float],
    tech_places_counts: dict[str, int],
    population_weights: dict[str, float],
    class_multipliers: dict[str, float] | None = None,
    tourism_multiplier: bool = False,
) -> dict[str, list[float]]:
    """Per-cluster hourly demand_mbps from (POI counts, population weights).

    Documented assumptions: 0.5 Mbps per POI peak, 0.15 Mbps per populated
    cell; the time profile multiplies the peak shape. ``class_multipliers``
    (from a preset's demand_class_weights) reweight POI classes;
    ``tourism_multiplier`` applies the 1.5x Dec–Feb tourism factor to
    tourism-class POI counts. Clusters present in either input appear in the
    output; clusters absent from both are omitted (never padded with zeros
    pretending data exists).
    """
    mult = class_multipliers or {}
    multipliers = curve.multipliers if isinstance(curve, TimeProfile) else curve
    counts = {k: 0 for k in set(tech_places_counts) | set(population_weights)}
    counts.update(tech_places_counts)
    out: dict[str, list[float]] = {}
    for name, poi_count in counts.items():
        pop_w = population_weights.get(name, 0.0)
        peak = (MBPS_PER_POI_PEAK * poi_count * mult.get(name, 1.0)
                + MBPS_PER_POP_CELL * pop_w)
        if tourism_multiplier:
            peak *= TOURISM_SEASON_MULTIPLIER
        out[name] = [round(peak * m, 3) for m in multipliers]
    return out


def demand_by_hour(
    preset_id: str,
    curve_id: str,
    cluster_assignments: list[tuple[str, str, bool]] | None = None,
    sites: list[DemandSite] | None = None,
) -> dict:
    """Hourly per-cluster demand for a preset + time profile.

    ``cluster_assignments``: [(cluster, poi_class_or_'', is_tourism)] per POI;
    ``sites``: full demand sites (population cells included). Either input
    works; ``sites`` is the router path. Preset class multipliers come from
    presets.PRESETS. Returns {cluster: demand_mbps_by_hour[24]} plus
    ``total_by_hour`` in the ``_summary`` key of the returned dict.
    """
    from asuncion_mesh.presets import PRESETS

    preset = PRESETS.get(preset_id)
    class_mult = preset.demand_class_weights if preset else {}
    tourism = curve_id == "tourism_season"

    if sites is None:
        sites, basis = build_demand_sites()
    else:
        basis = "provided"

    by_cluster_counts: dict[str, float] = {}
    pop_by_cluster: dict[str, float] = {}
    for s in sites:
        if s.kind == "population_cell":
            pop_by_cluster[s.cluster] = pop_by_cluster.get(s.cluster, 0.0) + 1.0
        else:
            m = class_mult.get(s.poi_class, 1.0)
            if tourism and s.tourism:
                m *= TOURISM_SEASON_MULTIPLIER
            by_cluster_counts[s.cluster] = (
                by_cluster_counts.get(s.cluster, 0.0) + MBPS_PER_POI_PEAK * m)

    multipliers = TIME_PROFILES[curve_id].multipliers
    clusters = set(by_cluster_counts) | set(pop_by_cluster)
    out: dict[str, list[float]] = {}
    for name in sorted(clusters):
        peak = by_cluster_counts.get(name, 0.0) + (
            MBPS_PER_POP_CELL * pop_by_cluster.get(name, 0.0))
        out[name] = [round(peak * m, 3) for m in multipliers]
    total = [round(sum(c[h] for c in out.values()), 3) for h in range(24)]
    return {"clusters": out, "total_by_hour": total, "basis": basis}
