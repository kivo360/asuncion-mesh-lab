"""Bill-of-materials and cost estimation for mesh nodes and links.

All costs are ESTIMATES from approximate published street prices — never
official procurement quotes. PYG conversion uses a user-configurable rate
(default 7300 PYG/USD, an indicative market rate the operator may override);
no official exchange rate is fabricated here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# Documented approximations (USD street, configurable per call):
SOLAR_USD_PER_WATT = 1.00        # typical mono panel street price
BATTERY_USD_PER_WH = 0.35        # LiFePO4 pack street price
CABLE_USD_PER_100M = 45.00       # outdoor Cat5e/6 price per 100 m roll share
GROUNDING_KIT_USD = 18.00
SURGE_PROTECTOR_USD = 22.00
ENCLOSURE_USD = 35.00
MOUNT_USD = 25.00

DEFAULT_PYG_RATE = 7300.0


@dataclass
class BomLine:
    item: str
    category: str          # equipment | install | opex
    qty: float
    unit_cost_usd: float
    subtotal_usd: float
    note: str = ""


@dataclass
class BomSummary:
    lines: list[BomLine] = field(default_factory=list)
    equipment_usd: float = 0.0
    install_usd: float = 0.0
    annual_opex_usd: float = 0.0
    total_first_year_usd: float = 0.0


def _hardware_cost_usd(hardware_profile) -> float:
    """HardwareProfile (pydantic) or dict-like: take cost_usd."""
    if hardware_profile is None:
        return 0.0
    if isinstance(hardware_profile, dict):
        return float(hardware_profile.get("cost_usd", 0.0))
    return float(getattr(hardware_profile, "cost_usd", 0.0))


def _hardware_name(hardware_profile) -> str:
    if hardware_profile is None:
        return "unspecified radio"
    if isinstance(hardware_profile, dict):
        return str(hardware_profile.get("name", "radio"))
    return str(getattr(hardware_profile, "name", "radio"))


def estimate_node_bom(
    node_params: dict,
    hardware_profile,
    labor_rate_usd_per_hr: float = 25.0,
    install_hours: float = 3.0,
    maintenance_annual_pct: float = 0.08,
) -> BomSummary:
    """First-year BOM for one node. Grounding, surge protection and enclosure
    are always included per SPECIFICATION §11. ``node_params`` keys (all
    optional): radio_count, solar_watts, battery_wh, cable_m, tower_m,
    install_hours override.
    """
    lines: list[BomLine] = []

    def add(item, category, qty, unit, note=""):
        lines.append(BomLine(item, category, qty, unit, qty * unit, note))

    radio_count = float(node_params.get("radio_count", 1))
    radio_cost = _hardware_cost_usd(hardware_profile)
    add(_hardware_name(hardware_profile), "equipment", radio_count, radio_cost,
        "approximate published street price, verify before procurement")
    add("antenna mount + hardware", "equipment", 1, MOUNT_USD)
    cable_m = float(node_params.get("cable_m", 20.0))
    if cable_m > 0:
        add("outdoor cable", "equipment", cable_m, CABLE_USD_PER_100M / 100.0,
            f"{CABLE_USD_PER_100M:.0f} USD per 100 m")
    add("weatherproof enclosure", "equipment", 1, ENCLOSURE_USD)
    add("grounding kit + rod", "equipment", 1, GROUNDING_KIT_USD)
    add("surge protector (PoE)", "equipment", 1, SURGE_PROTECTOR_USD)
    solar_w = float(node_params.get("solar_watts", 0.0))
    if solar_w > 0:
        add("solar panel", "equipment", solar_w, SOLAR_USD_PER_WATT,
            "approx USD/watt street price")
    battery_wh = float(node_params.get("battery_wh", 0.0))
    if battery_wh > 0:
        add("battery", "equipment", battery_wh, BATTERY_USD_PER_WH)
    tower_m = float(node_params.get("tower_m", 0.0))
    if tower_m > 0:
        add("freestanding mast", "equipment", tower_m, 12.0,
            "approx 12 USD per metre, ground-mounted mast")

    equipment_usd = sum(ln.subtotal_usd for ln in lines)
    hours = float(node_params.get("install_hours", install_hours))
    add("install labor", "install", hours, labor_rate_usd_per_hr)
    install_usd = labor_rate_usd_per_hr * hours
    annual_opex_usd = maintenance_annual_pct * equipment_usd
    total = equipment_usd + install_usd + annual_opex_usd
    return BomSummary(lines, equipment_usd, install_usd, annual_opex_usd, total)


def estimate_edge_cost(
    edge_distance_m: float,
    profile: dict | None = None,
    hardware: dict | None = None,
) -> float:
    """Install cost for one link (both ends): mounting + cable + labor share.

    ``profile`` (optional): {"difficulty": 0..1} e.g. long rooftop runs.
    ``hardware`` (optional): {"cable_m_extra": float}. ESTIMATE only.
    """
    profile = profile or {}
    hardware = hardware or {}
    difficulty = float(profile.get("difficulty", 0.5))
    extra_cable = float(hardware.get("cable_m_extra", 0.0))
    # cable scales with distance: 10 m per end + 10 m per 100 m of span
    cable_m = 2 * (10.0 + edge_distance_m / 100.0) * (0.5 + 0.5 * difficulty) + extra_cable
    cable_usd = cable_m * CABLE_USD_PER_100M / 100.0
    mounting_usd = 2 * MOUNT_USD
    labor_usd = 2 * 1.5 * 25.0 * (0.75 + 0.5 * difficulty)  # 1.5h per end
    return round(cable_usd + mounting_usd + labor_usd, 2)


def to_pyg(usd: float, rate: float = DEFAULT_PYG_RATE) -> float:
    """Convert USD to PYG at a user-configurable rate (default 7300, NOT an
    official quoted rate)."""
    return usd * rate


def format_pyg(amount_pyg: float) -> str:
    """Format Guaraníes with thousands separators (PYG has no decimals)."""
    return f"₲{round(amount_pyg):,}"


def format_usd(amount_usd: float) -> str:
    return f"${amount_usd:,.2f}"


def summarize_budget(cost_usd: float, budget_usd: float) -> dict:
    """Small budget helper for the optimizer: over/under with headroom."""
    return {
        "cost_usd": cost_usd,
        "budget_usd": budget_usd,
        "within_budget": cost_usd <= budget_usd + 1e-9,
        "headroom_usd": budget_usd - cost_usd,
        "utilization_pct": (cost_usd / budget_usd * 100.0) if budget_usd > 0 else math.inf,
    }
