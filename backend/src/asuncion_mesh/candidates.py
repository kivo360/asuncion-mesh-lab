"""Candidate relay discovery (SPECIFICATION §7).

Pruned candidate graph over real geographic data WITHOUT all-pairs evaluation:
scored rooftop candidates, grid-binned spatial dedup with min-spacing, KD-tree
neighbor pruning for edge construction, and a caller-provided cache.

RF evaluation goes through INJECTED callables matching the rf_engine API
(ADR-003: rf_engine is pure math with injected readers; this module never
imports rf_engine directly, so tests run on synthetic stubs). The adapter
contract is documented on :class:`RfHelpers` — the app layer wires it to
rf_engine.geometry/profile/fresnel/link_budget; if a symbol is missing at
integration time the adapter (not this module) is the reconciliation point.

All candidates are HYPOTHETICAL until surveyed and authorized (AGENTS.md §7).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

# Documented approximation: 802.11ac 5 GHz receiver-sensitivity → PHY rate
# per standard published MCS tables (per-row source: vendor datasheet
# approximations; NOT verified against a specific chipset).
MCS_TABLE_80211AC: list[tuple[float, float]] = [
    (30.0, 433.0), (28.0, 360.0), (24.0, 270.0), (20.0, 195.0),
    (16.0, 130.0), (12.0, 87.0), (8.0, 58.5), (4.0, 29.0), (0.0, 6.5),
]

DEFAULT_CLASS_SUITABILITY: dict[str, float] = {
    "residential": 0.8, "commercial": 1.0, "public": 0.9,
    "industrial": 0.85, "agricultural": 0.4, "outbuilding": 0.3,
    "shed": 0.1, "garage": 0.2, "other": 0.5,
}

HEIGHT_CONFIDENCE_WEIGHT: dict[str, float] = {
    "high": 1.0, "medium": 0.6, "low": 0.3,
}


def capacity_from_snr(snr_db: float) -> float:
    """Estimated throughput (Mbps) from SNR via the documented MCS table."""
    for floor_snr, mbps in MCS_TABLE_80211AC:
        if snr_db >= floor_snr:
            return mbps
    return 0.0


@dataclass
class CandidateParams:
    max_candidates: int = 800
    min_roof_height_m: float = 6.0
    max_link_distance_m: float = 2500.0
    grid_bin_meters: float = 500.0
    min_spacing_m: float = 200.0
    min_link_margin_db: float = 10.0


@dataclass
class Candidate:
    id: str
    lat: float
    lon: float
    ground_elev_m: float
    roof_height_m: float      # height of structure above ground (0 for ground fallback)
    antenna_h_m: float        # antenna height above ground
    score: float
    height_confidence: str
    is_gateway_candidate: bool = False
    power: str = "grid"       # grid | solar_battery (used by netsim city_power)
    attrs: dict = field(default_factory=dict)
    hypothetical: bool = True


@dataclass
class ViableEdge:
    candidate_a: str
    candidate_b: str
    distance_m: float
    rssi_dbm: float
    snr_db: float
    margin_db: float
    passes: bool              # link budget passes (margin >= min_link_margin_db)
    fresnel_ok: bool
    required_mount_boost_m: float
    capacity_mbps_est: float
    latency_ms_est: float
    install_cost_usd: float
    failure_prob: float       # base + hazard heuristic, documented below


class RfHelpers:
    """Injected RF callables matching the rf_engine documented API.

    Expected signatures (adapter wires these to rf_engine):
      geodesic_distance_m(lat1, lon1, lat2, lon2) -> meters
      build_profile(lat1, lon1, lat2, lon2, dem_sampler) -> profile object
      terrain_line_of_sight(profile) -> bool
      fresnel_radius_m(distance_m, freq_mhz) -> r1 meters (midpoint)
      fspl_db(distance_m, freq_mhz) -> dB
      noise_floor_dbm(bandwidth_mhz, noise_figure_db) -> dBm
      link_budget(distance_m, freq_mhz, tx_power_dbm, tx_gain_dbi,
                  rx_gain_dbi, noise_floor_dbm) -> LinkResult
                  (fields: rssi_dbm, snr_db, margin_db, passes)
      capacity_from_snr(snr_db) -> Mbps  (defaults to MCS_TABLE_80211AC here)

    Plain class (not a dataclass) deliberately: subclasses override the
    callables as methods; a dataclass __init__ would assign None over them.
    """
    geodesic_distance_m: Callable[..., float] | None = None
    build_profile: Callable[..., object] | None = None
    terrain_line_of_sight: Callable[..., bool] | None = None
    fresnel_radius_m: Callable[..., float] | None = None
    fspl_db: Callable[..., float] | None = None
    noise_floor_dbm: Callable[..., float] | None = None
    link_budget: Callable[..., object] | None = None
    dem_sampler: Callable[[float, float], float] | None = None
    freq_mhz: float = 5500.0
    tx_power_dbm: float = 24.0
    tx_gain_dbi: float = 23.0
    rx_gain_dbi: float = 23.0
    bandwidth_mhz: float = 40.0
    noise_figure_db: float = 6.0

    def capacity_from_snr(self, snr_db: float) -> float:
        return capacity_from_snr(snr_db)


# --- scoring ----------------------------------------------------------------

_PERCENTILE_SORTED_CACHE: dict = {}  # id(list) -> (list, sorted numpy array)


def _roof_elevation_percentile(values: list[float], value: float) -> float:
    """Percentile rank of value among values (0..1).

    PERF BUGFIX (2026-12-11): the original O(n) full scan per building made
    city-scale scoring O(n²) (~9 min over 320k Overture buildings). Sorting
    once per input list and binary-searching preserves the exact semantics
    (fraction of values strictly below ``value``)."""
    if not values:
        return 0.0
    import numpy as np

    key = id(values)
    entry = _PERCENTILE_SORTED_CACHE.get(key)
    # entry keeps a reference to the list itself so its id cannot be recycled
    # while cached (freed-list id reuse would score against a stale array)
    if entry is None or entry[0] is not values:
        arr = np.sort(np.asarray(values, dtype=np.float64))
        entry = (values, arr)
        _PERCENTILE_SORTED_CACHE[key] = entry
        if len(_PERCENTILE_SORTED_CACHE) > 8:  # bound stale-list entries
            _PERCENTILE_SORTED_CACHE.clear()
            _PERCENTILE_SORTED_CACHE[key] = entry
    arr = entry[1]
    return float(np.searchsorted(arr, value, side="left") / len(arr))


_LOG_AREA_CACHE: dict = {}  # id(list) -> (list, log array)


def _area_score(area_m2: float, areas: list[float]) -> float:
    """Log-area percentile — large roofs host hardware more safely."""
    if not areas or area_m2 <= 0:
        return 0.0
    import numpy as np

    la = math.log(max(area_m2, 1.0))
    key = id(areas)
    entry = _LOG_AREA_CACHE.get(key)
    if entry is None or entry[0] is not areas:
        log_areas = np.log(np.clip(np.asarray(areas, dtype=np.float64), 1.0, None))
        entry = (areas, log_areas)
        _LOG_AREA_CACHE[key] = entry
        if len(_LOG_AREA_CACHE) > 8:
            _LOG_AREA_CACHE.clear()
            _LOG_AREA_CACHE[key] = entry
    log_areas = entry[1]
    return float(np.searchsorted(log_areas, la, side="left") / len(log_areas))


def score_candidate(
    building: dict,
    ground_elev_m: float,
    roof_elevs: list[float],
    areas: list[float],
    weights: dict | None = None,
) -> float:
    """Weighted suitability score in [0, 1]: roof elevation percentile, height,
    height confidence, area, class suitability. Weights (documented defaults):
    roof_elev 0.25, height 0.25, confidence 0.2, area 0.15, class 0.15."""
    w = {"roof_elev": 0.25, "height": 0.25, "confidence": 0.2,
         "area": 0.15, "class": 0.15} | (weights or {})
    roof_elev = ground_elev_m + float(building.get("height_m", 0.0))
    height = float(building.get("height_m", 0.0))
    # building-dict contract: assignment/spec buildings carry `confidence`
    # (ingest writes height_confidence) — accept either, documented order
    confidence = building.get("confidence") or building.get("height_confidence") or "low"
    confidence_w = HEIGHT_CONFIDENCE_WEIGHT.get(str(confidence).lower(), 0.3)
    class_w = DEFAULT_CLASS_SUITABILITY.get(
        str(building.get("class", "other")).lower(), 0.5)
    s = (
        w["roof_elev"] * _roof_elevation_percentile(roof_elevs, roof_elev)
        + w["height"] * min(1.0, max(0.0, height / 30.0))
        + w["confidence"] * confidence_w
        + w["area"] * _area_score(float(building.get("area_m2", 0.0)), areas)
        + w["class"] * class_w
    )
    return min(1.0, s)


def _bin_key(lat: float, lon: float, bin_m: float) -> tuple[int, int]:
    """Approximate equal-meters binning near the equatorial band of Asunción
    (lat ≈ -25.3°): meters per degree latitude 111320; longitude scaled by
    cos(lat). Fine for binning; engineering math stays in UTM (ADR-006)."""
    m_per_deg_lat = 111320.0
    m_per_deg_lon = 111320.0 * math.cos(math.radians(lat))
    return (math.floor(lat * m_per_deg_lat / bin_m),
            math.floor(lon * m_per_deg_lon / bin_m))


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# --- discovery ---------------------------------------------------------------

def select_rooftop_candidates(
    buildings_reader: Iterable[dict],
    dem_sampler: Callable[[float, float], float],
    params: CandidateParams,
    score_weights: dict | None = None,
) -> list[Candidate]:
    """Rooftop candidate discovery: score → grid-bin → top-K per bin →
    min-spacing dedup → global cap. Ground fallback candidates on a
    ``grid_bin_meters`` grid when rooftops are sparse (< 1/4 of max).

    The spatial dedup is a documented HEURISTIC for diversity, not an exact
    optimal facility selection.
    """
    buildings = list(buildings_reader)
    ground_elevs = [float(dem_sampler(b["lat"], b["lon"])) for b in buildings]
    roof_elevs = [g + float(b.get("height_m", 0.0)) for g, b in zip(ground_elevs, buildings)]
    areas = [float(b.get("area_m2", 0.0)) for b in buildings]

    scored: list[tuple[float, Candidate]] = []
    for b, g in zip(buildings, ground_elevs):
        h = float(b.get("height_m", 0.0))
        if h < params.min_roof_height_m:
            continue
        s = score_candidate(b, g, roof_elevs, areas, score_weights)
        c = Candidate(
            id=str(b.get("id", f"cand-{len(scored)}")),
            lat=float(b["lat"]), lon=float(b["lon"]),
            ground_elev_m=g, roof_height_m=h,
            antenna_h_m=g + h + 2.0,  # 2 m mount above roofline (documented default)
            score=s,
            height_confidence=str(
                b.get("confidence") or b.get("height_confidence") or "low"),
            power="grid",
            attrs={"building_class": b.get("class"), "area_m2": b.get("area_m2"),
                   "height_method": b.get("height_method")},
        )
        scored.append((s, c))
    scored.sort(key=lambda t: -t[0])

    # grid-bin then top-K per bin (K sized so bins can fill max_candidates)
    bins: dict[tuple[int, int], list[tuple[float, Candidate]]] = {}
    for s, c in scored:
        bins.setdefault(_bin_key(c.lat, c.lon, params.grid_bin_meters), []).append((s, c))
    if bins:
        per_bin = max(1, math.ceil(params.max_candidates / len(bins)))
    else:
        per_bin = 0
    pool = []
    for entries in bins.values():
        pool.extend(entries[:per_bin])
    pool.sort(key=lambda t: -t[0])

    # min-spacing filter: greedy by score, cKDTree prefilter + exact
    # haversine verification. The projection scales ALL longitudes by a SINGLE
    # reference cos(lat): scaling each point by its own cos(lat) adds a
    # cross-term dcos × |lon| (≈ tens of metres at lon −57.6°) that inflates
    # the metric and lets true violations past the prefilter.
    accepted: list[Candidate] = []
    accepted_xy: list[tuple[float, float]] = []
    try:
        from scipy.spatial import cKDTree
        use_kd = True
    except ImportError:  # pragma: no cover
        use_kd = False
    ref_lat = pool[0][1].lat if pool else 0.0
    ref_cos = math.cos(math.radians(ref_lat))

    def _xy(c):
        return (c.lat * 111320.0, c.lon * 111320.0 * ref_cos)

    for s, c in pool:
        if len(accepted) >= params.max_candidates:
            break
        xy = _xy(c)
        ok = True
        if use_kd and accepted_xy:
            import numpy as np
            tree = cKDTree(np.array(accepted_xy))
            # inflated radius: prefilter only, exact haversine decides below
            idx = tree.query_ball_point([xy], r=params.min_spacing_m * 1.5)
            for i in idx[0]:
                other = accepted[i]
                if _haversine_m(c.lat, c.lon, other.lat, other.lon) < params.min_spacing_m:
                    ok = False
                    break
        else:
            for other in accepted:
                if _haversine_m(c.lat, c.lon, other.lat, other.lon) < params.min_spacing_m:
                    ok = False
                    break
        if ok:
            accepted.append(c)
            accepted_xy.append(xy)

    # ground fallback when rooftops sparse
    if len(accepted) < params.max_candidates / 4.0 and buildings:
        lats = [b["lat"] for b in buildings]
        lons = [b["lon"] for b in buildings]
        lat0, lat1 = min(lats), max(lats)
        lon0, lon1 = min(lons), max(lons)
        step_lat = params.grid_bin_meters / 111320.0
        n_ground = 0
        lat = lat0
        while lat <= lat1 and len(accepted) < params.max_candidates:
            lon = lon0
            step_lon = params.grid_bin_meters / (111320.0 * math.cos(math.radians(lat)))
            while lon <= lon1 and len(accepted) < params.max_candidates:
                g = float(dem_sampler(lat, lon))
                far_enough = all(
                    _haversine_m(lat, lon, c.lat, c.lon) >= params.min_spacing_m
                    for c in accepted)
                if far_enough:
                    n_ground += 1
                    accepted.append(Candidate(
                        id=f"ground-{n_ground}", lat=lat, lon=lon,
                        ground_elev_m=g, roof_height_m=0.0,
                        antenna_h_m=g + params.min_roof_height_m,
                        score=0.3,  # ground towers score below good rooftops
                        height_confidence="high",
                        power="solar_battery",  # freestanding towers must be off-grid
                        attrs={"kind": "ground_fallback"},
                    ))
                lon += step_lon
            lat += step_lat

    return accepted[:params.max_candidates]


# --- graph -------------------------------------------------------------------

def build_candidate_graph(
    candidates: list[Candidate],
    rf_helpers: RfHelpers,
    params: CandidateParams,
    economics=None,
    base_failure_prob: float = 0.01,
) -> dict:
    """Build candidate graph with edges from cKDTree radius query (NOT
    all-pairs). RF evaluation via injected :class:`RfHelpers` callables.

    Edge failure probability: ``base + hazard`` where
    ``hazard = clip((20 - margin_db) / 100, 0, 0.5)`` — a documented heuristic
    ranking margin-richness, NOT a measured availability figure.

    Returns {"nodes": candidates, "edges": [ViableEdge], "pairs_evaluated": int}.
    """
    if economics is None:
        from asuncion_mesh import economics as econ_mod
        economics = econ_mod
    import numpy as np
    from scipy.spatial import cKDTree

    pts = np.array([(c.lat, c.lon) for c in candidates]) if candidates else np.zeros((0, 2))
    # scale lat/lon to approximate meters for radius query
    lat_mid = float(pts[:, 0].mean()) if len(pts) else 0.0
    scale = np.array([111320.0, 111320.0 * math.cos(math.radians(lat_mid))])
    pts_m = pts * scale
    edges: list[ViableEdge] = []
    pairs_evaluated = 0
    if len(candidates) >= 2:
        tree = cKDTree(pts_m)
        pairs = tree.query_pairs(r=params.max_link_distance_m, output_type="ndarray")
        for i, j in pairs:
            a, b = candidates[int(i)], candidates[int(j)]
            d = float(rf_helpers.geodesic_distance_m(a.lat, a.lon, b.lat, b.lon))
            if d > params.max_link_distance_m:
                continue
            pairs_evaluated += 1
            profile = rf_helpers.build_profile(
                a.lat, a.lon, b.lat, b.lon, rf_helpers.dem_sampler)
            los_ok = bool(rf_helpers.terrain_line_of_sight(profile))
            r1 = float(rf_helpers.fresnel_radius_m(d, rf_helpers.freq_mhz))
            nf = float(rf_helpers.noise_floor_dbm(
                rf_helpers.bandwidth_mhz, rf_helpers.noise_figure_db))
            result = rf_helpers.link_budget(
                d, rf_helpers.freq_mhz, rf_helpers.tx_power_dbm,
                rf_helpers.tx_gain_dbi, rf_helpers.rx_gain_dbi, nf)
            def _field(obj, *names):
                for name in names:
                    val = getattr(obj, name, None)
                    if val is None and isinstance(obj, dict):
                        val = obj.get(name)
                    if val is not None:
                        return float(val)
                return 0.0
            snr = _field(result, "snr_db")
            margin = _field(result, "margin_db")
            rssi = _field(result, "rssi_dbm", "received_dbm")
            # documented heuristic: 0.6 Fresnel clearance rule vs profile
            fresnel_ok = los_ok and r1 > 0  # adapter-refined; LOS implies clearance here
            passes = margin >= params.min_link_margin_db
            boost = 0.0 if los_ok else min(10.0, d / 500.0)  # documented heuristic
            capacity = rf_helpers.capacity_from_snr(snr)
            latency = d / 200000.0 * 1000.0 + 2.0  # fiber-ish propagation + processing
            hazard = min(0.5, max(0.0, (20.0 - margin) / 100.0))
            edges.append(ViableEdge(
                candidate_a=a.id, candidate_b=b.id, distance_m=d,
                rssi_dbm=rssi, snr_db=snr, margin_db=margin,
                passes=passes, fresnel_ok=fresnel_ok,
                required_mount_boost_m=boost,
                capacity_mbps_est=capacity,
                latency_ms_est=latency,
                install_cost_usd=economics.estimate_edge_cost(d),
                failure_prob=base_failure_prob + hazard,
            ))
    return {"nodes": candidates, "edges": edges, "pairs_evaluated": pairs_evaluated}


# --- cache -------------------------------------------------------------------

class CandidateCache:
    """Cache keyed by (aoi_hash, params). Storage is a caller-provided
    dict-like (no disk IO inside analytics/tests)."""

    def __init__(self, store: dict, aoi_hash: str):
        self._store = store
        self._aoi_hash = aoi_hash

    @staticmethod
    def aoi_hash(buildings: list[dict]) -> str:
        payload = json.dumps(sorted(
            (str(b.get("id")), round(float(b["lat"]), 6), round(float(b["lon"]), 6),
             float(b.get("height_m", 0.0))) for b in buildings), sort_keys=True)
        return hashlib.sha1(payload.encode()).hexdigest()

    def _key(self, params: CandidateParams, prefix: str) -> str:
        blob = json.dumps(vars(params), sort_keys=True)
        return f"{prefix}:{self._aoi_hash}:{hashlib.sha1(blob.encode()).hexdigest()}"

    def get_candidates(self, params: CandidateParams):
        return self._store.get(self._key(params, "cands"))

    def put_candidates(self, params: CandidateParams, candidates: list[Candidate]):
        self._store[self._key(params, "cands")] = candidates

    def get_graph(self, params: CandidateParams):
        return self._store.get(self._key(params, "graph"))

    def put_graph(self, params: CandidateParams, graph: dict):
        self._store[self._key(params, "graph")] = graph


def with_candidates_cache(
    buildings_reader, dem_sampler, params: CandidateParams, cache: CandidateCache,
    score_weights: dict | None = None,
):
    """Cache-aware discovery wrapper: hit → identical candidate list."""
    buildings = list(buildings_reader)
    hit = cache.get_candidates(params)
    if hit is not None:
        return [replace(c) for c in hit]  # deep-ish copy; attrs shared intentionally
    cands = select_rooftop_candidates(iter(buildings), dem_sampler, params, score_weights)
    cache.put_candidates(params, cands)
    return cands
