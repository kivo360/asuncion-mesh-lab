"""Fairness metric: Gini coefficient over per-neighborhood coverage.

Documented formula (standard Gini over n values x_i):

    G = ( Σ_i Σ_j |x_i − x_j| ) / (2 · n² · μ)

where μ is the mean. G = 0 when every neighborhood has identical coverage
(perfectly fair), G → 1 when coverage concentrates in one neighborhood.
Values are coverage FRACTIONS per neighborhood (each in [0, 1]), so G is a
pure distributional measure independent of absolute coverage level.
"""

from __future__ import annotations


def gini_coefficient(values: list[float]) -> float:
    """Gini coefficient of a list of non-negative values. Empty/single-value
    lists → 0.0 (no dispersion to measure — honest degenerate case)."""
    n = len(values)
    if n < 2:
        return 0.0
    total = sum(values)
    if total <= 0:
        return 0.0
    mu = total / n
    denom = 2.0 * n * n * mu
    num = sum(abs(v_i - v_j) for v_i in values for v_j in values)
    return round(num / denom, 6)
