"""Planning endpoints: candidate graph, topology optimization, network and
blackout simulation, cost summaries, and project exports.

All candidates are HYPOTHETICAL until surveyed (AGENTS.md §7). All RF,
simulation and cost values are MODELED estimates with the method names
reporting what actually ran; failures are structured errors, never
fabricated fallbacks.
"""

from __future__ import annotations

import csv
import io
import math
from itertools import pairwise
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator

from asuncion_mesh import candidates as cand_mod
from asuncion_mesh import economics, energy, netsim, optimizer
from asuncion_mesh.geo_readers import RfAdapter, get_population

router = APIRouter(tags=["planning"])

DEFAULT_NODE_COST_USD = 150.0  # documented default (models.DEFAULT_NODE_PARAMS)

# Feasibility: Silvio Pettirossi international airport reference point.
AIRPORT_LAT, AIRPORT_LON = -25.2400, -57.5200
# Restricted land-use classes (OSM landuse values we treat as no-go).
RESTRICTED_LANDUSE = {"industrial", "quarry", "landfill", "military", "aerodrome"}

_landuse_cache: dict = {}


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _landuse_index() -> list | None:
    """Cached OSM landuse polygons from data/processed/landuse.geojsonl —
    ONLY a locally cached file is used; this module never downloads OSM.
    None when no cached land-use data exists (land_use_ok reported null)."""
    if "polys" not in _landuse_cache:
        from shapely.geometry import shape

        from asuncion_mesh import config

        path = config.PROCESSED_ROOT / "landuse.geojsonl"
        polys = []
        if path.exists():
            import json

            with open(path) as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    props = rec.get("properties") or {}
                    polys.append((
                        shape(rec["geometry"]),
                        str(props.get("landuse", props.get("class", ""))).lower(),
                    ))
        _landuse_cache["polys"] = polys or None
    return _landuse_cache["polys"]


def _feasibility(lat: float, lon: float, aviation_radius_m: float) -> dict:
    """Install-feasibility screen for a hypothetical candidate site.
    permission_required is ALWAYS true (AGENTS.md §7: hypothetical until
    surveyed and authorized). land_use_ok/power_available are null when the
    corresponding data is absent — honest unknowns, never guessed."""
    from shapely.geometry import Point

    dist = _haversine_m(lat, lon, AIRPORT_LAT, AIRPORT_LON)
    aviation_zone = dist <= aviation_radius_m
    land_use_ok = None
    polys = _landuse_index()
    if polys is not None:
        pt = Point(lon, lat)
        land_use_ok = not any(
            poly.covers(pt) and cls in RESTRICTED_LANDUSE for poly, cls in polys)
    notes = []
    if aviation_zone:
        notes.append(
            f"inside {aviation_radius_m / 1000:.0f} km aviation zone of Silvio "
            "Pettirossi (modeled haversine distance)")
    if land_use_ok is False:
        notes.append("inside a restricted land-use polygon (cached OSM landuse)")
    if land_use_ok is None:
        notes.append("land-use check unavailable: no cached landuse data "
                     "(null = unknown, not cleared)")
    notes.append("power availability unverified (null = unknown)")
    notes.append("permission required: hypothetical site until surveyed "
                 "and authorized")
    return {
        "permission_required": True,
        "land_use_ok": land_use_ok,
        "aviation_zone": aviation_zone,
        "power_available": None,
        "aviation_distance_m": round(dist, 1),
        "constraint_note": "; ".join(notes),
    }


_demand_cache: dict = {}


def _demand_sites_cached():
    """Cached demand sites (separate from install candidates) with an honest
    basis label: tech_ecosystem → population → uniform."""
    if "sites" not in _demand_cache:
        from asuncion_mesh.demand import build_clusters, build_demand_sites

        clusters, cluster_basis = build_clusters()
        sites, basis = build_demand_sites(clusters=clusters)
        _demand_cache["sites"] = sites
        _demand_cache["basis"] = basis
        _demand_cache["cluster_basis"] = cluster_basis
    return _demand_cache["sites"], _demand_cache["basis"]


def _demand_mass_per_node(g, sites, serve_radius_m: float = 600.0) -> dict:
    """Demand mass per candidate node: Σ weight of demand sites within
    serve_radius_m (default 600 m, documented). Used by the bbox area-plan
    path to make coverage/densification follow LOCAL demand."""
    import numpy as np
    from scipy.spatial import cKDTree

    nodes = sorted(g.nodes)
    if not nodes or not sites:
        return {n: 0.0 for n in nodes}
    coords = np.array([(float(g.nodes[n]["lat"]), float(g.nodes[n]["lon"]))
                       for n in nodes])
    lat_mid = float(coords[:, 0].mean())
    scale = [111320.0, 111320.0 * math.cos(math.radians(lat_mid))]
    tree = cKDTree(coords * scale)
    pts = np.array([(s.lat * scale[0], s.lon * scale[1]) for s in sites])
    mass = {n: 0.0 for n in nodes}
    for s, idx in zip(sites, tree.query_ball_point(pts, r=serve_radius_m)):
        for i in idx:
            mass[nodes[i]] += s.weight_mbps
    return mass


