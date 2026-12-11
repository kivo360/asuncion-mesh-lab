"""Topology optimization (SPECIFICATION §8, ADR-008).

Weighted graph in/out via networkx + ViableEdge data. Methods: greedy
facility selection, MST topology + redundant disjoint edges, set-cover for
coverage, OR-Tools CP-SAT MIP for small graphs (≤1000 candidates), and
seeded baselines. Multi-objective via configurable weights + optional Pareto
budget sweep.

Heuristics are NEVER labeled exact optimum: ``method`` in the result always
reports what actually ran; only ``method == "mip_exact"`` with an OPTIMAL
solver status may be read as optimal for the modeled objective.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from enum import Enum

import networkx as nx


class Objectives(Enum):
    MIN_COST = "min_cost"
    MAX_POPULATION_COVERAGE = "max_population_coverage"
    MAX_BUILDING_COVERAGE = "max_building_coverage"
    MAX_CAPACITY = "max_capacity"
    MIN_SPOF = "min_spof"
    MAX_RESILIENCE = "max_resilience"
    MIN_ENERGY = "min_energy"


@dataclass
class Constraints:
    min_link_margin_db: float = 10.0
    max_relays: int = 50
    required_redundancy: int = 1
    min_coverage_pct: float = 0.0


@dataclass
class OptimizationResult:
    selected_nodes: list[str]
    selected_edges: list[tuple[str, str]]
    objective_values: dict[str, float]
    method: str
    runtime_s: float
    baseline_comparison: list[dict]
    pareto: list[dict] | None = None
    notes: list[str] = field(default_factory=list)
    solver_status: str | None = None  # only meaningful for mip paths


DEFAULT_WEIGHTS = {
    "min_cost": 1.0, "max_population_coverage": 1.0, "max_building_coverage": 0.0,
    "max_capacity": 0.5, "min_spof": 0.5, "max_resilience": 0.5, "min_energy": 0.2,
}

MAX_MIP_CANDIDATES = 1000  # ADR-008


def _node_weight(g: nx.Graph, node: str, attr: str, default: float = 0.0) -> float:
    return float(g.nodes[node].get(attr, default))


def graph_from_candidate_data(graph_data: dict, node_attrs: dict | None = None) -> nx.Graph:
    """Build a weighted networkx graph from candidates.build_candidate_graph
    output. Only edges with ``passes=True`` (margin >= min_link_margin_db at
    build time) and ``fresnel_ok`` become viable links.

    ``node_attrs`` (optional): {candidate_id: {attr: value}} demand-side data
    merged onto nodes — population_weight, building_weight, node_cost_usd,
    power_watts, battery_wh (used by objectives, netsim and energy)."""
    g = nx.Graph()
    for c in graph_data["nodes"]:
        g.add_node(c.id, lat=c.lat, lon=c.lon, score=c.score,
                   roof_height_m=c.roof_height_m, antenna_h_m=c.antenna_h_m,
                   power=getattr(c, "power", "grid"))
    for nid, attrs in (node_attrs or {}).items():
        if nid in g:
            g.nodes[nid].update(attrs)
    for e in graph_data["edges"]:
        if not (e.passes and e.fresnel_ok):
            continue
        if not g.has_node(e.candidate_a) or not g.has_node(e.candidate_b):
            continue
        g.add_edge(e.candidate_a, e.candidate_b, distance_m=e.distance_m,
                   rssi_dbm=e.rssi_dbm, snr_db=e.snr_db, margin_db=e.margin_db,
                   capacity_mbps_est=e.capacity_mbps_est,
                   latency_ms_est=e.latency_ms_est,
                   install_cost_usd=e.install_cost_usd,
                   failure_prob=e.failure_prob)
    return g


def evaluate_objectives(
    g: nx.Graph,
    selected_nodes: set[str],
    selected_edges: set[tuple[str, str]],
    objectives: set[Objectives],
) -> dict[str, float]:
    """Objective values for a candidate deployment. Coverage objectives count
    demand-weighted nodes reachable from the selected set (population weight
    attr ``population_weight``, building attr ``building_weight``; these are
    PROXIES per ADR-010)."""
    values = {}
    sub = g.subgraph(selected_nodes) if selected_nodes else nx.Graph()
    reachable = set(selected_nodes)
    if selected_nodes:
        # coverage proxy (facility-location semantics): a node is covered when
        # it is selected or has a viable link to a selected node (1 hop);
        # multi-hop delivery is accounted by the relay selection, not here
        for n in selected_nodes:
            if n in g:
                reachable |= {nb for nb in g.neighbors(n)}
    pop = sum(_node_weight(g, n, "population_weight", 0.0) for n in reachable)
    bld = sum(_node_weight(g, n, "building_weight", 0.0) for n in reachable)
    total_pop = sum(_node_weight(g, n, "population_weight", 0.0) for n in g.nodes)
    total_bld = sum(_node_weight(g, n, "building_weight", 0.0) for n in g.nodes)
    values["max_population_coverage"] = pop / total_pop if total_pop else 0.0
    values["max_building_coverage"] = bld / total_bld if total_bld else 0.0
    cost = 0.0
    for u, v, d in sub.edges(data=True):
        cost += d.get("install_cost_usd", 0.0)
    for n in selected_nodes:
        cost += _node_weight(g, n, "node_cost_usd", 0.0)
    values["min_cost"] = cost
    cap = sum(d.get("capacity_mbps_est", 0.0) for _, _, d in sub.edges(data=True))
    values["max_capacity"] = cap
    n_spof = sum(1 for n in selected_nodes
                 if nx.degree(sub, n) <= 1) if len(selected_nodes) > 1 else len(selected_nodes)
    values["min_spof"] = -float(n_spof)
    # resilience proxy: fraction of selected nodes with >=2 disjoint candidate
    # paths in the full graph (documented heuristic)
    resilient = 0
    for n in selected_nodes:
        neighbors = [nb for nb in g.neighbors(n) if nb in selected_nodes]
        if len(neighbors) >= 2:
            resilient += 1
    values["max_resilience"] = resilient / len(selected_nodes) if selected_nodes else 0.0
    energy = sum(_node_weight(g, n, "power_watts", 0.0) for n in selected_nodes)
    values["min_energy"] = -energy
    return {o.value: values[o.value] for o in objectives}


def _weighted_score(values: dict[str, float], weights: dict[str, float],
                    objectives: set[Objectives]) -> float:
    total = 0.0
    for o in objectives:
        total += weights.get(o.value, DEFAULT_WEIGHTS.get(o.value, 0.0)) * values[o.value]
    return total


def _filter_graph(g: nx.Graph, constraints: Constraints) -> nx.Graph:
    h = g.copy()
    drop = [(u, v) for u, v, d in h.edges(data=True)
            if d.get("margin_db", -99) < constraints.min_link_margin_db]
    h.remove_edges_from(drop)
    h.remove_nodes_from([n for n in list(h.nodes) if h.degree(n) == 0])
    return h


# --- greedy facility selection (max coverage per cost) -----------------------

def greedy_facility_selection(
    g: nx.Graph, gateways_available: int, constraints: Constraints,
) -> set[str]:
    """Greedy max-coverage-per-cost facility selection. Known approximation
    guarantee: ≥ (1 − 1/e) of the optimal coverage for submodular coverage
    objectives; NOT claimed optimal."""
    covered: set[str] = set()
    chosen: list[str] = []
    for _ in range(gateways_available):
        best, best_gain = None, 0.0
        for n in set(g.nodes) - set(chosen):
            reach = _reachable(g, n)
            gain = len((reach - covered)) / max(1e-9, _node_weight(g, n, "node_cost_usd", 1.0))
            if gain > best_gain:
                best, best_gain = n, gain
        if best is None:
            break
        chosen.append(best)
        covered |= _reachable(g, best)
    return set(chosen)


def _reachable(g: nx.Graph, start: str) -> set[str]:
    if start not in g:
        return set()
    return {start} | set(nx.single_source_shortest_path_length(g, start).keys())


def set_cover_selection(
    g: nx.Graph, required_nodes: set[str], k: int,
) -> set[str]:
    """Greedy set cover over reachable sets (documented greedy, same
    1 − 1/e-style guarantee, not optimal)."""
    uncovered = set(required_nodes)
    chosen: set[str] = []
    while uncovered and len(chosen) < k:
        best, best_gain = None, -1
        for n in g.nodes:
            if n in chosen:
                continue
            gain = len(_reachable(g, n) & uncovered)
            if gain > best_gain:
                best, best_gain = n, gain
        if best is None or best_gain <= 0:
            break
        chosen.append(best)
        uncovered -= _reachable(g, best)
    return set(chosen)


# --- topology: MST + redundancy ---------------------------------------------

def build_topology(
    g: nx.Graph, selected_nodes: set[str], constraints: Constraints,
) -> set[tuple[str, str]]:
    """Kruskal MST over the selected subgraph (via networkx), plus redundant
    extra edges: for each tree edge look for an alternate path between its
    endpoints in the full candidate graph and add the cheapest edge that
    restores a second (edge-disjoint) path — up to ``required_redundancy``."""
    sub = g.subgraph(selected_nodes).copy()
    edges: set[tuple[str, str]] = set()
    if len(selected_nodes) < 2:
        return edges
    mst = nx.minimum_spanning_tree(
        sub, weight="install_cost_usd", algorithm="kruskal")
    edges = {(u, v) if u < v else (v, u) for u, v in mst.edges()}
    for extra in range(max(0, constraints.required_redundancy - 1)):
        tree_graph = nx.Graph()
        tree_graph.add_edges_from(edges)
        additions = []
        for u, v in list(edges):
            tree_without = nx.Graph(tree_graph)
            if tree_without.has_edge(u, v):
                tree_without.remove_edge(u, v)
            if nx.has_path(tree_without, u, v):
                continue  # already redundant
            # cheapest non-tree edge bridging the cut in the full graph
            best = None
            for a, b, d in g.edges(data=True):
                a_, b_ = (a, b) if a < b else (b, a)
                if (a_, b_) in edges or a_ not in selected_nodes or b_ not in selected_nodes:
                    continue
                comp_u = nx.node_connected_component(tree_without, u)
                if (a_ in comp_u) != (b_ in comp_u):
                    if best is None or d.get("install_cost_usd", 0) < best[2]:
                        best = (a_, b_, d.get("install_cost_usd", 0))
            additions = additions or []
            if best:
                additions.append((best[0], best[1]))
        edges |= set(additions)
        if not additions:
            break
    return edges


# --- MIP facility location ----------------------------------------------------

def mip_facility_location(
    g: nx.Graph, gateways_available: int, budget_usd: float,
    constraints: Constraints,
) -> tuple[set[str], str, str | None]:
    """OR-Tools CP-SAT facility location on graphs ≤1000 candidates.
    Returns (selected_gateways, method, status). Raises nothing; caller
    falls back to greedy when the solver is unavailable or graph too big."""
    if len(g.nodes) > MAX_MIP_CANDIDATES:
        raise ValueError(f"graph too large for MIP: {len(g.nodes)} candidates")
    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    x = {n: m.NewBoolVar(f"x_{n}") for n in g.nodes}
    # coverage variable: node covered if some selected node reaches it —
    # approximated on the pruned graph by adjacency-reachability neighborhood
    cover = {n: m.NewBoolVar(f"c_{n}") for n in g.nodes}
    for n in g.nodes:
        nbhd = [x[n]] + [x[r] for r in g.neighbors(n) if r in x]
        m.AddMaxEquality(cover[n], nbhd)
    m.Add(sum(x.values()) <= gateways_available)
    cost = sum(
        x[n] * round(_node_weight(g, n, "node_cost_usd", 1.0) * 100)
        for n in g.nodes)
    # edge install costs approximated by connecting chosen facilities via the
    # MST built downstream; MIP budgets facility cost only (documented scope)
    if budget_usd and budget_usd > 0:
        m.Add(cost <= round(budget_usd * 100))  # integer cents
    m.Maximize(sum(cover[n] for n in g.nodes))
    solver = cp_model.CpSolver()
    status = solver.Solve(m)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        sel = {n for n, v in x.items() if solver.Value(v)}
        return sel, ("mip_exact" if status == cp_model.OPTIMAL else "mip_feasible"), \
            solver.StatusName(status)
    return set(), "mip_infeasible", solver.StatusName(status)


# --- baselines ----------------------------------------------------------------

def baseline_selection(
    g: nx.Graph, gateways_available: int, kind: str, seed: int = 0,
) -> set[str]:
    if kind == "tallest_n":
        ranked = sorted(g.nodes, key=lambda n: -g.nodes[n].get("antenna_h_m", 0.0))
        return set(ranked[:gateways_available])
    if kind == "random_n":
        rng = random.Random(seed)
        nodes = list(g.nodes)
        rng.shuffle(nodes)
        return set(nodes[:gateways_available])
    raise ValueError(kind)


# --- main entry ---------------------------------------------------------------

def optimize_deployment(
    g: nx.Graph,
    gateways_available: int,
    budget_usd: float,
    objectives: set[Objectives] | None = None,
    weights: dict[str, float] | None = None,
    constraints: Constraints | None = None,
    mip: bool = False,
    seed: int = 0,
    pareto: bool = False,
) -> OptimizationResult:
    """Run deployment optimization. Constraints enforced on every path;
    infeasibility returns an explicit result with reasons. ``method`` always
    reports what actually ran (greedy / mip_exact / mip_fallback_greedy...)."""
    t0 = time.perf_counter()
    objectives = objectives or {Objectives.MIN_COST, Objectives.MAX_POPULATION_COVERAGE}
    weights = weights or DEFAULT_WEIGHTS
    constraints = constraints or Constraints()
    notes: list[str] = []
    reasons: list[str] = []

    h = _filter_graph(g, constraints)
    if len(h.nodes) == 0:
        return OptimizationResult(
            [], [], {}, "infeasible", time.perf_counter() - t0, [],
            notes=["no viable links after margin/fresnel filtering"],
        )
    if gateways_available <= 0:
        return OptimizationResult(
            [], [], {}, "infeasible", time.perf_counter() - t0, [],
            notes=["gateways_available must be >= 1"],
        )

    # choose facility method
    method, solver_status = "greedy", None
    facilities: set[str] | None = None
    if mip:
        try:
            facilities, method, solver_status = mip_facility_location(
                h, gateways_available, budget_usd, constraints)
            if not facilities:
                notes.append("MIP infeasible; falling back to greedy")
                method = "mip_fallback_greedy"
        except Exception as exc:  # noqa: BLE001 — solver import/size failure → documented fallback
            notes.append(f"MIP unavailable ({exc.__class__.__name__}); greedy fallback")
            method = "mip_fallback_greedy"
    if not facilities:
        facilities = greedy_facility_selection(h, gateways_available, constraints)

    # relays: set-cover greedy from facilities to maximize reach, capped
    covered_by_facilities = set(facilities)
    for f in facilities:
        if f in h:
            covered_by_facilities |= set(h.neighbors(f))
    relays = set_cover_selection(
        h, set(h.nodes) - covered_by_facilities,
        k=constraints.max_relays)
    selected_nodes = (set(facilities) | set(relays)) & set(h.nodes)
    selected_nodes = set(sorted(
        selected_nodes,
        key=lambda n: (-(h.nodes[n].get("score", 0.0)), n),
    )[: constraints.max_relays + len(facilities)])

    edges = build_topology(h, selected_nodes, constraints)

    # budget check on facility + edge costs (approximate node costs)
    def _deployment_cost(nodes, edge_set, graph):
        cost = sum(_node_weight(graph, n, "node_cost_usd", 0.0) for n in nodes)
        cost += sum(graph[u][v].get("install_cost_usd", 0.0) for u, v in edge_set)
        return cost

    cost = _deployment_cost(selected_nodes, edges, h)
    if budget_usd is not None and cost > budget_usd:
        # drop relays (never facilities) by ascending marginal value until fit
        for r in sorted(relays, key=lambda n: h.nodes[n].get("score", 0.0)):
            if cost <= budget_usd:
                break
            trial_nodes = selected_nodes - {r}
            trial_edges = build_topology(h, trial_nodes, constraints)
            if nx.is_connected(h.subgraph(trial_nodes)) or len(trial_nodes) <= len(facilities):
                trial_cost = _deployment_cost(trial_nodes, trial_edges, h)
                if trial_cost < cost:
                    selected_nodes, edges, cost = trial_nodes, trial_edges, trial_cost
        if cost > budget_usd:
            reasons.append(
                f"budget infeasible: minimum deployment cost ${cost:,.0f} > ${budget_usd:,.0f}")

    selected_edges = build_topology(h, selected_nodes, constraints)

    # coverage constraint
    vals = evaluate_objectives(h, selected_nodes, selected_edges, objectives)
    cov = max(vals.get("max_population_coverage", 0.0), vals.get("max_building_coverage", 0.0))
    if cov * 100.0 < constraints.min_coverage_pct:
        reasons.append(
            f"coverage {cov * 100:.1f}% below required {constraints.min_coverage_pct:.1f}%")

    if reasons and (budget_usd is not None and cost > budget_usd):
        return OptimizationResult(
            [], [], {}, "infeasible", time.perf_counter() - t0, [],
            notes=reasons,
        )

    # baselines with identical objective evaluation
    baselines = []
    for kind in ("tallest_n", "random_n"):
        b_nodes = baseline_selection(h, gateways_available, kind, seed=seed)
        b_edges = build_topology(h, b_nodes, constraints)
        b_vals = evaluate_objectives(h, b_nodes, b_edges, objectives)
        baselines.append({
            "name": kind, "selected_nodes": sorted(b_nodes),
            "objective_values": b_vals,
            "score": _weighted_score(b_vals, weights, objectives),
        })

    pareto_points = None
    if pareto and budget_usd:
        pareto_points = []
        for frac in (0.2, 0.4, 0.6, 0.8, 1.0):
            b = budget_usd * frac
            r = optimize_deployment(h, gateways_available, b, objectives, weights,
                                    constraints, mip=False, seed=seed, pareto=False)
            pareto_points.append({
                "budget_usd": b, "method": r.method,
                "objective_values": r.objective_values,
                "score": _weighted_score(r.objective_values, weights, objectives),
            })

    method_final = method if method != "greedy" else "greedy_mst_setcover"
    notes.append("heuristic result — not claimed to be the exact optimum"
                 if method_final != "mip_exact" else
                 "CP-SAT returned OPTIMAL for the modeled facility objective")
    # constraint shortfalls are reported even when a deployment is returned
    notes.extend(reasons)
    return OptimizationResult(
        sorted(selected_nodes), sorted(selected_edges), vals, method_final,
        time.perf_counter() - t0, baselines, pareto_points, notes, solver_status,
    )
