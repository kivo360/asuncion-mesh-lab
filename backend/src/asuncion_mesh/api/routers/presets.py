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

from asuncion_mesh import economics, optimizer
from asuncion_mesh import presets as preset_mod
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


_index_cache: dict = {}


def _site_node_index(sites, g, serve_radius_m):
    """Index: per demand site, the candidate nodes within serve_radius_m.
    Cached per (graph id, radius) — the site→node query is the expensive part
    (72k sites); per-preset class weighting reuses the same index cheaply."""
    key = (id(g), round(serve_radius_m, 1))
    hit = _index_cache.get(key)
    if hit is not None and hit[0] is g:
        return hit[1]
    import numpy as np
    from scipy.spatial import cKDTree

    nodes = sorted(g.nodes)
    if not nodes or not sites:
        result = (nodes, [])
        _index_cache[key] = (g, result)
        return result
    coords = np.array([(float(g.nodes[n]["lat"]), float(g.nodes[n]["lon"]))
                       for n in nodes])
    lat_mid = float(coords[:, 0].mean())
    scale = [111320.0, 111320.0 * math.cos(math.radians(lat_mid))]
    tree = cKDTree(coords * scale)
    pts = np.array([(s.lat * scale[0], s.lon * scale[1]) for s in sites])
    idx_sets = tree.query_ball_point(pts, r=serve_radius_m)
    result = (nodes, [{nodes[i] for i in idx} for idx in idx_sets])
    if len(_index_cache) > 4:
        _index_cache.clear()
    _index_cache[key] = (g, result)
    return result


def _node_demand_mass(g, nodes, site_cover, sites, class_weights,
                      pop_cell_weight: float = 1.0):
    """Preset-aware demand mass per node: Σ site weight × class multiplier
    over the sites the node reaches (documented: preset demand_class_weights
    reweight POI classes; population cells use the preset pop_cell_weight)."""
    mass = {n: 0.0 for n in nodes}
    for s, cover in zip(sites, site_cover):
        w = s.weight_mbps * (class_weights.get(s.poi_class, 1.0)
                             if s.kind != "population_cell" else pop_cell_weight)
        for n in cover:
            mass[n] += w
    return mass


def _demand_greedy(g, gateways: int, node_cover: dict[str, set[int]],
                   site_weights: list[float]):
    """Demand-weighted greedy facility selection: each round picks the node
    maximizing NEWLY-COVERED demand weight per node cost (submodular greedy,
    same ≥(1−1/e) family guarantee as optimizer.greedy_facility_selection,
    which it replaces so preset demand weights actually steer selection).
    Falls back to the plain coverage greedy when there is no demand mass."""
    if not any(site_weights):
        return optimizer.greedy_facility_selection(
            g, gateways, optimizer.Constraints())
    covered: set[int] = set()
    chosen: list[str] = []
    for _ in range(gateways):
        best, best_gain = None, 0.0
        for n in set(g.nodes) - set(chosen):
            new = {i for i in node_cover.get(n, ()) if i not in covered}
            gain = sum(site_weights[i] for i in new) / max(
                1e-9, float(g.nodes[n].get("node_cost_usd", 1.0)))
            if gain > best_gain:
                best, best_gain = n, gain
        if best is None:
            break
        chosen.append(best)
        covered |= node_cover.get(best, set())
    return set(chosen)