def _area_coverage_pct(selected: set[str], g, area_sites,
                       serve_radius_m: float = 600.0) -> float:
    """Demand-weighted coverage 0-100 within the scoped area: share of area
    demand mass within serve_radius_m of any selected node. MODELED coverage,
    not measured."""
    import numpy as np
    from scipy.spatial import cKDTree

    if not area_sites:
        return 0.0
    total = sum(s.weight_mbps for s in area_sites)
    if total <= 0 or not selected:
        return 0.0
    sel = [n for n in selected if n in g]
    if not sel:
        return 0.0
    coords = np.array([(float(g.nodes[n]["lat"]), float(g.nodes[n]["lon"]))
                       for n in sel])
    lat_mid = float(coords[:, 0].mean())
    scale = [111320.0, 111320.0 * math.cos(math.radians(lat_mid))]
    tree = cKDTree(coords * scale)
    pts = np.array([(s.lat * scale[0], s.lon * scale[1]) for s in area_sites])
    idx_sets = tree.query_ball_point(pts, r=serve_radius_m)
    covered = sum(s.weight_mbps for s, idx in zip(area_sites, idx_sets)
                  if len(idx) > 0)
    return round(covered / total * 100.0, 2)


def _install_demand_summary(install_ids: list[str]) -> dict:
    """Install-vs-demand separation: where we COULD BUILD vs what we SERVE."""
    sites, basis = _demand_sites_cached()
    kinds: dict[str, int] = {}
    for s in sites:
        k = "poi" if s.kind != "population_cell" else "population_cell"
        kinds[k] = kinds.get(k, 0) + 1
    return {
        "install_sites": {
            "count": len(install_ids),
            "kind": "candidate_install_sites",
            "hypothetical": True,
            "note": "install candidates are HYPOTHETICAL until surveyed",
        },
        "demand_sites": {
            "count": len(sites),
            "basis": basis,
            "kind_counts": kinds,
            "note": "demand sites are modeling constructs (documented "
                    "assumptions), separate from install candidates",
        },
    }


# --- candidate graph cache (module-level, keyed by params tuple) -------------

_graph_cache: dict[tuple, dict] = {}


def get_candidate_graph(
    max_candidates: int, min_margin_db: float, max_link_distance_m: float
) -> dict:
    from asuncion_mesh import config
    from asuncion_mesh.geo_readers import get_buildings

    key = (max_candidates, round(min_margin_db, 2), round(max_link_distance_m, 1),
           str(config.BUILDINGS_PARQUET))
    if key in _graph_cache:
        return _graph_cache[key]

    params = cand_mod.CandidateParams(
        max_candidates=max_candidates,
        min_link_margin_db=min_margin_db,
        max_link_distance_m=max_link_distance_m,
    )
    adapter = RfAdapter()
    helpers = adapter.as_helpers(freq_mhz=5500.0)
    cands = cand_mod.select_rooftop_candidates(
        get_buildings().as_dicts(), adapter.dem_sampler, params)
    graph = cand_mod.build_candidate_graph(cands, helpers, params)
    _graph_cache.clear()  # one live param set at a time keeps memory bounded
    _graph_cache[key] = graph
    return graph


def _population_weights(cands: list) -> tuple[dict[str, float], str]:
    """Population proxy weight per candidate (0..1, documented ADR-010 proxy):
    sampled from population.tif and clipped at its 95th percentile; falls back
    to the candidate suitability score when the raster is unavailable."""
    import numpy as np

    try:
        pop = get_population()
    except Exception:  # noqa: BLE001 — missing/unreadable raster = honest absence
        pop = None
    if pop is None:
        return ({c.id: max(0.05, c.score) for c in cands},
                "population weights: candidate score proxy (population.tif not available)")
    vals = []
    for c in cands:
        v = pop.sample(c.lat, c.lon)
        vals.append(max(0.0, float(v)) if v is not None else 0.0)
    arr = np.array(vals)
    hi = float(np.percentile(arr, 95))
    if hi <= 0:
        return ({c.id: max(0.05, c.score) for c in cands},
                "population weights: candidate score proxy (population raster all-zero)")
    weights = {c.id: round(float(min(1.0, v / hi)), 4) if v > 0 else 0.05
               for c, v in zip(cands, vals)}
    return weights, "population weights: population.tif / 95th-percentile, clipped [0,1]"


def _networkx_graph(graph_data: dict) -> Any:
    weights, _ = _population_weights(graph_data["nodes"])
    node_attrs = {
        c.id: {"node_cost_usd": DEFAULT_NODE_COST_USD, "power_watts": 8.0,
               "population_weight": weights.get(c.id, 0.05)}
        for c in graph_data["nodes"]
    }
    return optimizer.graph_from_candidate_data(graph_data, node_attrs)


def _connect_components(h, selected: set[str], constraints, budget: float):
    """Bridge disconnected selected components with their cheapest shortest
    paths (Steiner-style connector relays, documented heuristic). Returns
    (selected, edges, n_connectors_added)."""
    import networkx as nx

    edges = optimizer.build_topology(h, selected, constraints)
    added = 0
    for _ in range(32):
        sub = h.subgraph(selected)
        comps = list(nx.connected_components(sub))
        if len(comps) <= 1:
            break
        best = None
        for i in range(len(comps)):
            for j in range(i + 1, len(comps)):
                for a in comps[i]:
                    for b in comps[j]:
                        try:
                            path = nx.shortest_path(h, a, b, weight="install_cost_usd")
                        except nx.NetworkXNoPath:
                            continue
                        cost = sum(h[u][v].get("install_cost_usd", 0.0)
                                   for u, v in pairwise(path))
                        if best is None or cost < best[0]:
                            best = (cost, path)
        if best is None:
            break
        cost, path = best
        selected |= set(path)
        edges = optimizer.build_topology(h, selected, constraints)
        added += 1
        del cost, budget
    return selected, edges, added


