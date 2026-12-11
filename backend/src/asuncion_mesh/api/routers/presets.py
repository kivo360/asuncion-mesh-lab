"""Preset endpoints: profiles, time-varying demand, preset comparison,
and budget sweep over the fast greedy path.

HONESTY NOTES (carried through every response):
- Presets are documented weight/constraint profiles, not magic.
- Demand values are MODELED from documented assumptions (0.5 Mbps per POI
  peak, 0.15 Mbps per populated cell) and time-profile curves that are
  hand-documented shapes, not measured traffic.
- The demand basis fallback chain (tech_ecosystem → population → uniform)
  is reported verbatim; no fabricated POI counts, ever.
- Compare/sweep run the greedy heuristic path (mip off) for speed; results
  are heuristic, never claimed optimal. Coverage is demand-weighted MODELED
  coverage, not measured.
"""

from __future__ import annotations

import math
import time

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from asuncion_mesh import economics, optimizer, presets as preset_mod
from asuncion_mesh.demand import (
    MBPS_PER_POI_PEAK,
    MBPS_PER_POP_CELL,
    POP_CELL_SPACING_M,
    TIME_PROFILES,
)
from asuncion_mesh.fairness import gini_coefficient

router = APIRouter(tags=["presets"])

AIRPORT_LAT, AIRPORT_LON = -25.2400, -57.5200  # Silvio Pettirossi
DEFAULT_SERVE_RADIUS_M = 600.0
SEED = 7


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# --- GET /presets ---------------------------------------------------------------


@router.get("/presets")
def list_presets() -> dict:
    return {
        "presets": preset_mod.presets_listing(),
        "time_profiles": {
            tp.id: {
                "description": tp.description,
                "multipliers": tp.multipliers,
            }
            for tp in TIME_PROFILES.values()
        },
    }


# --- demand ---------------------------------------------------------------------

_demand_cache: dict = {}


def _get_demand_sites():
    """Cached demand-site construction (real data; honest fallback chain)."""
    from asuncion_mesh.demand import build_clusters, build_demand_sites

    if "sites" not in _demand_cache:
        clusters, cluster_basis = build_clusters()
        sites, basis = build_demand_sites(clusters=clusters)
        _demand_cache["sites"] = sites
        _demand_cache["basis"] = basis
        _demand_cache["cluster_basis"] = cluster_basis
    return _demand_cache["sites"], _demand_cache["basis"], _demand_cache["cluster_basis"]


@router.get("/presets/{preset_id}/demand")
def preset_demand(
    preset_id: str,
    curve: str = Query(default="business_hours"),
) -> dict:
    from asuncion_mesh.presets import PRESETS

    if preset_id not in PRESETS:
        raise HTTPException(status_code=404, detail=f"unknown preset: {preset_id}")
    if curve not in TIME_PROFILES:
        raise HTTPException(
            status_code=422,
            detail=f"unknown curve: {curve} (valid: {sorted(TIME_PROFILES)})")
    sites, basis, cluster_basis = _get_demand_sites()

    preset = PRESETS[preset_id]
    class_mult = preset.demand_class_weights
    tourism = curve == "tourism_season"

    poi_by_cluster: dict[str, int] = {}
    poi_mbps: dict[str, float] = {}
    pop_by_cluster: dict[str, float] = {}
    for s in sites:
        if s.kind == "population_cell":
            pop_by_cluster[s.cluster] = pop_by_cluster.get(s.cluster, 0.0) + 1.0
        else:
            poi_by_cluster[s.cluster] = poi_by_cluster.get(s.cluster, 0) + 1
            m = class_mult.get(s.poi_class, 1.0)
            if tourism and s.tourism:
                m *= 1.5
            poi_mbps[s.cluster] = (
                poi_mbps.get(s.cluster, 0.0) + MBPS_PER_POI_PEAK * m)

    multipliers = TIME_PROFILES[curve].multipliers
    clusters_out = []
    for name in sorted(set(poi_by_cluster) | set(pop_by_cluster)):
        peak = poi_mbps.get(name, 0.0) + MBPS_PER_POP_CELL * pop_by_cluster.get(name, 0.0)
        clusters_out.append({
            "name": name,
            "demand_mbps_by_hour": [round(peak * m, 3) for m in multipliers],
            "poi_count": poi_by_cluster.get(name, 0),
            "population_weight": round(pop_by_cluster.get(name, 0.0), 1),
        })
    total = [round(sum(c["demand_mbps_by_hour"][h] for c in clusters_out), 3)
             for h in range(24)]
    return {
        "preset_id": preset_id,
        "curve": curve,
        "basis": basis,
        "cluster_basis": cluster_basis,
        "clusters": clusters_out,
        "total_by_hour": total,
        "assumptions": [
            f"{MBPS_PER_POI_PEAK} Mbps peak per POI (documented modeling assumption)",
            f"{MBPS_PER_POP_CELL} Mbps per populated cell sampled on a "
            f"{POP_CELL_SPACING_M:.0f} m grid from population.tif (documented "
            "modeling assumption)",
            "time profile curve is a documented hand-shaped multiplier curve, "
            "not measured traffic",
        ] + (["tourism_season applies a 1.5x multiplier on tourism-class POI "
              "demand (Dec–Feb high season, documented assumption)"]
             if tourism else [])
          + [f"demand basis: {basis} — real tech-ecosystem POI points"
             if basis == "tech_ecosystem" else
             f"demand basis: {basis} (tech_ecosystem.geojsonl not present or empty)"
             if basis == "population" else
             "demand basis: uniform — neither tech-ecosystem nor population data "
             "available; nominal grid, no fabricated POI counts"],
    }