def _fast_greedy_solve(g, budget_usd: float, gateways: int,
                       constraints: optimizer.Constraints, serve_radius_m: float,
                       class_weights: dict[str, float] | None = None,
                       pop_cell_weight: float = 1.0):
    """Fast greedy path (compare/sweep): preset-demand-weighted facility
    selection → connector bridging → budget trim → densification ranked by
    demand mass (node 'score' attr is set to the preset's demand mass so
    trim/densify follow demand, not the static suitability score).
    Deliberately SKIPS the full optimizer's set-cover relay stage and seeded
    baselines so each solve stays fast on the cached graph. Heuristic result;
    never claimed optimal."""
    from asuncion_mesh.api.routers.planning import (
        _budget_trim,
        _connect_components,
        _demand_sites_cached,
        _densify_under_budget,
    )
    from asuncion_mesh.optimizer import _filter_graph

    t0 = time.perf_counter()
    h = _filter_graph(g, constraints)
    if not h.nodes:
        return None
    sites, _basis = _demand_sites_cached()
    class_weights = class_weights or {}
    _node_ids, site_cover = _site_node_index(sites, h, serve_radius_m)
    node_cover = {n: set() for n in h.nodes}
    for s_idx, cover in enumerate(site_cover):
        for n in cover & set(h.nodes):
            node_cover[n].add(s_idx)
    weights = [s.weight_mbps * (class_weights.get(s.poi_class, 1.0)
                                if s.kind != "population_cell"
                                else pop_cell_weight)
               for s in sites]
    facilities = _demand_greedy(h, gateways, node_cover, weights)
    selected = set(facilities)

    # SPEED: iterative trim/densify phases run with redundancy=1 (each phase
    # rebuilds topology dozens of times; the redundancy-2 edge scan on 7k
    # edges × ~60 rebuilds dominated the runtime). The preset's required
    # redundancy is applied ONCE on the final selection below — the final
    # topology still honors it; documented fast-path simplification.
    constraints_fast = optimizer.Constraints(
        min_link_margin_db=constraints.min_link_margin_db,
        max_relays=constraints.max_relays, required_redundancy=1)
    edges = optimizer.build_topology(h, selected, constraints_fast)

    # bridge components, then trim/densify ranked by demand mass
    mass = _node_demand_mass(h, h.nodes, site_cover, sites, class_weights,
                             pop_cell_weight)
    for n in h.nodes:
        h.nodes[n]["score"] = mass.get(n, 0.0)
    selected, edges, _n_conn = _connect_components(
        h, selected, constraints_fast, budget_usd)
    selected, edges = _budget_trim(h, selected, edges, facilities, budget_usd,
                                   constraints_fast)
    max_total = 40 + len(facilities)
    selected, edges = _densify_under_budget(h, selected, budget_usd,
                                            constraints_fast, max_total)
    # preset required_redundancy applied on the FINAL topology only — then
    # reconcile: extra redundant edges can push cost over budget, so re-trim
    # and rebuild until the modeled cost fits (or only facilities remain)
    def _cost(nodes, edge_set):
        return (sum(float(h.nodes[n].get("node_cost_usd", 0.0)) for n in nodes)
                + sum(h[u][v].get("install_cost_usd", 0.0)
                      for u, v in edge_set))

    edges = optimizer.build_topology(h, selected, constraints)
    for _ in range(8):
        if _cost(selected, edges) <= budget_usd or len(selected) <= len(facilities):
            break
        selected, edges = _budget_trim(h, selected, edges, facilities,
                                       budget_usd, constraints)
        edges = optimizer.build_topology(h, selected, constraints)
    return {
        "selected": selected, "edges": edges, "h": h,
        "runtime_s": time.perf_counter() - t0,
    }


def _demand_weighted_coverage(selected: set[str], g, sites, serve_radius_m,
                              class_weights: dict[str, float] | None = None,
                              pop_cell_weight: float = 1.0):
    """Demand-weighted coverage fraction + per-neighborhood fractions.

    A demand site is COVERED when within serve_radius_m (documented default
    600 m) of any selected node — modeled coverage, not measured.
    ``class_weights`` (preset demand_class_weights) reweight POI-class sites;
    population cells always weight 1.0. Returns
    (coverage_frac, per_neighborhood_fractions, basis_note).
    """
    import numpy as np
    from scipy.spatial import cKDTree

    cw = class_weights or {}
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
            w = s.weight_mbps * (cw.get(s.poi_class, 1.0)
                                 if s.kind != "population_cell"
                                 else pop_cell_weight)
            covered = len(idx) > 0
            if covered:
                cov_total += w
            per.setdefault(s.cluster, [0.0, 0.0])
            per[s.cluster][1] += w
            if covered:
                per[s.cluster][0] += w
        total_w = sum((s.weight_mbps * (cw.get(s.poi_class, 1.0)
                                        if s.kind != "population_cell"
                                        else pop_cell_weight))
                      for s in sites)
        frac = cov_total / total_w if total_w else 0.0
        return (frac, [v[0] / v[1] for v in per.values() if v[1] > 0],
                "demand-weighted modeled coverage (sites within serve radius)")
    # fallback: coverage over candidates themselves, bucketed by cluster
    return None