def _edge_dict(e: cand_mod.ViableEdge) -> dict:
    return {
        "a": e.candidate_a, "b": e.candidate_b, "distance_m": e.distance_m,
        "rssi_dbm": e.rssi_dbm, "snr_db": e.snr_db, "margin_db": e.margin_db,
        "passes": e.passes, "fresnel_ok": e.fresnel_ok,
        "capacity_mbps": e.capacity_mbps_est, "latency_ms": e.latency_ms_est,
        "install_cost_usd": e.install_cost_usd, "failure_prob": e.failure_prob,
    }


@router.get("/candidates")
def list_candidates(
    max_candidates: int = Query(default=800, ge=1, le=2000),
    min_margin_db: float = Query(default=10.0, ge=0, le=40),
    max_link_distance_m: float = Query(default=2500.0, ge=100, le=20000),
    aviation_radius_m: float = Query(default=6000.0, ge=0, le=30000),
) -> dict:
    graph = get_candidate_graph(max_candidates, min_margin_db, max_link_distance_m)
    return {
        "candidates": [
            {
                "id": c.id, "lat": c.lat, "lon": c.lon,
                "ground_elev_m": c.ground_elev_m, "roof_height_m": c.roof_height_m,
                # candidate.antenna_h_m is an ASL total (ground + roof + mount):
                # report mount (above ground) and ASL separately, no double count
                "mount_height_m": round(c.antenna_h_m - c.ground_elev_m, 2),
                "height_asl_m": round(c.antenna_h_m, 2),
                "score": c.score,
                "height_confidence": c.height_confidence,
                "hypothetical": c.hypothetical,
                "feasibility": _feasibility(c.lat, c.lon, aviation_radius_m),
            }
            for c in graph["nodes"]
        ],
        "edges": [_edge_dict(e) for e in graph["edges"]],
        "stats": {
            "candidate_count": len(graph["nodes"]),
            "edge_count": len(graph["edges"]),
            "passing_edges": sum(1 for e in graph["edges"] if e.passes),
            "computed_pairs": graph["pairs_evaluated"],
        },
    }


# --- optimize ----------------------------------------------------------------


class OptimizeRequest(BaseModel):
    strategy: Literal["greedy", "mst", "set_cover", "mip"]
    budget_usd: float = Field(ge=0)
    gateway_count: int = Field(default=2, ge=1, le=50)
    min_link_margin_db: float = Field(default=10.0, ge=0, le=40)
    max_relays: int = Field(default=60, ge=1, le=500)
    required_redundancy: int = Field(default=1, ge=1, le=3)
    seed: int = 7
    mip: bool = False
    preset: str | None = None
    bbox: list[float] | None = None
    aviation_radius_m: float = Field(default=6000.0, ge=0, le=30000)


def _bbox_filter(graph: dict, bbox: list[float]) -> dict:
    """Hard spatial filter: only candidates inside bbox [W,S,E,N]
    participate; edges kept only when both endpoints survive."""
    w, s, e, n = bbox
    keep = {c.id for c in graph["nodes"]
            if w <= c.lon <= e and s <= c.lat <= n}
    return {
        "nodes": [c for c in graph["nodes"] if c.id in keep],
        "edges": [ed for ed in graph["edges"]
                  if ed.candidate_a in keep and ed.candidate_b in keep],
        "pairs_evaluated": graph.get("pairs_evaluated", 0),
    }


def _bom_summary(selected_ids: list[str], graph: dict) -> dict:
    """Aggregated first-year BOM across the selected nodes (approximate
    street-price ESTIMATES; powers 'what parts do I need for THIS area')."""
    from asuncion_mesh.hardware_catalog import default_catalog

    hardware = default_catalog()[0]
    by_id = {c.id: c for c in graph["nodes"]}
    agg: dict[tuple[str, str, float], dict] = {}
    total = 0.0
    for nid in selected_ids:
        c = by_id.get(nid)
        solar = 120.0 if getattr(c, "power", "grid") == "solar_battery" else 0.0
        bom = economics.estimate_node_bom(
            {"radio_count": 1, "solar_watts": solar, "battery_wh": 600.0 if solar else 0.0},
            hardware)
        for ln in bom.lines:
            key = (ln.item, ln.category, ln.unit_cost_usd)
            entry = agg.setdefault(key, {"item": ln.item, "category": ln.category,
                                         "qty": 0.0,
                                         "unit_cost_usd": ln.unit_cost_usd,
                                         "subtotal_usd": 0.0})
            entry["qty"] += ln.qty
            entry["subtotal_usd"] += ln.subtotal_usd
        total += bom.total_first_year_usd
    return {
        "bom": [
            {"item": e["item"], "category": e["category"],
             "qty": round(e["qty"], 1),
             "unit_cost_usd": round(e["unit_cost_usd"], 2),
             "subtotal_usd": round(e["subtotal_usd"], 2)}
            for e in sorted(agg.values(),
                            key=lambda e: (e["category"], -e["subtotal_usd"]))
        ],
        "total_usd": round(total, 2),
        "total_pyg": round(economics.to_pyg(total), 0),
        "note": "aggregated ESTIMATE from approximate street prices; "
                "verify before procurement",
    }


def _budget_trim(g, selected: set[str], edges: set[tuple[str, str]],
                 facilities: set[str], budget: float, constraints):
    """Drop lowest-score non-facility nodes until the modeled cost fits."""
    def cost(nodes, edge_set):
        c = sum(float(g.nodes[n].get("node_cost_usd", 0.0)) for n in nodes)
        c += sum(g[u][v].get("install_cost_usd", 0.0) for u, v in edge_set)
        return c

    while cost(selected, edges) > budget and len(selected) > len(facilities):
        drop = min((n for n in selected - facilities),
                   key=lambda n: g.nodes[n].get("score", 0.0), default=None)
        if drop is None:
            break
        selected = selected - {drop}
        edges = optimizer.build_topology(g, selected, constraints)
    return selected, edges