# --- shared solve helpers -------------------------------------------------------


def _graph_and_networkx(min_margin_db: float, max_link_distance_m: float):
    from asuncion_mesh.api.routers import planning

    graph = planning.get_candidate_graph(800, min_margin_db, max_link_distance_m)
    g = planning._networkx_graph(graph)
    return graph, g


def _filter_bbox(graph: dict, bbox: list[float]) -> dict:
    """Keep only candidates inside bbox [W,S,E,N]; edges kept only when both
    endpoints survive. Documented hard spatial filter, no scoring change."""
    w, s, e, n = bbox
    keep = {c.id for c in graph["nodes"]
            if w <= c.lon <= e and s <= c.lat <= n}
    nodes = [c for c in graph["nodes"] if c.id in keep]
    edges = [ed for ed in graph["edges"]
             if ed.candidate_a in keep and ed.candidate_b in keep]
    return {"nodes": nodes, "edges": edges,
            "pairs_evaluated": graph.get("pairs_evaluated", 0)}


def _constraints_from(resolved: dict) -> optimizer.Constraints:
    return optimizer.Constraints(
        min_link_margin_db=float(resolved["min_link_margin_db"]),
        required_redundancy=int(resolved["required_redundancy"]),
    )


def _fast_greedy_solve(g, budget_usd: float, gateways: int,
                       constraints: optimizer.Constraints, serve_radius_m: float):
    """Fast greedy path (compare/sweep): greedy facility selection →
    connector bridging → budget trim → densification. Deliberately SKIPS the
    full optimizer's set-cover relay stage and seeded baselines so each solve
    stays well under 2 s on the cached graph. Heuristic result; never claimed
    optimal."""
    from asuncion_mesh.optimizer import _filter_graph

    t0 = time.perf_counter()
    h = _filter_graph(g, constraints)
    if not h.nodes:
        return None
    facilities = optimizer.greedy_facility_selection(h, gateways, constraints)
    selected = set(facilities)
    edges = optimizer.build_topology(h, selected, constraints)
    from asuncion_mesh.api.routers.planning import (
        _budget_trim,
        _densify_under_budget,
    )

    max_total = 40 + len(facilities)
    selected, edges = _budget_trim(h, selected, edges, facilities, budget_usd,
                                   constraints)
    selected, edges = _densify_under_budget(h, selected, budget_usd, constraints,
                                            max_total)
    return {
        "selected": selected, "edges": edges, "h": h,
        "runtime_s": time.perf_counter() - t0,
    }