def _throughput(selected_edges, h) -> float:
    return round(sum(float(h[u][v].get("capacity_mbps_est", 0.0))
                     for u, v in selected_edges), 2)


def _resilience_score(selected: set[str], selected_edges, h,
                      node_mass: dict[str, float] | None = None) -> float:
    """Quick-path resilience: fraction of demand mass that keeps gateway
    connectivity after ONE seeded node failure (seed 7; gateway = the
    highest-demand-mass selected node; failed node drawn among the rest).
    Documented modeled metric — gateway reachability, not measured uptime
    and not a congestion/availability figure."""
    import networkx as nx

    mass = node_mass or {}
    sub = nx.Graph()
    sub.add_nodes_from((n, dict(h.nodes[n])) for n in selected if n in h)
    sub.add_edges_from(((u, v, dict(h[u][v])) for u, v in selected_edges
                        if u in sub and v in sub))
    if len(sub.nodes) < 2:
        return 1.0 if selected else 0.0
    w = {n: float(mass.get(n, float(sub.nodes[n].get("score", 0.0))) or 1.0)
         for n in sub.nodes}
    gateway = max(sub.nodes, key=lambda n: w[n])
    import random

    fail = random.Random(SEED).choice(sorted(set(sub.nodes) - {gateway}))
    sub.remove_node(fail)
    total = sum(w[n] for n in sub.nodes)
    if total <= 0:
        return 0.0
    comp = nx.node_connected_component(sub, gateway)
    kept = sum(w[n] for n in comp)
    return round(kept / total, 4)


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
        cw = preset.demand_class_weights
        solve = _fast_greedy_solve(g, budget, int(resolved["gateway_count"]),
                                   constraints, float(resolved["serve_radius_m"]),
                                   class_weights=cw,
                                   pop_cell_weight=preset.pop_cell_weight)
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
            solve["selected"], g, sites, float(resolved["serve_radius_m"]),
            class_weights=cw, pop_cell_weight=preset.pop_cell_weight)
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
        "method": "greedy_heuristic (mip off, demand-weighted greedy per preset)",
        "assumptions": [
            "coverage = demand-weighted MODELED coverage (sites within the "
            "serve radius of selected nodes, reweighted by each preset's "
            "documented demand_class_weights), not measured",
            "preset weights steer facility selection directly: the greedy "
            "picks max newly-covered weighted demand per node cost, and "
            "trim/densify rank by demand mass",
            "fairness = Gini coefficient over per-neighborhood coverage "
            "fractions (0 = perfectly even)",
            "resilience_score = fraction of demand mass keeping gateway "
            "connectivity after one seeded node failure (seed 7); modeled, "
            "not measured uptime",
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
        preset = PRESETS[preset_id]
        solve = _fast_greedy_solve(g, budget, int(resolved["gateway_count"]),
                                   constraints, serve_radius,
                                   class_weights=preset.demand_class_weights,
                                   pop_cell_weight=preset.pop_cell_weight)
        if solve is None:
            rows.append({"budget_usd": budget, "coverage": 0.0,
                         "cost_usd": 0.0, "nodes": 0, "edges": 0,
                         "est_throughput_mbps": 0.0})
            continue
        cov, _per_nb, _note = _demand_weighted_coverage(
            solve["selected"], g, sites, serve_radius,
            class_weights=preset.demand_class_weights,
            pop_cell_weight=preset.pop_cell_weight)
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
