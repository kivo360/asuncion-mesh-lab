"""Economics tests: BOM math, PYG conversion, edge-cost monotonicity."""

from __future__ import annotations

import itertools

import pytest

from asuncion_mesh.economics import (
    estimate_edge_cost,
    estimate_node_bom,
    format_pyg,
    format_usd,
    summarize_budget,
    to_pyg,
)


class FakeProfile(dict):
    pass


def test_bom_math_sums_exactly():
    profile = {"name": "LiteBeam 5AC", "cost_usd": 99.0}
    node = {"radio_count": 1, "solar_watts": 50.0, "battery_wh": 200.0,
            "cable_m": 30.0}
    bom = estimate_node_bom(node, profile, labor_rate_usd_per_hr=25,
                            install_hours=3, maintenance_annual_pct=0.08)
    equipment = sum(ln.subtotal_usd for ln in bom.lines if ln.category == "equipment")
    assert bom.equipment_usd == pytest.approx(equipment)
    assert bom.install_usd == pytest.approx(75.0)
    assert bom.annual_opex_usd == pytest.approx(0.08 * equipment)
    assert bom.total_first_year_usd == pytest.approx(
        bom.equipment_usd + bom.install_usd + bom.annual_opex_usd)
    # radio line subtotal exact
    radio = next(ln for ln in bom.lines if "LiteBeam" in ln.item)
    assert radio.subtotal_usd == pytest.approx(99.0)
    # grounding + surge + enclosure lines present per spec
    items = {ln.item for ln in bom.lines}
    assert any("grounding" in i for i in items)
    assert any("surge" in i for i in items)
    assert any("enclosure" in i for i in items)


def test_pyg_conversion_configurable_rate():
    assert to_pyg(100.0) == pytest.approx(730_000.0)  # default 7300
    assert to_pyg(100.0, rate=7500.0) == pytest.approx(750_000.0)
    assert format_pyg(1234567.8) == "₲1,234,568"
    assert format_usd(1234.5) == "$1,234.50"


def test_edge_cost_monotone_in_distance():
    costs = [estimate_edge_cost(d) for d in (100.0, 500.0, 1000.0, 2000.0)]
    assert all(b > a for a, b in itertools.pairwise(costs))


def test_edge_cost_difficulty_raises_cost():
    easy = estimate_edge_cost(500.0, profile={"difficulty": 0.1})
    hard = estimate_edge_cost(500.0, profile={"difficulty": 1.0})
    assert hard > easy


def test_budget_utility():
    s = summarize_budget(80.0, 100.0)
    assert s["within_budget"] and s["headroom_usd"] == pytest.approx(20.0)
    s2 = summarize_budget(120.0, 100.0)
    assert not s2["within_budget"]