def _densify_under_budget(h, selected: set[str], budget: float,
                          constraints, max_total: int):
    """Grow the deployment with the highest-score remaining candidates (each
    kept only if the resulting MST topology fits the budget) until the budget
    or the relay cap is reached. Documented DENSIFICATION HEURISTIC on top of
    the coverage selection — selection size grows monotonically with budget."""
    edges = optimizer.build_topology(h, selected, constraints)

    def cost(nodes, edge_set):
        c = sum(float(h.nodes[n].get("node_cost_usd", 0.0)) for n in nodes)
        c += sum(h[u][v].get("install_cost_usd", 0.0) for u, v in edge_set)
        return c

    ranked = sorted(set(h.nodes) - selected,
                    key=lambda n: (-h.nodes[n].get("score", 0.0), n))
    for n in ranked:
        if len(selected) >= max_total:
            break
        trial_nodes = selected | {n}
        trial_edges = optimizer.build_topology(h, trial_nodes, constraints)
        if cost(trial_nodes, trial_edges) <= budget:
            selected, edges = trial_nodes, trial_edges
    return selected, edges


@router.post("/optimize")
def optimize(req: OptimizeRequest) -> dict:
    preset_applied = None
    margin = req.min_link_margin_db
    max_dist = 2500.0
    redundancy = req.required_redundancy
    gateways = req.gateway_count
    if req.preset is not None:
        from asuncion_mesh import presets as preset_mod

        try:
            resolved = preset_mod.apply_preset(
                {"min_link_margin_db": req.min_link_margin_db,
                 "required_redundancy": req.required_redundancy,
                 "gateway_count": req.gateway_count}, req.preset)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        margin = float(resolved["min_link_margin_db"])
        max_dist = float(resolved["max_link_distance_m"])
        redundancy = int(resolved["required_redundancy"])
        gateways = int(resolved["gateway_count"])
        budget_floor = float(resolved["budget_floor_usd"])
        if budget_floor > req.budget_usd:
            # documented floor: budget below the preset's planning floor is
            # raised, and the raise is reported (never silently applied)
            req.budget_usd = budget_floor
            resolved["_applied"]["budget_usd"] = {"base": None, "preset": budget_floor}
        preset_applied = {
            "preset_id": req.preset,
            "applied": resolved["_applied"],
            "notes": preset_mod.PRESETS[req.preset].notes,
        }
    graph = get_candidate_graph(800, margin, max_dist)
    area_sites: list = []
    if req.bbox is not None:
        if len(req.bbox) != 4:
            raise HTTPException(status_code=422,
                                detail="bbox must be [W,S,E,N]")
        before = len(graph["nodes"])
        graph = _bbox_filter(graph, req.bbox)
        g = _networkx_graph(graph)
        area_filter = {
            "bbox": req.bbox, "candidates_in": len(graph["nodes"]),
            "candidates_total": before, "edges": len(graph["edges"]),
        }
        # AREA PLAN: scope demand sites to the bbox + ~500 m buffer so
        # border coverage counts; candidate node weights become local demand
        # mass (city-wide demand would show zero reachable coverage gain and
        # the greedy would stop at the gateways — degenerate 1-node plans).
        w, s_, e_, n_ = req.bbox
        buf = 500.0 / 111320.0  # ~500 m in degrees latitude
        area_sites = [s for s in _demand_sites_cached()[0]
                      if (w - buf * 1.1) <= s.lon <= (e_ + buf * 1.1)
                      and (s_ - buf) <= s.lat <= (n_ + buf)]
        if area_sites and g.nodes:
            mass = _demand_mass_per_node(g, area_sites)
            total_m = sum(mass.values()) or 1.0
            for nid in g.nodes:
                # coverage objective + densification now follow LOCAL demand
                g.nodes[nid]["population_weight"] = round(
                    mass.get(nid, 0.0) / total_m, 6)
                g.nodes[nid]["score"] = mass.get(nid, 0.0)
    else:
        area_filter = None
        g = _networkx_graph(graph)
    constraints = optimizer.Constraints(
        min_link_margin_db=margin,
        max_relays=req.max_relays,
        required_redundancy=redundancy,
    )
    _, weight_note = _population_weights(graph["nodes"])
    objectives = {optimizer.Objectives.MIN_COST,
                  optimizer.Objectives.MAX_POPULATION_COVERAGE}

    notes: list[str] = []
    if req.strategy in ("greedy", "mip"):
        from asuncion_mesh.optimizer import _filter_graph

        result = optimizer.optimize_deployment(
            g, gateways, req.budget_usd, objectives=objectives,
            constraints=constraints, mip=(req.strategy == "mip"), seed=req.seed,
        )
        method = result.method
        selected_nodes = set(result.selected_nodes)
        selected_edges = {(a, b) for a, b in result.selected_edges}
        # bridge disconnected components with cheapest-path connector relays,
        # then re-fit the budget (connectors never replace facilities)
        # AREA PLAN: run the connect/trim/densify pipeline even for a 1-node
        # selection — a single gateway can 1-hop-cover a small area, but the
        # budget should still densify the plan with demand-ranked nodes
        if len(selected_nodes) > 1 or req.bbox is not None:
            h = _filter_graph(g, constraints)
            facilities = optimizer.greedy_facility_selection(
                h, gateways, constraints)
            sel2, ed2, n_conn = _connect_components(
                h, selected_nodes, constraints, req.budget_usd)
            if n_conn:
                notes.append(
                    f"{n_conn} connector path(s) added to bridge selected "
                    "components (cheapest shortest path per cut)")
            sel2, ed2 = _budget_trim(h, sel2, ed2, facilities, req.budget_usd,
                                     constraints)
            sel2, ed2 = _densify_under_budget(
                h, sel2, req.budget_usd, constraints,
                req.max_relays + len(facilities))
            selected_nodes, selected_edges = sel2, ed2
        if not selected_edges and len(selected_nodes) > 1:
            notes.append("no viable links among selected nodes after margin "
                         "filtering — selection has no topology")
        # objectives recomputed on the FINAL selection: densification changes
        # coverage/cost, and the optimizer's values describe only its own
        # pre-densification selection
        h_final = optimizer._filter_graph(g, constraints)
        obj_values = optimizer.evaluate_objectives(
            h_final, selected_nodes, selected_edges, objectives)
        # min_cost = the DEPLOYED cost (MST edges we actually build + nodes),
        # consistent with the budget accounting; evaluate_objectives charges
        # every induced candidate link, which we do not build
        obj_values["min_cost"] = (
            sum(float(h_final.nodes[n].get("node_cost_usd", 0.0))
                for n in selected_nodes)
            + sum(h_final[u][v].get("install_cost_usd", 0.0)
                  for u, v in selected_edges))
        result = optimizer.OptimizationResult(
            selected_nodes=sorted(selected_nodes),
            selected_edges=sorted(selected_edges),
            objective_values=obj_values,
            method=method, runtime_s=result.runtime_s,
            baseline_comparison=[], notes=list(result.notes),
        )
    else:
        from asuncion_mesh.optimizer import _filter_graph

        h = _filter_graph(g, constraints)
        if req.strategy == "mst":
            facilities = optimizer.greedy_facility_selection(h, gateways, constraints)
            ranked = sorted(set(h.nodes), key=lambda n: -h.nodes[n].get("score", 0.0))
            selected = set(ranked[: req.max_relays + len(facilities)]) | facilities
            edges = optimizer.build_topology(h, selected, constraints)
            selected, edges = _budget_trim(h, selected, edges, facilities,
                                           req.budget_usd, constraints)
            selected, edges = _densify_under_budget(
                h, selected, req.budget_usd, constraints,
                req.max_relays + len(facilities))
            method = "mst_topology"
        else:  # set_cover
            facilities = optimizer.set_cover_selection(
                h, set(h.nodes), k=gateways)
            covered = set(facilities)
            for f in facilities:
                covered |= set(h.neighbors(f)) if f in h else set()
            ranked = sorted(set(h.nodes) - covered,
                            key=lambda n: -h.nodes[n].get("score", 0.0))
            selected = facilities | set(ranked[: req.max_relays])
            edges = optimizer.build_topology(h, selected, constraints)
            selected, edges = _budget_trim(h, selected, edges, facilities,
                                           req.budget_usd, constraints)
            selected, edges = _densify_under_budget(
                h, selected, req.budget_usd, constraints,
                req.max_relays + len(facilities))
            method = "set_cover_greedy"
        result = optimizer.OptimizationResult(
            selected_nodes=sorted(selected), selected_edges=sorted(edges),
            objective_values=optimizer.evaluate_objectives(
                h, selected, edges, objectives),
            method=method, runtime_s=0.0, baseline_comparison=[], notes=[],
        )
        selected_nodes = set(result.selected_nodes)
        selected_edges = {(a, b) for a, b in result.selected_edges}

    # baselines (seeded, honestly labeled)
    baselines = []
    h_eval = g
    for name, kind in (("tallest_n", "tallest_n"), ("random_n", "random_n")):
        sel = optimizer.baseline_selection(h_eval, gateways, kind, req.seed)
        eds = optimizer.build_topology(h_eval, sel, constraints)
        baselines.append({
            "name": f"baseline_{name}",
            "objective_values": optimizer.evaluate_objectives(h_eval, sel, eds, objectives),
            "cost_usd": optimizer.evaluate_objectives(h_eval, sel, eds, {optimizer.Objectives.MIN_COST})["min_cost"],
        })

    # AREA PLAN extras: demand-weighted coverage within the scoped area and
    # the deployed cost (node + edge accounting, consistent with the budget)
    coverage_pct = None
    if req.bbox is not None:
        # always present for area plans (UI contract); 0.0 + explanatory
        # note when no demand sites fall in the area — omission would be
        # indistinguishable from a crash downstream
        if area_sites:
            coverage_pct = _area_coverage_pct(selected_nodes, g, area_sites)
        else:
            coverage_pct = 0.0
            notes.append("area plan: no demand sites within the bbox + "
                         "buffer; coverage_pct reported as 0.0 (no local "
                         "demand data), MODELED")
    cost_usd = round(
        sum(float(g.nodes[n].get("node_cost_usd", 0.0)) for n in selected_nodes
            if n in g)
        + sum(g[u][v].get("install_cost_usd", 0.0)
              for u, v in selected_edges if u in g and v in g), 2)

    return {
        "result": {
            "selected_nodes": sorted(selected_nodes),
            "selected_edges": [{"a": a, "b": b} for a, b in sorted(selected_edges)],
            "objective_values": result.objective_values,
            "method": method,
            "runtime_s": round(result.runtime_s, 4),
            "baseline_comparison": baselines,
            "notes": list(result.notes) + notes + [weight_note]
                     + [("densification: highest-score candidates added while "
                         "the modeled first-year cost fits the budget")]
                     + ([f"area plan: demand sites scoped to the bbox + ~500 m "
                         f"buffer ({len(area_sites)} sites); selection and "
                         "coverage_pct follow local demand mass; coverage is "
                         "MODELED, not measured"] if area_sites else []),
            **({"coverage_pct": coverage_pct} if coverage_pct is not None else {}),

            "cost_usd": cost_usd,
        },
        "candidate_count": len(graph["nodes"]),
        "edge_count": len(graph["edges"]),
        "preset_applied": preset_applied,
        "area_filter": area_filter,
        "area_scoped": req.bbox is not None,
        **_install_demand_summary(sorted(selected_nodes)),
        "bom_summary": _bom_summary(sorted(selected_nodes), graph),
    }


