"""Optimizer tests on tiny hand-solvable synthetic graphs.

Fixtures:
  star  — hub G + leaves A,B,C,D. Provably optimal 1-gateway facility = G
          (adjacency coverage: G covers all 5 nodes, any leaf covers 2).
  ring  — 5-cycle; build_topology with required_redundancy=2 must close the
          cycle so any single node removal stays connected.
"""

from __future__ import annotations

import math

import networkx as nx
import pytest

from asuncion_mesh.candidates import Candidate, ViableEdge
from asuncion_mesh.optimizer import (
    Constraints,
    Objectives,
    build_topology,
    evaluate_objectives,
    graph_from_candidate_data,
    optimize_deployment,
)


def _edge(a, b, d_m, margin=20.0, capacity=100.0, cost=50.0):
    return ViableEdge(
        candidate_a=a, candidate_b=b, distance_m=d_m, rssi_dbm=-60.0,
        snr_db=margin, margin_db=margin, passes=margin >= 10, fresnel_ok=True,
        required_mount_boost_m=0.0, capacity_mbps_est=capacity,
        latency_ms_est=d_m / 200000.0 * 1000.0 + 2.0,
        install_cost_usd=cost, failure_prob=0.02)


def _cand(n, lat, lon, antenna_h):
    return Candidate(id=n, lat=lat, lon=lon, ground_elev_m=50.0,
                     roof_height_m=antenna_h - 2.0, antenna_h_m=antenna_h,
                     score=0.5, height_confidence="high")


def _node_attrs(nodes):
    return nodes


def star_graph():
    nodes = {
        "G": {"lat": -25.2800, "lon": -57.6300, "node_cost_usd": 10.0,
              "population_weight": 0.0, "building_weight": 0.0, "antenna_h_m": 20.0},
        "A": {"lat": -25.2810, "lon": -57.6300, "node_cost_usd": 10.0,
              "population_weight": 10.0, "building_weight": 2.0, "antenna_h_m": 8.0},
        "B": {"lat": -25.2790, "lon": -57.6300, "node_cost_usd": 10.0,
              "population_weight": 10.0, "building_weight": 2.0, "antenna_h_m": 12.0},
        "C": {"lat": -25.2800, "lon": -57.6310, "node_cost_usd": 10.0,
              "population_weight": 5.0, "building_weight": 1.0, "antenna_h_m": 6.0},
        "D": {"lat": -25.2800, "lon": -57.6290, "node_cost_usd": 10.0,
              "population_weight": 5.0, "building_weight": 1.0, "antenna_h_m": 5.0},
    }
    edges = [_edge("G", n, 110) for n in ("A", "B", "C", "D")]
    return graph_from_candidate_data({
        "nodes": [_cand(n, d["lat"], d["lon"], d["antenna_h_m"]) for n, d in nodes.items()],
        "edges": edges, "pairs_evaluated": len(edges)},
        node_attrs={n: {k: v for k, v in d.items()
                        if k not in ("lat", "lon", "antenna_h_m")}
                    for n, d in nodes.items()}), nodes


def ring_graph():
    names = ["R1", "R2", "R3", "R4", "R5"]
    nodes = {n: {"lat": -25.28 + i * 0.0005, "lon": -57.63 + i * 0.0005,
                 "node_cost_usd": 5.0, "population_weight": 10.0,
                 "building_weight": 1.0, "antenna_h_m": 10.0}
             for i, n in enumerate(names)}
    pairs = list(zip(names, names[1:] + names[:1]))
    edges = [_edge(a, b, 120) for a, b in pairs]
    return graph_from_candidate_data({
        "nodes": [_cand(n, d["lat"], d["lon"], d["antenna_h_m"]) for n, d in nodes.items()],
        "edges": edges, "pairs_evaluated": len(edges)},
        node_attrs={n: {k: v for k, v in d.items()
                        if k not in ("lat", "lon", "antenna_h_m")}
                    for n, d in nodes.items()}), pairs


OBJ = {Objectives.MAX_POPULATION_COVERAGE, Objectives.MIN_COST}


def test_greedy_meets_submodular_coverage_guarantee():
    g, _ = star_graph()
    result = optimize_deployment(g, 1, 1000.0, OBJ, None,
                                 Constraints(max_relays=4), mip=False)
    assert result.objective_values["max_population_coverage"] >= 1.0 - 1.0 / math.e


def test_mip_exact_provable_optimum():
    g, _ = star_graph()
    result = optimize_deployment(g, 1, 1000.0, OBJ, None,
                                 Constraints(max_relays=4), mip=True)
    assert result.method == "mip_exact"
    assert result.solver_status == "OPTIMAL"
    assert "G" in result.selected_nodes  # hub is the provable optimal facility
    assert result.objective_values["max_population_coverage"] == pytest.approx(1.0)


def test_baselines_present_with_objective_values():
    g, _ = star_graph()
    result = optimize_deployment(g, 1, 1000.0, OBJ, None, Constraints(), mip=False)
    names = [b["name"] for b in result.baseline_comparison]
    assert "tallest_n" in names and "random_n" in names
    for b in result.baseline_comparison:
        assert {o.value for o in OBJ} <= set(b["objective_values"].keys())


def test_budget_infeasible_returns_reasons():
    g, _ = star_graph()
    # every facility costs >= 10 USD; a 5 USD budget cannot place any
    result = optimize_deployment(g, 1, 5.0, OBJ, None, Constraints(), mip=False)
    assert result.method == "infeasible"
    assert result.selected_nodes == []
    assert any("budget" in n for n in result.notes)


def test_redundant_topology_survives_single_node_failure():
    g, _ = ring_graph()
    cons = Constraints(required_redundancy=2)
    all_nodes = set(g.nodes)
    edges = build_topology(g, all_nodes, cons)
    h = nx.Graph()
    h.add_nodes_from(all_nodes)
    h.add_edges_from(edges)
    # at least one extra edge beyond the spanning tree closed the cycle
    assert len(edges) >= len(all_nodes)
    for victim in all_nodes:
        trial = h.copy()
        trial.remove_node(victim)
        assert nx.is_connected(trial), f"removing {victim} partitions the ring"


def test_margin_constraint_filters_edges():
    g, _ = star_graph()
    result = optimize_deployment(g, 1, 5000.0, OBJ, None,
                                 Constraints(min_link_margin_db=99.0), mip=False)
    assert result.method == "infeasible"


def test_pareto_sweep_five_points():
    g, _ = star_graph()
    result = optimize_deployment(g, 1, 400.0, OBJ, None, Constraints(),
                                 mip=False, pareto=True)
    assert result.pareto is not None
    assert len(result.pareto) == 5


def test_objective_values_keys_match_objectives():
    g, _ = star_graph()
    objs = {Objectives.MAX_CAPACITY, Objectives.MIN_ENERGY}
    vals = evaluate_objectives(g, {"G", "A"}, {("G", "A")}, objs)
    assert set(vals.keys()) == {o.value for o in objs}


def test_method_reported_is_not_optimum_claim():
    g, _ = star_graph()
    result = optimize_deployment(g, 1, 1000.0, OBJ, None, Constraints(), mip=False)
    assert result.method != "mip_exact"
    assert any("not claimed" in n for n in result.notes)