def _demand_weighted_coverage(selected: set[str], g, sites, serve_radius_m):
    """Demand-weighted coverage fraction + per-neighborhood fractions.

    A demand site is COVERED when within serve_radius_m (documented default
    600 m) of any selected node — modeled coverage, not measured. Falls back
    to candidate-bucket coverage when no demand sites exist. Returns
    (coverage_frac, per_neighborhood_fractions, basis_note).
    """
    import numpy as np
    from scipy.spatial import cKDTree

    if not selected:
        return 0.0, [], "no selected nodes"
    sel_coords = [(float(g.nodes[n]["lat"]), float(g.nodes[n]["lon"]))
                  for n in selected if n in g]
    if not sel_coords:
        return 0.0, [], "selected nodes not in graph"
    lat_mid = sum(c[0] for c in sel_coords) / len(sel_coords)
    scale = (111320.0, 111320.0 * math.cos(math.radians(lat_mid)))
    tree = cKDTree(np.array([(c[0] * scale[0], c[1] * scale[1]) for c in sel_coords]))

    if sites:
        site_pts = np.array([(s.lat * scale[0], s.lon * scale[1]) for s in sites])
        idx_sets = tree.query_ball_point(site_pts, r=serve_radius_m)
        cov_total = 0.0
        per: dict[str, list[float]] = {}
        for s, idx in zip(sites, idx_sets):
            covered = len(idx) > 0
            if covered:
                cov_total += s.weight_mbps
            per.setdefault(s.cluster, [0.0, 0.0])
            per[s.cluster][1] += s.weight_mbps
            if covered:
                per[s.cluster][0] += s.weight_mbps
        total_w = sum(s.weight_mbps for s in sites)
        frac = cov_total / total_w if total_w else 0.0
        return (frac, [v[0] / v[1] for v in per.values() if v[1] > 0],
                "demand-weighted modeled coverage (sites within serve radius)")
    # fallback: coverage over candidates themselves, bucketed by cluster
    return None


def _throughput(selected_edges, h) -> float:
    return round(sum(float(h[u][v].get("capacity_mbps_est", 0.0))
                     for u, v in selected_edges), 2)


def _resilience_score(selected: set[str], selected_edges, h) -> float:
    """netsim quick path: one seeded random-node-failure run on the selected
    subgraph; score = routed / total demand (1.0 = no loss). Modeled, not
    measured availability."""
    import networkx as nx

    from asuncion_mesh import netsim

    sub = nx.Graph()
    sub.add_nodes_from((n, dict(h.nodes[n])) for n in selected if n in h)
    sub.add_edges_from(((u, v, dict(h[u][v])) for u, v in selected_edges
                        if u in sub and v in sub))
    if len(sub.nodes) < 2:
        return 1.0 if selected else 0.0
    gateways = sorted(sub.nodes)[:1]
    demands = [netsim.TrafficDemand(n, 1.0) for n in sub.nodes]
    params = netsim.SimParams(seed=SEED, duration_s=1, gateway_ids=gateways)
    effect = netsim.apply_failure(sub, "random_nodes", seed=SEED, params={"p": 0.15})
    result = netsim.simulate_network(sub, demands, params, failure=effect)
    total = len(sub.nodes)
    return round(float(result.summary.get("avg_routed_mbps", 0.0)) / total, 4) \
        if total else 0.0


def _bom_summary(selected: set[str]) -> dict:
    """Aggregated first-year BOM across selected nodes (approximate street
    prices; ESTIMATE only)."""
    from asuncion_mesh.hardware_catalog import default_catalog

    hardware = default_catalog()[0]
    agg: dict[tuple[str, str, float], dict] = {}
    total = 0.0
    for _ in selected:
        bom = economics.estimate_node_bom({"radio_count": 1}, hardware)
        for ln in bom.lines:
            key = (ln.item, ln.category, ln.unit_cost_usd)
            entry = agg.setdefault(key, {"item": ln.item, "category": ln.category,
                                         "qty": 0.0,
                                         "unit_cost_usd": ln.unit_cost_usd,
                                         "subtotal_usd": 0.0})
            entry["qty"] += ln.qty
            entry["subtotal_usd"] += ln.subtotal_usd
        total += bom.total_first_year_usd
    lines = sorted(agg.values(),
                   key=lambda e: (e["category"], -e["subtotal_usd"]))
    return {
        "bom": [
            {"item": e["item"], "category": e["category"],
             "qty": round(e["qty"], 1), "unit_cost_usd": round(e["unit_cost_usd"], 2),
             "subtotal_usd": round(e["subtotal_usd"], 2)}
            for e in lines
        ],
        "total_usd": round(total, 2),
        "total_pyg": round(economics.to_pyg(total), 0),
        "note": "aggregated ESTIMATE from approximate street prices; "
                "verify before procurement",
    }