# --- simulate/traffic ---------------------------------------------------------


class Demand(BaseModel):
    node_id: str
    demand_mbps: float = Field(gt=0, le=10000)


class FailureSpec(BaseModel):
    kind: Literal["single_node", "multi_node", "random_nodes", "gateway",
                  "geo_correlated", "city_power", "weather"]
    node_id: str | None = None
    node_ids: list[str] | None = None
    radius_m: float = Field(default=600.0, gt=0)
    epicenter: dict[str, float] | None = None
    p: float = Field(default=0.15, ge=0, le=1)
    degradation_db: float = Field(default=6.0, ge=0, le=40)


class TrafficRequest(BaseModel):
    gateway_ids: list[str] = Field(default_factory=list)  # [] → auto-derive
    demands: list[Demand] | Literal["auto"]
    seed: int = 7
    duration_s: int = Field(default=60, ge=1, le=3600)
    failure: FailureSpec | None = None

    @field_validator("demands")
    @classmethod
    def _demands_ok(cls, v):
        if isinstance(v, str) and v != "auto":
            raise ValueError("demands must be a list or the string 'auto'")
        return v


def _auto_demands(g, seed: int) -> tuple[list[netsim.TrafficDemand], str]:
    """Demand per relay ∝ local population density sampled from population.tif
    (documented heuristic); uniform 8 Mbps per relay when the raster is
    unavailable."""
    pop = get_population()
    nodes = [n for n in g.nodes]
    if pop is None:
        return ([netsim.TrafficDemand(n, 8.0) for n in nodes],
                "auto demands: uniform 8 Mbps per relay (population.tif not available)")
    import numpy as np

    vals = []
    for n in nodes:
        d = g.nodes[n]
        v = pop.sample(float(d.get("lat", 0.0)), float(d.get("lon", 0.0)))
        vals.append(max(0.0, float(v)) if v is not None else 0.0)
    arr = np.array(vals)
    hi = float(np.percentile(arr, 95)) or 1.0
    scaled = 2.0 + 18.0 * np.clip(arr / hi, 0, 1)
    return ([netsim.TrafficDemand(n, round(float(s), 2))
             for n, s in zip(nodes, scaled)],
            "auto demands: 2 + 18·min(pop/95th-percentile, 1) Mbps from population.tif")


