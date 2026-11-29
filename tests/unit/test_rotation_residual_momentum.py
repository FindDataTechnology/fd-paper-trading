"""Residual momentum must be non-degenerate on real-shaped data.

2026-10 definition regressed and summed over the SAME window. With an
intercept, OLS residuals sum to exactly zero on that window
(alpha = mean(y) - beta*mean(x)), so the metric was identically 0 — measured
2026-11-29 on production DAAS series at the 1e-17 level. This test pins the
out-of-sample definition and keeps the same-window trap visible.
"""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location(
    "rotation_fixes_astock", SCRIPTS / "rotation_fixes_astock.py"
)
rf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rf)


def _series(n=400, beta=1.2, alpha=0.0005, seed=7):
    rng = random.Random(seed)
    market = [rng.gauss(0, 0.018) for _ in range(n)]
    stock = [alpha + beta * m + rng.gauss(0, 0.012) for m in market]
    return stock, market


def _same_window_rm(stock_returns, market_returns, window=60):
    """The 2026-10 definition, kept here as the negative example."""
    xs = market_returns[-window:]
    ys = stock_returns[-window:]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    alpha = my - beta * mx
    return sum(y - (alpha + beta * x) for x, y in zip(xs, ys))


def test_out_of_sample_rm_is_not_machine_zero():
    stock, market = _series()
    rm = rf.residual_momentum(stock, market)
    assert rm is not None
    assert abs(rm) > 1e-6


def test_same_window_definition_is_degenerate():
    stock, market = _series()
    assert abs(_same_window_rm(stock, market)) < 1e-12


def test_rm_disperses_across_names():
    stock_a, market = _series(beta=1.2, seed=11)
    stock_b, market_b = _series(beta=0.8, alpha=-0.0004, seed=12)
    a = rf.residual_momentum(stock_a, market)
    b = rf.residual_momentum(stock_b, market_b)
    assert a is not None and b is not None
    assert abs(a - b) > 1e-6


def test_rm_matches_independent_ols_on_estimation_window():
    stock, market = _series(seed=21)
    w, est = rf.RESIDUAL_WINDOW, rf.ESTIMATE_WINDOW
    n = len(stock)
    xs = market[n - w - est:n - w]
    ys = stock[n - w - est:n - w]
    mx, my = sum(xs) / est, sum(ys) / est
    beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum(
        (x - mx) ** 2 for x in xs
    )
    alpha = my - beta * mx
    expected = sum(
        y - (alpha + beta * x)
        for x, y in zip(market[n - w:], stock[n - w:])
    )
    assert rf.residual_momentum(stock, market) == pytest.approx(expected)


def test_not_enough_history_returns_none():
    stock, market = _series(n=100)
    assert rf.residual_momentum(stock, market) is None