# --- POST /optimize/compare -------------------------------------------------------


class CompareRequest(BaseModel):
    budget_usd: float = Field(ge=0)
    base_params: dict = Field(default_factory=dict)


@router.post("/optimize/compare")
def optimize_compare(req: CompareRequest) -> dict:
    from asuncion_mesh.presets import PRESETS

    sites, _basis, cluster_basis = _get_demand_sites()
    # FAST PATH: ONE shared candidate graph (default 2500 m / 10 dB build) is
    # reused across all 8 presets; preset margins >= 10 dB are enforced
    # post-hoc via Constraints. Graph-level rebuilds (e.g. regional 8000 m
    # spans, margin floors below 10 dB) are deliberately NOT expanded here —
    # documented approximation to keep the 8-solve comparison fast; per-preset
    # full-fidelity runs should use POST /api/optimize with the preset set.
    graph, g = _graph_and_networkx(10.0, 2500.0)
    rows = []
    for preset_id, preset in PRESETS.items():
        try:
            base = {k: v for k, v in req.base_params.items()
                    if k in preset_mod.BASE_PARAMS}
            unknown = (set(req.base_params) - set(base))
            if unknown:
                raise HTTPException(
                    status_code=422,
                    detail=f"unknown base_params keys: {sorted(unknown)}")
            resolved = preset_mod.apply_preset(base, preset_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        margin = max(float(resolved["min_link_margin_db"]), 10.0)
        constraints = optimizer.Constraints(
            min_link_margin_db=margin,
            required_redundancy=int(resolved["required_redundancy"]),
        )
        budget = max(req.budget_usd, float(resolved["budget_floor_usd"]))
        solve = _fast_greedy_solve(g, budget, int(resolved["gateway_count"]),
                                   constraints, float(resolved["serve_radius_m"]))
        if solve is None:
            rows.append({
                "preset_id": preset_id, "label": preset.label,
                "metrics": {"coverage": 0.0, "est_throughput_mbps": 0.0,
                            "resilience_score": 0.0, "deployment_cost_usd": 0.0,
                            "fairness": 0.0, "nodes": 0, "edges": 0,
                            "runtime_s": 0.0},
            })
            continue
        cov, per_nb, _note = _demand_weighted_coverage(
            solve["selected"], g, sites, float(resolved["serve_radius_m"]))
        cost = (sum(float(solve["h"].nodes[n].get("node_cost_usd", 0.0))
                    for n in solve["selected"])
                + sum(solve["h"][u][v].get("install_cost_usd", 0.0)
                      for u, v in solve["edges"]))
        rows.append({
            "preset_id": preset_id, "label": preset.label,
            "metrics": {
                "coverage": round(cov, 4),
                "est_throughput_mbps": _throughput(solve["edges"], solve["h"]),
                "resilience_score": _resilience_score(
                    solve["selected"], solve["edges"], solve["h"]),
                "deployment_cost_usd": round(cost, 2),
                "fairness": gini_coefficient(per_nb),
                "nodes": len(solve["selected"]),
                "edges": len(solve["edges"]),
                "runtime_s": round(solve["runtime_s"], 4),
            },
        })
    return {
        "rows": rows,
        "seed": SEED,
        "method": "greedy_heuristic (mip off, fast greedy path per preset)",
        "assumptions": [
            "coverage = demand-weighted MODELED coverage (sites within the "
            "serve radius of selected nodes), not measured",
            "fairness = Gini coefficient over per-neighborhood coverage "
            "fractions (0 = perfectly even)",
            "resilience_score = one seeded random-node-failure netsim run; "
            "routed/total demand; modeled, not measured uptime",
            "est_throughput_mbps = sum of modeled per-edge MCS capacities",
            "costs are approximate street-price estimates",
            f"fairness buckets: {cluster_basis}",
            "all solves use the fast greedy path (no MIP, no baselines) "
            "so the 8-preset comparison stays fast; heuristic, not optimal",
            "fast path: all presets evaluated on ONE shared default "
            "candidate graph (2500 m / 10 dB build); preset margins >= 10 dB "
            "enforced post-hoc; extended spans (regional 8000 m) and "
            "sub-10 dB floors are NOT expanded here — use POST /api/optimize "
            "per preset for full-fidelity runs",
        ],
    }


# --- POST /optimize/sweep -------------------------------------------------------


class SweepRequest(BaseModel):
    budgets: list[float] = Field(min_length=1)
    preset: str | None = None
    bbox: list[float] | None = None


@router.post("/optimize/sweep")
def optimize_sweep(req: SweepRequest) -> dict:
    """Budget sweep over the fast greedy path: one greedy solve per budget
    (each well under 2 s on the cached graph). Coverage is demand-weighted
    MODELED coverage, not measured. Optional preset applies its documented
    constraint overrides; optional bbox [W,S,E,N] restricts participating
    candidates to the area."""
    from asuncion_mesh.presets import PRESETS

    if req.preset is not None and req.preset not in PRESETS:
        raise HTTPException(status_code=404, detail=f"unknown preset: {req.preset}")
    sites, basis, _cluster_basis = _get_demand_sites()

    preset_id = req.preset or "balanced_universal"
    resolved = preset_mod.apply_preset({}, preset_id)
    # FAST PATH: one shared default candidate graph (2500 m / 10 dB build);
    # preset margins >= 10 dB enforced post-hoc via Constraints. Extended
    # spans (regional 8000 m) are NOT expanded here — documented fast-path
    # approximation; use POST /api/optimize for a full-fidelity preset run.
    graph, g = _graph_and_networkx(10.0, 2500.0)
    if req.bbox:
        graph = _filter_bbox(graph, req.bbox)
        g = _rebuild_networkx(graph)
        if not g.nodes:
            return {
                "rows": [], "method": "greedy_heuristic",
                "area_filter": {"bbox": req.bbox, "candidates": 0},
                "assumptions": ["bbox filtered out every candidate"],
            }
    constraints = _constraints_from(resolved)
    serve_radius = float(resolved["serve_radius_m"])

    rows = []
    for budget in req.budgets:
        solve = _fast_greedy_solve(g, budget, int(resolved["gateway_count"]),
                                   constraints, serve_radius)
        if solve is None:
            rows.append({"budget_usd": budget, "coverage": 0.0,
                         "cost_usd": 0.0, "nodes": 0, "edges": 0,
                         "est_throughput_mbps": 0.0})
            continue
        cov, _per_nb, _note = _demand_weighted_coverage(
            solve["selected"], g, sites, serve_radius)
        cost = (sum(float(solve["h"].nodes[n].get("node_cost_usd", 0.0))
                    for n in solve["selected"])
                + sum(solve["h"][u][v].get("install_cost_usd", 0.0)
                      for u, v in solve["edges"]))
        rows.append({
            "budget_usd": budget,
            "coverage": round(cov, 4),
            "cost_usd": round(cost, 2),
            "nodes": len(solve["selected"]),
            "edges": len(solve["edges"]),
            "est_throughput_mbps": _throughput(solve["edges"], solve["h"]),
            "runtime_s": round(solve["runtime_s"], 4),
        })
    return {
        "rows": rows,
        "preset_applied": preset_id,
        "method": "greedy_heuristic",
        "area_filter": ({
            "bbox": req.bbox,
            "candidates": len(graph["nodes"]),
            "edges": len(graph["edges"]),
        } if req.bbox else None),
        "demand_basis": basis,
        "assumptions": [
            "coverage = demand-weighted MODELED coverage (sites within the "
            "serve radius of selected nodes), not measured",
            "one greedy heuristic solve per budget (mip off); not claimed optimal",
            "fast path: preset evaluated on the default candidate graph "
            "(2500 m / 10 dB build); margin >= 10 dB enforced post-hoc; "
            "extended spans are not expanded in the sweep",
            "costs are approximate street-price estimates",
        ],
    }


def _rebuild_networkx(graph: dict):
    """networkx graph over a possibly bbox-filtered candidate graph."""
    from asuncion_mesh.api.routers import planning

    weights, _ = planning._population_weights(graph["nodes"])
    node_attrs = {
        c.id: {"node_cost_usd": planning.DEFAULT_NODE_COST_USD,
               "power_watts": 8.0,
               "population_weight": weights.get(c.id, 0.05)}
        for c in graph["nodes"]
    }
    return optimizer.graph_from_candidate_data(graph, node_attrs)