@router.post("/simulate/traffic")
def simulate_traffic(req: TrafficRequest) -> dict:
    graph = get_candidate_graph(800, 10.0, 2500.0)
    g = _networkx_graph(graph)
    gateway_ids = list(req.gateway_ids)
    notes: list[str] = []
    if not gateway_ids:
        # auto: highest-score candidates as gateways (documented default)
        ranked = sorted(g.nodes, key=lambda n: -g.nodes[n].get("score", 0.0))
        gateway_ids = ranked[:2]
        notes.append(
            f"gateways auto-derived: top-2 score candidates {gateway_ids}")
    missing = [gw for gw in gateway_ids if gw not in g]
    if missing:
        raise HTTPException(status_code=422,
                            detail=f"gateway not in candidate graph: {missing}")
    if isinstance(req.demands, str):
        demands, note = _auto_demands(g, req.seed)
        notes.append(note)
    else:
        demands = [netsim.TrafficDemand(d.node_id, d.demand_mbps) for d in req.demands]

    failure = None
    if req.failure is not None:
        f = req.failure
        fparams: dict[str, Any] = {"degradation_db": f.degradation_db}
        if f.kind == "single_node" or (f.kind == "gateway" and f.node_id):
            fparams["node_id"] = f.node_id
        elif f.kind == "multi_node":
            fparams["node_ids"] = f.node_ids or []
        elif f.kind == "random_nodes":
            fparams["p"] = f.p
        elif f.kind == "geo_correlated":
            if not f.epicenter:
                # default: candidate-graph geographic centroid
                lats = [float(g.nodes[n].get("lat", 0.0)) for n in g.nodes]
                lons = [float(g.nodes[n].get("lon", 0.0)) for n in g.nodes]
                epic = {"lat": sum(lats) / len(lats), "lon": sum(lons) / len(lons)}
                notes.append(
                    f"geo_correlated epicenter defaulted to candidate centroid "
                    f"({epic['lat']:.4f}, {epic['lon']:.4f})")
            else:
                epic = f.epicenter
            fparams["epicenter_lat"] = epic["lat"]
            fparams["epicenter_lon"] = epic["lon"]
            fparams["radius_m"] = f.radius_m
        failure = netsim.apply_failure(g, f.kind, seed=req.seed, params=fparams)

    params = netsim.SimParams(
        seed=req.seed, duration_s=req.duration_s,
        gateway_ids=gateway_ids,
    )
    sim = netsim.simulate_network(g, demands, params, failure=failure)
    summary = dict(sim.summary)
    summary["gateway_ids"] = gateway_ids
    summary["notes"] = notes
    return {
        "summary": summary,
        **_install_demand_summary(list(g.nodes)),
        "time_series": [
            {
                "t_s": s.t_s, "routed_mbps": s.routed_mbps,
                "dropped_mbps": s.dropped_mbps,
                "latency_ms_p50": s.latency_ms_p50,
                "latency_ms_p95": s.latency_ms_p95,
                "active_nodes": s.active_nodes, "active_links": s.active_links,
                "utilization": {f"{a}|{b}": v for (a, b), v in s.utilization.items()},
                "events": s.events,
            }
            for s in sim.time_series
        ],
        "partitions": [
            {"nodes": nodes, "has_gateway": False} for nodes in sim.summary["partitions"]
        ],
    }


