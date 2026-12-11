"""Graph-based network simulation (SPECIFICATION §9, ADR-009 tier).

Graph routing + per-time-slice capacity sharing; NOT a discrete-event packet
simulator (documented scope decision). Simulated results are never presented
as measurements. All randomness is seeded — same seed reproduces identical
time series.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from itertools import pairwise

import networkx as nx


@dataclass
class TrafficDemand:
    node_id: str
    demand_mbps: float


@dataclass
class SimParams:
    seed: int = 0
    time_step_s: float = 1.0
    duration_s: int = 60
    routing: str = "shortest_path_latency"  # shortest_path_latency | shortest_path_hops
    gateway_ids: list[str] = field(default_factory=list)
    link_capacity_from: str = "capacity_mbps_est"
    emergency_multiplier: float = 1.0
    weather_degradation_db: float = 0.0


@dataclass
class TimeSlice:
    t_s: float
    routed_mbps: float
    dropped_mbps: float
    utilization: dict[tuple[str, str], float]
    latency_ms_p50: float
    latency_ms_p95: float
    congested_edges: list[tuple[str, str]]
    active_nodes: int
    active_links: int
    events: list[str]


@dataclass
class SimResult:
    time_series: list[TimeSlice]
    summary: dict


# --- failures -----------------------------------------------------------------

@dataclass
class FailureEffect:
    removed_nodes: set[str]
    removed_edges: set[tuple[str, str]]
    extra_degradation_db: float
    events: list[str]


def apply_failure(
    graph: nx.Graph,
    kind: str,
    seed: int = 0,
    params: dict | None = None,
) -> FailureEffect:
    """Model a failure scenario WITHOUT mutating the input graph.

    kinds:
      single_node    — node `node_id`
      multi_node     — nodes in `node_ids`
      random_nodes   — each node fails with probability `p` (seeded)
      gateway        — gateway `node_id` (defaults to first gateway attr)
      geo_correlated — nodes within `radius_m` of epicenter (lat/lon) —
                       models a neighborhood outage
      city_power     — all grid-powered, batteryless nodes fail
      weather        — no removals; `degradation_db` added to all link margins,
                       edges re-evaluated: removed when margin − degradation < 0
    """
    params = params or {}
    rng = random.Random(seed)
    removed_nodes: set[str] = set()
    removed_edges: set[tuple[str, str]] = set()
    degradation = float(params.get("degradation_db", 0.0))
    events: list[str] = []

    def node_distance_km(n, lat, lon):
        nd = graph.nodes[n]
        return math.hypot(
            (float(nd.get("lat", 0.0)) - lat) * 111.32,
            (float(nd.get("lon", 0.0)) - lon) * 111.32 * math.cos(math.radians(lat)))

    if kind == "single_node":
        nid = params.get("node_id")
        if nid in graph:
            removed_nodes.add(nid)
        events.append(f"single_node failure: {nid}")
    elif kind == "multi_node":
        removed_nodes |= {n for n in params.get("node_ids", []) if n in graph}
        events.append(f"multi_node failure: {sorted(removed_nodes)}")
    elif kind == "random_nodes":
        p = float(params.get("p", 0.1))
        removed_nodes |= {n for n in graph.nodes if rng.random() < p}
        events.append(f"random_nodes p={p}: {len(removed_nodes)} nodes failed")
    elif kind == "gateway":
        nid = params.get("node_id")
        if nid is None:
            nid = next((n for n, d in graph.nodes(data=True) if d.get("is_gateway")), None)
        if nid in graph:
            removed_nodes.add(nid)
        events.append(f"gateway failure: {nid}")
    elif kind == "geo_correlated":
        lat = float(params["epicenter_lat"])
        lon = float(params["epicenter_lon"])
        radius_m = float(params.get("radius_m", 500.0))
        for n in graph.nodes:
            d_m = node_distance_km(n, lat, lon) * 1000.0
            if d_m <= radius_m:
                removed_nodes.add(n)
        events.append(
            f"geo_correlated outage within {radius_m:.0f} m of "
            f"({lat:.5f},{lon:.5f}): {len(removed_nodes)} nodes down")
    elif kind == "city_power":
        for n, d in graph.nodes(data=True):
            battery = float(d.get("battery_wh", 0.0) or 0.0)
            if d.get("power", "grid") == "grid" and battery <= 0.0:
                removed_nodes.add(n)
        events.append(f"city power outage: {len(removed_nodes)} batteryless grid nodes down")
    elif kind == "weather":
        degradation = float(params.get("degradation_db", 0.0))
        for u, v, d in graph.edges(data=True):
            margin = float(d.get("margin_db", 0.0))
            if margin - degradation < 0.0:
                removed_edges.add((u, v) if u < v else (v, u))
        events.append(
            f"weather degradation {degradation:.1f} dB: {len(removed_edges)} links dropped")
    else:
        raise ValueError(f"unknown failure kind: {kind}")

    return FailureEffect(removed_nodes, removed_edges, degradation, events)


def _route_weight(d: dict, routing: str) -> float:
    if routing == "shortest_path_hops":
        return 1.0
    return float(d.get("latency_ms_est", 1.0))


def _damaged_graph(graph: nx.Graph, effect: FailureEffect,
                   weather_degradation_db: float) -> nx.Graph:
    h = graph.copy()
    h.remove_nodes_from([n for n in effect.removed_nodes if n in h])
    for u, v in effect.removed_edges:
        if h.has_edge(u, v):
            h.remove_edge(u, v)
    if weather_degradation_db or effect.extra_degradation_db:
        extra = weather_degradation_db + effect.extra_degradation_db
        for u, v, d in h.edges(data=True):
            if float(d.get("margin_db", 0.0)) - extra < 0.0 and h.has_edge(u, v):
                h.remove_edge(u, v)
    return h


def _route_demands(h: nx.Graph, demands: list[TrafficDemand],
                   gateways: list[str], routing: str, emergency: float) -> dict:
    """Route each demand source to the lowest-latency reachable gateway.
    Returns {node_id: (gateway, [path nodes], demand_mbps)}; unreachable
    sources map to (None, [], demand)."""
    routes = {}
    for dm in demands:
        if dm.node_id not in h:
            routes[dm.node_id] = (None, [], dm.demand_mbps)
            continue
        best = None
        for gw in gateways:
            if gw not in h:
                continue
            try:
                path = nx.shortest_path(
                    h, dm.node_id, gw,
                    weight=lambda u, v, d: _route_weight(d, routing))
            except nx.NetworkXNoPath:
                continue
            lat = sum(h[a][b].get("latency_ms_est", 1.0)
                      for a, b in zip(path, path[1:]))
            if best is None or lat < best[0]:
                best = (lat, path)
        if best:
            routes[dm.node_id] = (best[1][-1], best[1],
                                  dm.demand_mbps * emergency)
        else:
            routes[dm.node_id] = (None, [], dm.demand_mbps)
    return routes


def simulate_network(
    graph: nx.Graph,
    demands: list[TrafficDemand],
    params: SimParams,
    failure: FailureEffect | None = None,
) -> SimResult:
    """Run the time-stepped graph simulation.

    Capacity sharing on congested edges is documented proportional sharing:
    each demand crossing an edge gets min(its demand, capacity ×
    demand_i / Σ demand) — flows never overfill the edge, excess is dropped
    at the source. Rerouting happens whenever the prior routing becomes
    invalid (failure applied at t=0; re-evaluated each slice in case of
    dynamic graphs in future scenarios)."""
    h = _damaged_graph(graph, failure or FailureEffect(set(), set(), 0.0, []),
                       params.weather_degradation_db)
    gateways = [g for g in params.gateway_ids if g in h]
    routes = _route_demands(h, demands, gateways, params.routing,
                            params.emergency_multiplier)
    time_series: list[TimeSlice] = []
    events_seen: set[str] = set()
    n_steps = max(1, round(params.duration_s / params.time_step_s))

    for step in range(n_steps):
        t = step * params.time_step_s
        # edge load aggregation
        edge_load: dict[tuple[str, str], list[tuple[str, float]]] = {}
        dropped_partition = 0.0
        for node_id, (gw, path, demand) in routes.items():
            if gw is None:
                dropped_partition += demand
                continue
            for a, b in pairwise(path):
                key = (a, b) if a < b else (b, a)
                edge_load.setdefault(key, []).append((node_id, demand))

        utilization: dict[tuple[str, str], float] = {}
        congested: list[tuple[str, str]] = []
        allocations: dict[str, float] = {}
        for key, flows in edge_load.items():
            cap = float(h[key[0]][key[1]].get(params.link_capacity_from, 0.0))
            total = sum(f for _, f in flows)
            util = total / cap if cap > 0 else math.inf
            utilization[key] = util
            if total > cap:
                congested.append(key)
                for node_id, f in flows:
                    share = f / total
                    alloc = min(f, cap * share)  # documented proportional sharing
                    prev = allocations.get(node_id, f)
                    allocations[node_id] = min(prev, alloc)
            else:
                for node_id, f in flows:
                    allocations[node_id] = min(allocations.get(node_id, f), f)

        routed_total = 0.0
        for node_id, (gw, path, demand) in routes.items():
            if gw is None:
                continue
            routed_total += allocations.get(node_id, demand)
        total_demand = sum(d.demand_mbps for d in demands)
        dropped = total_demand - routed_total

        latencies = []
        for node_id, (gw, path, _) in routes.items():
            if gw is None or node_id not in h:
                continue
            lat = sum(h[a][b].get("latency_ms_est", 1.0)
                      for a, b in zip(path, path[1:]))
            latencies.append(lat)
        latencies.sort()
        if latencies:
            p50 = latencies[len(latencies) // 2]
            p95 = latencies[max(0, int(len(latencies) * 0.95) - 1)]
        else:
            p50 = p95 = 0.0

        events: list[str] = []
        for ev in (failure.events if failure else []):
            if ev not in events_seen:
                events.append(ev)
                events_seen.add(ev)
        if congested:
            events.append(f"congestion on {len(congested)} edge(s) at t={t:.0f}s")
        if dropped_partition > 0:
            events.append(
                f"{dropped_partition:.1f} Mbps partitioned from all gateways at t={t:.0f}s")

        time_series.append(TimeSlice(
            t_s=t, routed_mbps=routed_total, dropped_mbps=dropped,
            utilization=utilization, latency_ms_p50=p50, latency_ms_p95=p95,
            congested_edges=congested,
            active_nodes=h.number_of_nodes(), active_links=h.number_of_edges(),
            events=events,
        ))

    # partitions: connected components without any gateway
    partitions = []
    isolated: set[str] = set()
    for comp in nx.connected_components(h):
        if not (set(comp) & set(gateways)):
            partitions.append(sorted(comp))
            isolated |= set(comp)
    partitioned_demands = sorted({d.node_id for d in demands
                                  if routes.get(d.node_id, (None,))[0] is None})
    summary = {
        "total_demand_mbps": total_demand,
        "avg_routed_mbps": (sum(s.routed_mbps for s in time_series) / len(time_series)
                            if time_series else 0.0),
        "avg_dropped_mbps": (sum(s.dropped_mbps for s in time_series) / len(time_series)
                             if time_series else 0.0),
        "partitions": partitions,
        "partitioned_demand_sources": partitioned_demands,
        "isolated_nodes": sorted(isolated),
        "active_nodes": h.number_of_nodes(),
        "active_links": h.number_of_edges(),
    }
    return SimResult(time_series, summary)


# --- Monte Carlo resilience -----------------------------------------------------

def monte_carlo_resilience(
    graph: nx.Graph,
    params: SimParams,
    n_runs: int = 100,
    failure_kind: str = "random_nodes",
    p: float = 0.1,
    failure_params: dict | None = None,
) -> dict:
    """Seeded Monte Carlo over repeated failure scenarios. Deterministic for
    a fixed seed. Aggregates: availability distribution, partition
    probability, per-node isolation risk."""
    availabilities: list[float] = []
    partition_runs = 0
    isolation_counts: dict[str, int] = {n: 0 for n in graph.nodes}
    per_run: list[dict] = []
    # demands: uniform 1 Mbps per node unless caller supplied via failure_params
    demands = [TrafficDemand(n, 1.0) for n in graph.nodes]
    total_demand = sum(d.demand_mbps for d in demands)
    for run in range(n_runs):
        seed = params.seed + run
        fparams = dict(failure_params or {})
        if failure_kind == "random_nodes":
            fparams["p"] = p
        effect = apply_failure(graph, failure_kind, seed=seed, params=fparams)
        sim_params = SimParams(
            seed=seed, duration_s=1, gateway_ids=params.gateway_ids,
            routing=params.routing,
            link_capacity_from=params.link_capacity_from)
        result = simulate_network(graph, demands, sim_params, failure=effect)
        served = result.summary["avg_routed_mbps"]
        availability = served / total_demand if total_demand else 0.0
        availabilities.append(availability)
        had_partition = bool(result.summary["partitions"])
        partition_runs += had_partition
        for n in result.summary["isolated_nodes"]:
            isolation_counts[n] = isolation_counts.get(n, 0) + 1
        per_run.append({"run": run, "seed": seed, "availability": availability,
                        "partitioned": had_partition})
    availabilities.sort()
    return {
        "n_runs": n_runs,
        "failure_kind": failure_kind,
        "availability": {
            "mean": sum(availabilities) / n_runs,
            "p05": availabilities[max(0, int(n_runs * 0.05) - 1)],
            "p50": availabilities[n_runs // 2],
            "min": availabilities[0],
            "max": availabilities[-1],
        },
        "partition_probability": partition_runs / n_runs,
        "isolation_risk_per_node": {
            n: c / n_runs for n, c in isolation_counts.items() if c > 0},
        "per_run": per_run,
        "seed": params.seed,
        "note": "simulated availability, NOT measured uptime",
    }
