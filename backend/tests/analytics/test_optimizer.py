"""Optimizer tests on tiny hand-solvable synthetic graphs."""

from __future__ import annotations

import networkx as nx
import pytest

from asuncion_mesh.optimizer import (
    Constraints, Objectives, evaluate_objectives,
    graph_from_candidate_data, optimize_deployment,
)
from asuncion_mesh.candidates import Candidate, ViableEdge


def _edge(a, b, d_m, margin=20.0, capacity=100.0, cost=50.0):
    return ViableEdge(
        candidate_a=a, candidate_b=b, distance_m=d_m, rssi_dbm=-60.0,
        snr_db=margin, margin_db=margin, passes=margin >= 10, fresnel_ok=True,
        required_mount_boost_m=0.0, capacity_mbps_est=capacity,
        latency_ms_est=d_m / 200000.0 * 1000.0 + 2.0,
        install_cost_usd=cost, failure_prob=0.02)


def hand_graph():
    """Diamond: G—A, G—B, A—C, B—C, A—D, B—D, C—D.

    Optimal facility set for gateways_available=1 maximizing coverage:
    gateway at G covers A,B,C,D (G is the hub). Node costs: G=0, others 10.
    """
    nodes = {
        "G": {"lat": -25.28, "lon": -57.63, "node_cost_usd": 0.0,
              "population_weight": 0.0, "building_weight": 0.0,
              "antenna_h_m": 20.0, "score": 1.0},
        "A": {"lat": -25.281, "lon": -57.63, "node_cost_usd": 10.0,
              "population_weight": 10.0, "building_weight": 2.0, "antenna_h_m": 8.0},
        "B": {"lat": -25.279, "lon": -57.63, "node_cost_usd": 10.0,
              "population_weight": 10.0, "building_weight": 2.0, "antenna_h_m": 12.0},
        "C": {"lat": -25.28, "lon": -57.631, "node_cost_usd": 10.0,
              "population_weight": 5.0, "building_weight": 1.0, "antenna_h_m": 6.0},
        "D": {"lat": -25.28, "lon": -57.629, "node_cost_usd": 10.0,
              "population_weight": 5.0, "building_weight": 1.0, "antenna_h_m": 5.0},
    }
    edges = [
        _edge("G", "A", 110), _edge("G", "B", 110),
        _edge("A", "C", 120), _edge("B", "C", 120),
        _edge("A", "D", 120), _edge("B", "D", 120),
        _edge("C", "D", 220),
    ]
    graph = {"nodes": [Candidate(id=n, lat=d["lat"], lon=d["lon"], ground_elev_m=50,
                                 roof_height_m=max(1.0, d["antenna_h_m"] - 2.0),
                                 antenna_h_m=d["antenna_h_m"], score=0.5,
                                 height_confidence="high")
                       for n, d in nodes.items()],
             "edges": edges, "pairs_evaluated": len(edges)}
    return graph_from_candidate_data(graph)


OBJ = {Objectives.MAX_POPULATION_COVERAGE, Objectives.MIN_COST}


def test_greedy_at_least_submodular_guarantee():
    g = hand_graph()
    # optimal coverage with 1 gateway (hub G) = 1.0; greedy must hit >= 1 - 1/e
    result = optimize_deployment(g, 1, 1000.0, OBJ, None,
                                 Constraints(max_relays=4), mip=False)
    assert result.objective_values["max_population_coverage"] >= 1.0 - 1.0 / math_e()


def math_e():
    import math
    return math.e


def test_mip_exact_provable_optimum():
    g = hand_graph()
    result = optimize_deployment(g, 1, 1000.0, OBJ, None,
                                 Constraints(max_relays=4), mip=True)
    assert result.method == "mip_exact"
    assert result.solver_status == "OPTIMAL"
    assert "G" in result.selected_nodes  # hub is the provable optimal facility
    assert result.objective_values["max_population_coverage"] == pytest.approx(1.0)


def test_baselines_present_with_objective_values():
    g = hand_graph()
    result = optimize_deployment(g, 1, 1000.0, OBJ, None, Constraints(), mip=False)
    names = [b["name"] for b in result.baseline_comparison]
    assert "tallest_n" in names and "random_n" in names
    for b in result.baseline_comparison:
        assert set(OBJ) <= set(o.value if hasattr(o, "value") else o
                               for o in b["objective_values"].keys()) | set()


def test_budget_infeasible_returns_reasons():
    g = hand_graph()
    result = optimize_deployment(g, 1, 1.0, OBJ, None, Constraints(), mip=False)
    assert result.method == "infeasible"
    assert result.selected_nodes == []
    assert any("budget infeasible" in n for n in result.notes)


def test_required_redundancy_two_survives_single_node_failure():
    g = hand_graph()
    cons = Constraints(required_redundancy=2, max_relays=4)
    result = optimize_deployment(g, 1, 5000.0, OBJ, None, cons, mip=False)
    h = g.copy()
    h.remove_edges_from([e for e in g.edges if e not in
                         {(u, v) if u < v else (v, u) for u, v in result.selected_edges}])
    # remove each selected non-gateway node; graph must stay connected to G
    for victim in result.selected_nodes:
        if victim == "G":
            continue
        trial = h.copy()
        trial.remove_node(victim)
        assert nx.is_connected(trial), f"removing {victim} partitions the deployment"


def test_margin_constraint_filters_edges():
    g = hand_graph()
    # raise required margin above all edge margins → infeasible (no links)
    result = optimize_deployment(g, 1, 5000.0, OBJ, None,
                                 Constraints(min_link_margin_db=99.0), mip=False)
    assert result.method == "infeasible"


def test_pareto_sweep_five_points():
    g = hand_graph()
    result = optimize_deployment(g, 1, 400.0, OBJ, None, Constraints(),
                                 mip=False, pareto=True)
    assert result.pareto is not None
    assert len(result.pareto) == 5


def test_objective_values_keys_match_objectives():
    g = hand_graph()
    objs = {Objectives.MAX_CAPACITY, Objectives.MIN_ENERGY}
    vals = evaluate_objectives(g, {"G", "A"}, {("G", "A")}, objs)
    assert set(vals.keys()) == {o.value for o in objs}
