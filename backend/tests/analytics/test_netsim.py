"""Netsim tests: seeded reproducibility, rerouting, geo-correlation,
partitions, congestion. All synthetic graphs."""

from __future__ import annotations

import networkx as nx
import pytest

from asuncion_mesh.netsim import (
    SimParams,
    TrafficDemand,
    apply_failure,
    monte_carlo_resilience,
    simulate_network,
)


def ring_graph_with_two_gateways():
    """A—B—C—D—E—F—A ring; gateways A and D. Every demand has two disjoint
    routes → single-node failures reroute."""
    g = nx.Graph()
    for i, n in enumerate("ABCDEF"):
        g.add_node(n, lat=-25.28 + i * 0.0005, lon=-57.63 + i * 0.0005,
                   power="solar_battery", battery_wh=100.0)
    for a, b in [("A", "B"), ("B", "C"), ("C", "D"), ("D", "E"), ("E", "F"), ("F", "A")]:
        g.add_edge(a, b, capacity_mbps_est=100.0, latency_ms_est=5.0, margin_db=20.0)
    return g


GATEWAYS = ["A", "D"]


def test_same_seed_identical_time_series():
    g = ring_graph_with_two_gateways()
    demands = [TrafficDemand("B", 30.0), TrafficDemand("E", 40.0)]
    p = SimParams(seed=42, duration_s=10, gateway_ids=GATEWAYS)
    r1 = simulate_network(g, demands, p)
    r2 = simulate_network(g, demands, p)
    assert r1.time_series == r2.time_series  # full TimeSlice equality
    assert r1.summary == r2.summary


def test_single_node_failure_reroutes_via_alternate_path():
    g = ring_graph_with_two_gateways()
    demands = [TrafficDemand("C", 20.0)]
    p = SimParams(seed=1, duration_s=5, gateway_ids=GATEWAYS)
    baseline = simulate_network(g, demands, p)
    assert baseline.summary["avg_routed_mbps"] == pytest.approx(20.0)
    effect = apply_failure(g, "single_node", params={"node_id": "B"})
    damaged = simulate_network(g, demands, p, failure=effect)
    assert damaged.summary["avg_routed_mbps"] == pytest.approx(20.0)
    # reroute PROOF: every utilized edge avoids the failed node B entirely
    for slice_ in damaged.time_series:
        for (u, v), util in slice_.utilization.items():
            if util > 0:
                assert "B" not in (u, v), f"traffic still traverses failed B via {u}-{v}"
    assert "B" not in damaged.summary["isolated_nodes"]
    assert "C" not in damaged.summary["isolated_nodes"]


def test_geo_correlated_drops_only_epicenter_radius():
    g = ring_graph_with_two_gateways()
    effect = apply_failure(g, "geo_correlated", seed=0, params={
        "epicenter_lat": g.nodes["C"]["lat"], "epicenter_lon": g.nodes["C"]["lon"],
        "radius_m": 60.0})
    assert effect.removed_nodes == {"C"}  # adjacent nodes are ~55.7 m apart in lat but 57.8 lon
    effect_wide = apply_failure(g, "geo_correlated", seed=0, params={
        "epicenter_lat": g.nodes["C"]["lat"], "epicenter_lon": g.nodes["C"]["lon"],
        "radius_m": 100000.0})
    assert len(effect_wide.removed_nodes) == len(g.nodes)


def test_partitions_detected_and_demand_sources_reported():
    g = ring_graph_with_two_gateways()
    # remove both gateways → every source partitioned
    effect = apply_failure(g, "multi_node", params={"node_ids": ["A", "D"]})
    p = SimParams(seed=0, duration_s=5, gateway_ids=GATEWAYS)
    result = simulate_network(g, [TrafficDemand("B", 10.0)], p, failure=effect)
    assert result.summary["partitions"]
    assert result.summary["partitioned_demand_sources"] == ["B"]
    assert result.summary["avg_dropped_mbps"] == pytest.approx(10.0)


def test_city_power_drops_batteryless_grid_nodes():
    g = ring_graph_with_two_gateways()
    g.nodes["C"]["power"] = "grid"
    g.nodes["C"]["battery_wh"] = 0.0
    effect = apply_failure(g, "city_power", seed=0)
    assert effect.removed_nodes == {"C"}


def test_weather_degradation_drops_low_margin_edges():
    g = ring_graph_with_two_gateways()
    g["A"]["B"]["margin_db"] = 5.0  # below a 10 dB weather penalty
    effect = apply_failure(g, "weather", seed=0, params={"degradation_db": 10.0})
    assert (("A", "B") in effect.removed_edges)


def test_congestion_drops_traffic():
    g = ring_graph_with_two_gateways()
    # bottleneck: single gateway A, two flows totalling > capacity on A—B
    demands = [TrafficDemand("B", 80.0), TrafficDemand("C", 80.0)]
    p = SimParams(seed=7, duration_s=5, gateway_ids=["A"])
    result = simulate_network(g, demands, p)
    assert result.summary["avg_dropped_mbps"] > 0
    assert any(s.congested_edges for s in result.time_series)
    # proportional sharing documented: routed < total
    assert result.summary["avg_routed_mbps"] < 160.0


def test_emergency_multiplier_scales_demand():
    g = ring_graph_with_two_gateways()
    p1 = SimParams(seed=3, duration_s=3, gateway_ids=GATEWAYS, emergency_multiplier=1.0)
    p2 = SimParams(seed=3, duration_s=3, gateway_ids=GATEWAYS, emergency_multiplier=2.0)
    demands = [TrafficDemand("B", 10.0)]
    r1 = simulate_network(g, demands, p1)
    r2 = simulate_network(g, demands, p2)
    assert r2.summary["avg_routed_mbps"] == pytest.approx(
        r1.summary["avg_routed_mbps"] * 2.0)


def test_monte_carlo_seeded_reproducible():
    g = ring_graph_with_two_gateways()
    p = SimParams(seed=11, duration_s=1, gateway_ids=GATEWAYS)
    mc1 = monte_carlo_resilience(g, p, n_runs=30, failure_kind="random_nodes", p=0.2)
    mc2 = monte_carlo_resilience(g, p, n_runs=30, failure_kind="random_nodes", p=0.2)
    assert mc1["availability"]["mean"] == mc2["availability"]["mean"]
    assert mc1["partition_probability"] == mc2["partition_probability"]
    assert mc1["isolation_risk_per_node"] == mc2["isolation_risk_per_node"]
    assert 0.0 <= mc1["availability"]["mean"] <= 1.0
    assert 0.0 <= mc1["partition_probability"] <= 1.0