# --- simulate/blackout --------------------------------------------------------


class BlackoutNode(BaseModel):
    id: str
    power_watts: float = Field(ge=0, le=1000)
    battery_wh: float = Field(ge=0, le=100000)
    solar_watts: float = Field(default=0.0, ge=0, le=10000)


class BlackoutRequest(BaseModel):
    hours: int = Field(default=72, ge=1, le=336)
    grid_restore_hour: int = Field(default=24, ge=0, le=336)
    cloud: Literal["clear", "overcast", "storm"] = "clear"
    seed: int = 7
    nodes: list[BlackoutNode] | Literal["auto"]

    @field_validator("nodes")
    @classmethod
    def _nodes_ok(cls, v):
        if isinstance(v, str) and v != "auto":
            raise ValueError("nodes must be a list or the string 'auto'")
        return v


@router.post("/simulate/blackout")
def simulate_blackout(req: BlackoutRequest) -> dict:
    nodes: list[energy.EnergyNode] = []
    recs: list[str] = []
    demand_weights: dict[str, float] | None = None
    if isinstance(req.nodes, str):
        graph = get_candidate_graph(800, 10.0, 2500.0)
        weights, weight_note = _population_weights(graph["nodes"])
        demand_weights = {nid: max(0.05, w) for nid, w in weights.items()}
        for c in graph["nodes"]:
            if c.power == "solar_battery":
                nodes.append(energy.EnergyNode(
                    node_id=c.id, power_watts=8.0, battery_wh=600.0,
                    solar_watts=120.0, grid_available=False))
            else:
                nodes.append(energy.EnergyNode(
                    node_id=c.id, power_watts=8.0, battery_wh=0.0))
        recs.append(
            "auto nodes: rooftop candidates modeled grid-powered 8 W with no "
            "battery; ground-fallback towers (power=solar_battery) modeled with "
            "600 Wh battery + 120 W panel and no grid — documented defaults, "
            "not surveyed site data; grid-only nodes are DOWN for the whole "
            "outage (availability reflects that, no battery to deplete)")
        recs.append(weight_note)
    else:
        for n in req.nodes:
            nodes.append(energy.EnergyNode(
                node_id=n.id, power_watts=n.power_watts, battery_wh=n.battery_wh,
                solar_watts=n.solar_watts, grid_available=True))

    result = energy.simulate_blackout(
        nodes, hours=req.hours,
        grid_available_from_hour=req.grid_restore_hour, cloud=req.cloud,
        seed=req.seed, demand_weights=demand_weights)
    recs.extend(result.recommendations)
    return {
        "node_timelines": {
            nid: [
                {
                    "hour": s.hour, "soc_fraction": round(s.soc_fraction, 4),
                    "grid_powered": s.grid_powered,
                    "solar_wh": round(s.solar_wh_generated, 2),
                    "load_wh": s.load_wh,
                    **({"shutdown_hour": s.shutdown_at_hour}
                       if s.shutdown_at_hour is not None else {}),
                    **({"recovered_hour": s.recovered_at_hour}
                       if s.recovered_at_hour is not None else {}),
                }
                for s in tl
            ]
            for nid, tl in result.node_timelines.items()
        },
        "availability": [
            {
                "hour": hr,
                "availability_frac": round(av, 4),
                "coverage_pct": round(av * 100.0, 2),
            }
            for hr, av in enumerate(result.network_availability_by_hour)
        ],
        "recommendations": recs,
    }


# --- costs --------------------------------------------------------------------


def _node_bom(params, hardware) -> economics.BomSummary:
    return economics.estimate_node_bom(
        {
            "radio_count": 1,
            "solar_watts": getattr(params, "solarWatts", 0.0) or 0.0,
            "battery_wh": getattr(params, "batteryWh", 0.0) or 0.0,
        },
        hardware,
    )


def _project_bom(project_id: str):
    from asuncion_mesh.hardware_catalog import default_catalog
    from asuncion_mesh.main import get_store

    store = get_store()
    if store.get_project(project_id) is None:
        return None
    hardware = default_catalog()[0]
    nodes = store.list_nodes(project_id)
    per_node, bom_lines = [], []
    for n in nodes:
        bom = _node_bom(n.params, hardware)
        per_node.append({
            "node_id": n.id, "name": n.name,
            "total_first_year_usd": round(bom.total_first_year_usd, 2),
            "total_pyg": round(economics.to_pyg(bom.total_first_year_usd), 0),
        })
        for ln in bom.lines:
            bom_lines.append({
                "node_name": n.name, "item": ln.item, "category": ln.category,
                "qty": ln.qty, "unit_cost_usd": round(ln.unit_cost_usd, 4),
                "subtotal_usd": round(ln.subtotal_usd, 2),
            })
    total_usd = round(sum(p["total_first_year_usd"] for p in per_node), 2)
    return nodes, hardware, per_node, bom_lines, total_usd


