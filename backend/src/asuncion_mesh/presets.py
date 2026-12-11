"""Optimization presets: documented weight/constraint profiles (not magic).

Each preset is a transparent, reviewable profile of optimizer objective
weights and constraint overrides. Nothing here is a hidden heuristic: the
full weight/constraint table is exposed via GET /api/presets and applied
mechanically by :func:`apply_preset`. Presets change WHICH trade-offs the
same honest optimizer emphasizes; they never change the RF physics, the
cost model, or the honesty labels.

Demand focus: ``demand_class_weights`` reweights POI classes when computing
demand-weighted coverage (see demand.py documented assumptions); empty dict
means uniform class weighting for that preset.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Preset:
    id: str
    label: str
    description: str
    objective_weights: dict[str, float]
    constraint_overrides: dict[str, float] = field(default_factory=dict)
    demand_focus: list[str] = field(default_factory=list)
    demand_class_weights: dict[str, float] = field(default_factory=dict)
    # multiplier on population-cell demand sites (kind == "population_cell");
    # 1.0 for most presets, >1 when population cells ARE the coverage target
    pop_cell_weight: float = 1.0
    notes: list[str] = field(default_factory=list)


# Objective-weight keys are optimizer.Objectives values; constraint override
# keys are the documented base param names in BASE_PARAMS below.
PRESETS: dict[str, Preset] = {
    "corporate_connectivity": Preset(
        id="corporate_connectivity",
        label="Corporate / office connectivity",
        description=(
            "Prioritizes coverage of commercial-class and corporate/office POI "
            "demand. Tighter link margin for reliable business-grade links."),
        objective_weights={
            "min_cost": 0.6, "max_population_coverage": 0.6,
            "max_building_coverage": 1.6, "max_capacity": 1.0,
            "min_spof": 0.5, "max_resilience": 0.4, "min_energy": 0.2,
        },
        constraint_overrides={"min_link_margin_db": 12.0},
        demand_focus=["commercial", "office", "corporate"],
        demand_class_weights={"commercial": 2.0, "office": 2.5, "public": 1.2},
        notes=["12 dB min link margin: business-grade reliability headroom"],
    ),
    "remote_worker_connectivity": Preset(
        id="remote_worker_connectivity",
        label="Remote-worker connectivity",
        description=(
            "Coworking + residential mix with evening demand weighting: "
            "home connections dominate after business hours."),
        objective_weights={
            "min_cost": 0.8, "max_population_coverage": 1.4,
            "max_building_coverage": 1.0, "max_capacity": 0.7,
            "min_spof": 0.5, "max_resilience": 0.4, "min_energy": 0.2,
        },
        constraint_overrides={},
        demand_focus=["coworking", "residential"],
        demand_class_weights={"residential": 1.5, "coworking": 2.0},
        notes=["pairs with the 'evening' time profile for demand weighting"],
    ),
    "tech_ecosystem_connectivity": Preset(
        id="tech_ecosystem_connectivity",
        label="Tech-ecosystem connectivity",
        description=(
            "Tech-class POIs weighted 3x and cluster coverage emphasized: "
            "serve the startup / dev-community nodes first."),
        objective_weights={
            "min_cost": 0.6, "max_population_coverage": 0.8,
            "max_building_coverage": 1.2, "max_capacity": 1.2,
            "min_spof": 0.6, "max_resilience": 0.6, "min_energy": 0.2,
        },
        constraint_overrides={"min_link_margin_db": 11.0},
        demand_focus=["tech"],
        demand_class_weights={
            "tech": 3.0, "software_company": 3.0, "research": 2.5,
            "coworking": 2.5, "university": 2.0,
        },
        notes=["tech_class POIs weighted 3x in demand-weighted coverage"],
    ),
    "residential_coverage": Preset(
        id="residential_coverage",
        label="Residential coverage",
        description=(
            "Population-cell weights dominate the objective: maximize people "
            "reachable per dollar, minimal capacity emphasis."),
        objective_weights={
            "min_cost": 1.0, "max_population_coverage": 2.0,
            "max_building_coverage": 0.2, "max_capacity": 0.2,
            "min_spof": 0.4, "max_resilience": 0.3, "min_energy": 0.2,
        },
        constraint_overrides={},
        demand_focus=["population_cells", "residential"],
        demand_class_weights={
            "residential": 1.8, "commercial": 0.3, "office": 0.3,
        },
        pop_cell_weight=2.0,
        notes=["population.tif cell weights are the dominant demand basis",
               "work-destination POIs (commercial/office) DOWN-weighted 0.3x: "
               "homes, not workplaces, are the coverage target"],
    ),
    "community_disaster_resilience": Preset(
        id="community_disaster_resilience",
        label="Community disaster resilience",
        description=(
            "Required link redundancy 2 (survive any single failure), "
            "battery/solar readiness weighted, one extra gateway."),
        objective_weights={
            "min_cost": 0.4, "max_population_coverage": 1.0,
            "max_building_coverage": 0.4, "max_capacity": 0.4,
            "min_spof": 1.5, "max_resilience": 2.0, "min_energy": 0.6,
        },
        constraint_overrides={
            "required_redundancy": 2, "gateway_count_bonus": 1,
        },
        demand_focus=["public", "health", "shelter", "population_cells"],
        demand_class_weights={"public": 1.8, "health": 2.0},
        notes=[
            "required_redundancy=2: MST topology adds a second disjoint path",
            "gateway_count +1: extra gateway for failure tolerance",
        ],
    ),
    "metropolitan_backbone": Preset(
        id="metropolitan_backbone",
        label="Metropolitan backbone",
        description=(
            "Inter-cluster long-haul links prioritized: at least 1 link per "
            "cluster pair within range; higher budget floor for trunk gear."),
        objective_weights={
            "min_cost": 0.3, "max_population_coverage": 0.4,
            "max_building_coverage": 0.2, "max_capacity": 1.8,
            "min_spof": 1.2, "max_resilience": 1.2, "min_energy": 0.1,
        },
        constraint_overrides={
            "min_link_margin_db": 14.0, "budget_floor_usd": 5000.0,
            "min_cluster_pair_links": 1,
        },
        demand_focus=["clusters", "backbone"],
        notes=[
            "min_cluster_pair_links=1: advisory floor — the topology step "
            "checks inter-cluster connectivity of the selected subgraph",
            "budget floor 5000 USD: trunk radios and masts cost more than "
            "access nodes (documented planning assumption)",
        ],
    ),
    "regional_long_distance": Preset(
        id="regional_long_distance",
        label="Regional long distance (Tier 3)",
        description=(
            "Tier-3 region profile: max link distance raised to 8000 m; a "
            "lower minimum margin is tolerated BECAUSE the plan assumes "
            "larger dishes / higher-gain radios at both ends."),
        objective_weights={
            "min_cost": 0.7, "max_population_coverage": 0.9,
            "max_building_coverage": 0.2, "max_capacity": 0.8,
            "min_spof": 0.8, "max_resilience": 0.6, "min_energy": 0.3,
        },
        constraint_overrides={
            "max_link_distance_m": 8000.0, "min_link_margin_db": 6.0,
        },
        demand_focus=["population_cells", "towns"],
        notes=[
            "6 dB margin + 8000 m span REQUIRES higher-gain dishes than the "
            "default radio profile; links must be re-verified with the "
            "actual regional radio hardware before deployment",
        ],
    ),
    "balanced_universal": Preset(
        id="balanced_universal",
        label="Balanced universal",
        description=(
            "Uniform weights, standard constraints — the documented neutral "
            "default equal to the un-prefixed optimizer configuration."),
        objective_weights={
            "min_cost": 1.0, "max_population_coverage": 1.0,
            "max_building_coverage": 1.0, "max_capacity": 1.0,
            "min_spof": 1.0, "max_resilience": 1.0, "min_energy": 1.0,
        },
        constraint_overrides={},
        demand_focus=[],
        notes=["neutral baseline; identical constraint set to defaults"],
    ),
}


BASE_PARAMS: dict[str, float] = {
    "min_link_margin_db": 10.0,
    "max_link_distance_m": 2500.0,
    "required_redundancy": 1,
    "gateway_count": 2,
    "budget_floor_usd": 0.0,
    "gateway_count_bonus": 0,
    "min_cluster_pair_links": 0,
    "serve_radius_m": 600.0,
}

_OVERRIDABLE = set(BASE_PARAMS)


def apply_preset(base: dict, preset_id: str) -> dict:
    """Resolve a base parameter dict under a preset's constraint overrides.

    ``base`` may contain any subset of the documented keys in ``BASE_PARAMS``
    (unknown keys raise ValueError — no silent parameter invention). Returns
    a NEW resolved dict (inputs never mutated); preset-applied keys are also
    reported in ``_applied`` for response transparency.
    """
    unknown = set(base) - _OVERRIDABLE
    if unknown:
        raise ValueError(f"unknown base params: {sorted(unknown)}")
    preset = PRESETS.get(preset_id)
    if preset is None:
        raise ValueError(f"unknown preset: {preset_id}")
    resolved = {**BASE_PARAMS, **base}
    applied = {}
    for key, value in preset.constraint_overrides.items():
        applied[key] = {"base": resolved.get(key), "preset": value}
        resolved[key] = value
    if resolved.get("gateway_count_bonus"):
        applied["gateway_count"] = {
            "base": resolved["gateway_count"],
            "preset": resolved["gateway_count"] + int(resolved["gateway_count_bonus"]),
        }
        resolved["gateway_count"] = resolved["gateway_count"] + int(
            resolved["gateway_count_bonus"])
    if resolved.get("budget_floor_usd") and (base.get("budget_usd") is None
                                             if isinstance(base, dict) else True):
        pass  # budget floor enforced by caller (router) against its budget
    resolved["_applied"] = applied
    resolved["_preset"] = preset
    return resolved


def presets_listing() -> list[dict]:
    """JSON-safe listing of all presets (the GET /api/presets payload)."""
    return [
        {
            "id": p.id, "label": p.label, "description": p.description,
            "objective_weights": p.objective_weights,
            "constraint_overrides": p.constraint_overrides,
            "demand_focus": p.demand_focus,
            "demand_class_weights": p.demand_class_weights,
            "notes": p.notes,
            "base_constraints": dict(BASE_PARAMS),
        }
        for p in PRESETS.values()
    ]
