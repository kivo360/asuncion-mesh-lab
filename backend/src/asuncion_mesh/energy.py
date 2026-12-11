"""Per-node power model + hourly time-stepped blackout simulation
(SPECIFICATION §10). Solar production uses a simple astronomical daylight
model + clearness-index curve — a documented APPROXIMATION, not PVWatts.

Battery model (documented): usable energy = battery_wh × dod_usable; hourly
battery draw to serve an AC load = load_wh / inverter_efficiency; charging
stores grid/solar energy at charge_efficiency. For a 200 Wh battery at DoD
0.9 with a 10 W load, shutdown therefore lands at ≈17–18 h.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass
class EnergyNode:
    node_id: str
    power_watts: float                  # constant load draw (W)
    battery_wh: float
    dod_usable: float = 0.9
    charge_efficiency: float = 0.92
    inverter_efficiency: float = 0.95
    solar_watts: float = 0.0
    panel_degradation_per_year: float = 0.005
    grid_available: bool = True         # grid-powered node?


@dataclass
class SolarProfile:
    clearness_index: np.ndarray = field(default_factory=lambda: np.full(24, 0.7))
    latitude: float = -25.2637          # Asunción
    cloud_override: str | None = None   # 'clear' | 'overcast' | 'storm' | None

    CLOUD_FACTORS: dict[str, float] = field(default_factory=lambda: {
        "clear": 1.0, "overcast": 0.35, "storm": 0.05})

    def daylight_hours(self, day_of_year: int = 355) -> list[int]:
        """Hours with sun (documented approximation): declination
        δ = 23.44° × sin(2π(day−81)/365); sunrise/sunset from
        cos(H) = −tan(lat)·tan(δ). Simple astronomy, ignores refraction."""
        decl = math.radians(23.44) * math.sin(2 * math.pi * (day_of_year - 81) / 365.0)
        lat = math.radians(self.latitude)
        x = -math.tan(lat) * math.tan(decl)
        x = max(-1.0, min(1.0, x))
        h0 = math.degrees(math.acos(x))
        sunrise, sunset = 12 - h0 / 15.0, 12 + h0 / 15.0
        return [h for h in range(24) if sunrise <= h < sunset]

    def generation_wh(self, solar_watts: float, hour: int,
                      day_of_year: int = 355, hours_elapsed: int = 0) -> float:
        """Wh generated in one hour. Bell curve over daylight peaking at
        solar noon × clearness index × cloud factor × degradation."""
        daylight = self.daylight_hours(day_of_year)
        if not daylight or hour not in daylight:
            return 0.0
        first, last = daylight[0], daylight[-1] + 1
        shape = math.sin(math.pi * (hour + 0.5 - first) / max(1.0, last - first))
        clearness = float(self.clearness_index[hour % 24])
        cloud = self.CLOUD_FACTORS.get(self.cloud_override, 1.0)
        return solar_watts * shape * clearness * cloud


def simulate_blackout(
    nodes: list[EnergyNode],
    hours: int = 72,
    grid_available_from_hour: int = 24,
    cloud: str | None = "overcast",
    seed: int = 0,
    demand_weights: dict[str, float] | None = None,
) -> BlackoutResult:
    """Hourly blackout simulation with progressive depletion, solar recovery
    and grid restore. ``seed`` is accepted for reproducibility contract; the
    deterministic model uses no randomness. Simulated ≠ measured."""
    del seed  # documented: fully deterministic; kept for API symmetry
    profile = SolarProfile(cloud_override=cloud)
    demand_weights = demand_weights or {n.node_id: 1.0 for n in nodes}

    node_timelines: dict[str, list[HourState]] = {}
    availability: list[float] = []
    coverage_lost: list[float] = []
    total_weight = sum(demand_weights.get(n.node_id, 1.0) for n in nodes) or 1.0

    for node in nodes:
        usable = node.battery_wh * node.dod_usable
        soc = usable  # start fully charged (within usable window)
        timeline: list[HourState] = []
        shutdown_at = None
        recovered_at = None
        for hr in range(hours):
            grid_on = node.grid_available and hr >= grid_available_from_hour
            load_wh = node.power_watts * 1.0  # 1h step
            solar_wh = profile.generation_wh(
                node.solar_watts * max(0.0, 1.0 - hr / 8760.0 * node.panel_degradation_per_year),
                hr % 24)
            soc_before = soc
            if grid_on:
                # grid serves the load and recharges the battery to full
                # (charge_efficiency scales the grid-side draw, not stored SoC)
                soc = min(node.battery_wh, soc + (node.battery_wh - soc))
            else:
                draw = load_wh / node.inverter_efficiency
                served = min(draw, max(0.0, soc))
                soc -= served
                # solar produced this hour recharges whatever is left
                soc = min(node.battery_wh, soc + solar_wh * node.charge_efficiency)
                # BUGFIX honesty: a node with NO battery is simply
                # unpowered during the outage — it has nothing to deplete,
                # so recording a "shutdown hour" (hour 0) is misleading.
                # Its downtime shows in availability instead.
                if (node.battery_wh > 0 and soc <= 1e-9 and served < draw
                        and shutdown_at is None):
                    shutdown_at = hr
                elif shutdown_at is not None and soc_before <= 1e-9 and soc > 0.01 * node.battery_wh:
                    recovered_at = hr
            remaining_wh = node.battery_wh * (soc / node.battery_wh) if node.battery_wh else 0.0
            timeline.append(HourState(
                hour=hr,
                soc_fraction=(soc / node.battery_wh) if node.battery_wh else 0.0,
                grid_powered=grid_on,
                solar_wh_generated=solar_wh,
                load_wh=load_wh,
                battery_wh_remaining=remaining_wh,
                shutdown_at_hour=shutdown_at,
                recovered_at_hour=recovered_at,
            ))
        node_timelines[node.node_id] = timeline

    # network availability per hour: a node is up if grid-on, or battery SOC
    # was still positive at that hour's start-of-service
    for hr in range(hours):
        up_weight = 0.0
        for node in nodes:
            tl = node_timelines[node.node_id]
            st = tl[hr]
            # up when not shut down before/at this hour and (grid or soc>0)
            was_up = st.grid_powered or (
                node.battery_wh > 0 and st.soc_fraction > 0.0)
            if st.shutdown_at_hour is not None and hr >= st.shutdown_at_hour \
                    and not st.grid_powered and st.soc_fraction <= 1e-9:
                was_up = False
            if was_up:
                up_weight += demand_weights.get(node.node_id, 1.0)
        availability.append(up_weight / total_weight)
        coverage_lost.append(1.0 - up_weight / total_weight)

    recommendations = _recommendations(nodes, node_timelines, grid_available_from_hour)
    return BlackoutResult(
        node_timelines=node_timelines,
        network_availability_by_hour=availability,
        coverage_lost_pct_by_hour=coverage_lost,
        recommendations=recommendations,
    )


@dataclass
class HourState:
    hour: int
    soc_fraction: float
    grid_powered: bool
    solar_wh_generated: float
    load_wh: float
    battery_wh_remaining: float
    shutdown_at_hour: int | None = None
    recovered_at_hour: int | None = None


@dataclass
class BlackoutResult:
    node_timelines: dict[str, list[HourState]]
    network_availability_by_hour: list[float]
    coverage_lost_pct_by_hour: list[float]
    recommendations: list[str]


def _recommendations(
    nodes: list[EnergyNode],
    timelines: dict[str, list[HourState]],
    grid_from_hour: int,
) -> list[str]:
    """Recommendations computed from ACTUAL simulated shortfalls (battery Wh
    needed to cover the gap between shutdown and grid restore), never generic
    advice."""
    recs: list[str] = []
    for node in nodes:
        tl = timelines[node.node_id]
        shutdown = next((s.shutdown_at_hour for s in tl
                         if s.shutdown_at_hour is not None), None)
        if shutdown is None:
            continue
        restore = grid_from_hour if node.grid_available else len(tl)
        gap_h = max(0, restore - shutdown)
        load = node.power_watts  # W ≈ Wh per hour
        solar_hourly = max((s.solar_wh_generated for s in tl), default=0.0)
        solar_offset = 0.0
        for s in tl[shutdown:restore]:
            solar_offset += s.solar_wh_generated
        deficit_wh = max(0.0, gap_h * load - solar_offset)
        options: list[str] = []
        if node.battery_wh > 0 and node.dod_usable > 0:
            # usable-battery accounting: extra usable Wh needed, scaled by DoD
            extra_battery = deficit_wh / (node.dod_usable * node.inverter_efficiency)
            options.append(
                f"add {extra_battery:.0f} Wh usable battery "
                f"(≈{extra_battery / node.dod_usable:.0f} Wh nominal at DoD "
                f"{node.dod_usable})")
        elif node.battery_wh == 0:
            options.append(
                f"add {deficit_wh:.0f} Wh usable battery (node currently has "
                f"no battery)")
        if solar_hourly > 0 and deficit_wh > 0:
            options.append(
                f"add {deficit_wh / solar_hourly:.1f} h more solar capacity "
                f"({solar_hourly:.0f} Wh/h peak)")
        elif solar_hourly <= 0:
            options.append("no solar production modeled — battery is the only "
                           "autonomy option")
        recs.append(
            f"node {node.node_id}: shut down at hour {shutdown} during a "
            f"{gap_h}h gap (deficit ≈{deficit_wh:.0f} Wh): " + "; ".join(options))
    return recs
    return recs
