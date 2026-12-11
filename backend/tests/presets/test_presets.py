"""Preset profile tests: 8 presets, distinct weights, constraint overrides."""

from __future__ import annotations

import pytest

from asuncion_mesh.presets import BASE_PARAMS, PRESETS, apply_preset

EXPECTED_IDS = {
    "corporate_connectivity", "remote_worker_connectivity",
    "tech_ecosystem_connectivity", "residential_coverage",
    "community_disaster_resilience", "metropolitan_backbone",
    "regional_long_distance", "balanced_universal",
}


def test_eight_presets_exist():
    assert set(PRESETS) == EXPECTED_IDS
    assert len(PRESETS) == 8


def test_weights_distinct_across_presets():
    weight_sets = [tuple(sorted(p.objective_weights.items())) for p in PRESETS.values()]
    assert len(set(weight_sets)) == 8


def test_resilience_preset_requires_redundancy_2_and_extra_gateway():
    resolved = apply_preset({"gateway_count": 2},
                            "community_disaster_resilience")
    assert resolved["required_redundancy"] == 2
    assert resolved["gateway_count"] == 3
    assert resolved["_applied"]["required_redundancy"]["preset"] == 2


def test_corporate_preset_raises_margin():
    resolved = apply_preset({}, "corporate_connectivity")
    assert resolved["min_link_margin_db"] == 12.0
    assert BASE_PARAMS["min_link_margin_db"] == 10.0  # base untouched


def test_regional_preset_raises_link_distance():
    resolved = apply_preset({}, "regional_long_distance")
    assert resolved["max_link_distance_m"] == 8000.0
    assert resolved["min_link_margin_db"] < BASE_PARAMS["min_link_margin_db"]
    assert any("dish" in n.lower() for n in PRESETS[
        "regional_long_distance"].notes)


def test_backbone_preset_has_budget_floor():
    resolved = apply_preset({}, "metropolitan_backbone")
    assert resolved["budget_floor_usd"] > 0


def test_apply_preset_does_not_mutate_base():
    base = {"min_link_margin_db": 10.0, "gateway_count": 4}
    snapshot = dict(base)
    apply_preset(base, "community_disaster_resilience")
    assert base == snapshot


def test_apply_preset_rejects_unknowns():
    with pytest.raises(ValueError):
        apply_preset({}, "no_such_preset")
    with pytest.raises(ValueError):
        apply_preset({"evil_param": 1}, "balanced_universal")


def test_balanced_preset_matches_base_constraints():
    resolved = apply_preset({}, "balanced_universal")
    for key, value in BASE_PARAMS.items():
        assert resolved[key] == value
