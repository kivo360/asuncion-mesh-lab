"""Fairness (Gini) tests with hand-checkable values."""

from __future__ import annotations

import pytest

from asuncion_mesh.fairness import gini_coefficient


def test_perfect_equality_is_zero():
    assert gini_coefficient([0.5, 0.5, 0.5, 0.5]) == 0.0


def test_two_neighborhood_hand_check():
    # one neighborhood fully covered, one with nothing: G = 0.5
    assert gini_coefficient([1.0, 0.0]) == 0.5
    # coverage [0.25, 0.75]: mean 0.5, sum|xi-xj| = 1.0,
    # G = 1.0 / (2 * 4 * 0.5) = 0.25
    assert gini_coefficient([0.25, 0.75]) == pytest.approx(0.25)


def test_degenerate_inputs():
    assert gini_coefficient([]) == 0.0
    assert gini_coefficient([0.7]) == 0.0
    assert gini_coefficient([0.0, 0.0]) == 0.0


def test_bounds_and_ordering():
    assert 0.0 <= gini_coefficient([0.1, 0.9, 0.3]) <= 1.0
    concentrated = gini_coefficient([1.0, 0.0, 0.0])
    spread = gini_coefficient([0.33, 0.34, 0.33])
    assert concentrated > spread