@router.get("/costs/summary")
def costs_summary(project_id: str) -> dict:
    bom = _project_bom(project_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="project not found")
    _, _, per_node, bom_lines, total_usd = bom
    return {
        "per_node": per_node,
        "project_total_usd": total_usd,
        "project_total_pyg": round(economics.to_pyg(total_usd), 0),
        "bom_lines": bom_lines,
        "exchange_rate": economics.DEFAULT_PYG_RATE,
        "note": "estimates, PYG rate configurable; approximate street prices, "
                "verify before procurement",
    }


# --- exports ------------------------------------------------------------------


def _export_edges(nodes: list, cap: int = 200) -> list[dict]:
    """Cheap RF check per node pair within 2500 m (modeled), capped."""
    from rf_engine.geometry import geodesic_distance_m
    from rf_engine.link_budget import LinkBudgetParams
    from rf_engine.link_budget import link_budget as lb

    edges = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if len(edges) >= cap:
                return edges
            a, b = nodes[i], nodes[j]
            d = float(geodesic_distance_m((a.lat, a.lon), (b.lat, b.lon)))
            if d > 2500.0:
                continue
            p = a.params
            res = lb(
                LinkBudgetParams(
                    tx_power_dbm=p.txPowerDbm, tx_gain_dbi=p.antennaGainDbi,
                    rx_gain_dbi=p.antennaGainDbi,
                    frequency_hz=p.frequencyMHz * 1e6,
                    bandwidth_hz=p.channelBandwidthMHz * 1e6,
                    rx_sensitivity_dbm=p.rxSensitivityDbm,
                ),
                d,
            )
            edges.append({"a": a, "b": b, "distance_m": d, "result": res})
    return edges


@router.get("/export/{project_id}/plan.geojson")
def export_plan_geojson(project_id: str) -> Response:
    bom = _project_bom(project_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="project not found")
    nodes = bom[0]
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [n.lon, n.lat]},
            "properties": {
                "id": n.id, "name": n.name, "type": n.type.value
                if hasattr(n.type, "value") else str(n.type),
                "lat": n.lat, "lon": n.lon, "elevation_m": n.elevation_m,
                "mast_height_m": n.mast_height_m,
                "params": n.params.model_dump(),
                "hypothetical": False,
            },
        }
        for n in nodes
    ]
    for e in _export_edges(nodes):
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": [[e["a"].lon, e["a"].lat], [e["b"].lon, e["b"].lat]],
            },
            "properties": {
                "a": e["a"].id, "b": e["b"].id,
                "distance_m": round(e["distance_m"], 1),
                "margin_db": round(e["result"].margin_db, 2),
                "passes": e["result"].passes,
                "modeled": True,
            },
        })
    body = {"type": "FeatureCollection", "features": features}
    return Response(
        content=_dumps(body),
        media_type="application/geo+json",
        headers={"Content-Disposition": 'attachment; filename="plan.geojson"'},
    )


def _dumps(obj) -> str:
    import json

    return json.dumps(obj)


@router.get("/export/{project_id}/bom.csv")
def export_bom_csv(project_id: str) -> Response:
    bom = _project_bom(project_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="project not found")
    _, _, _, bom_lines, _ = bom
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["node_name", "item", "category", "qty", "unit_cost_usd",
                     "subtotal_usd"])
    for ln in bom_lines:
        writer.writerow([ln["node_name"], ln["item"], ln["category"], ln["qty"],
                         ln["unit_cost_usd"], ln["subtotal_usd"]])
    return Response(
        content=buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="bom.csv"'},
    )


@router.get("/export/{project_id}/summary.md")
def export_summary_md(project_id: str) -> Response:
    bom = _project_bom(project_id)
    if bom is None:
        raise HTTPException(status_code=404, detail="project not found")
    nodes, hardware, _, _, total_usd = bom
    lines = [
        f"# Engineering summary — project {project_id}", "",
        f"- Stored nodes: {len(nodes)}",
        (f"- First-year cost total: {economics.format_usd(total_usd)} "
         f"({economics.format_pyg(economics.to_pyg(total_usd))} PYG)"),
        (f"- Radio hardware basis: {hardware.name} "
         f"(approximate published street price)"),
        "",
        "## Limitations", "",
        ("All RF values in this platform are MODELED, not measured: FSPL-based "
         "link budgets, ITU-R P.526 knife-edge diffraction and P.453 k-factor "
         "bulge are planning approximations; terrain comes from Copernicus "
         "GLO-30 (~30 m posting, limited vertical accuracy in dense urban "
         "canyons). Candidate sites are HYPOTHETICAL until surveyed and "
         "authorized. Building heights carry confidence grades from the "
         "Overture/OBL derivation (see height_confidence per candidate); "
         "low-confidence rooftops can shift real clearance by several metres. "
         "Costs are approximate street-price estimates — verify before "
         "procurement."),
    ]
    graph_stats = next(iter(_graph_cache.values()), None)
    if graph_stats is not None:
        edges = graph_stats["edges"]
        lines.insert(2, f"- Candidate graph (cached): "
                        f"{len(graph_stats['nodes'])} candidates, "
                        f"{len(edges)} evaluated edges, "
                        f"{sum(1 for e in edges if e.passes)} passing")
    return Response(
        content="\n".join(lines), media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="summary.md"'},
    )
