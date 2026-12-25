"""Batch parameter-scan kernel for single-symbol template strategies.

Change: backtest-tearsheet-and-scan (scan half).

## Why a second engine at all

The event-driven ``replay()`` is the reference semantics, but it builds a fresh
``StrategyContext`` (with an O(i) copy of the bar history) on *every bar of every
parameter combination* — for a 5×5×3 grid over 500 bars that is thousands of
context constructions per scan. This module computes the only thing the
combination grid actually varies — the indicator series — **once per unique
period across the whole grid**, then runs an O(n) state machine per combination
over those precomputed signal arrays. No new dependency, no new storage, same
numbers.

## Scope (deliberately narrow, enforced by ``supports``)

Only what can be reproduced *exactly* without the event engine is admitted:

- templates ``sma_cross`` and ``dca``;
- zero-cost (``CostModel(enabled=False)``), no risk overlay, no A-share rules.

Anything else falls back to the event-driven loop in the route; this module
refuses rather than approximates. ``simulate`` mirrors ``backtester._apply_signal``
for the market-order, zero-cost, T+1 case: fill at the bar close, a buy whose
notional exceeds cash is skipped (not shrunk), a sell closes the whole position,
and a trip's win is decided by average cost — the same arithmetic, in float.

## Portability to a vectorised engine

The kernel is structured as (1) signal arrays per (template, period) and (2) a
sequential state machine per combination. Step (1) is already shared across the
grid; step (2) is intentionally plain Python so parity with the Decimal engine
can be asserted to 1e-9. It can be lifted onto numpy without changing the
contract when a grid gets large enough to matter.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping, Optional, Sequence

from ..marketdata.provider import Bar
from .run_stats import headline_stats
from .spec import TemplateSpec, validate_spec
from .walk_forward import expand_grid

SUPPORTED_TEMPLATES = ("sma_cross", "dca")

#: Final-equity relative tolerance for the scan-parity judgment.
PARITY_TOLERANCE = 1e-9


class ScanKernelUnsupported(ValueError):
    """Raised when a spec/template cannot be scanned by this kernel."""


def supports(template: str) -> bool:
    return template in SUPPORTED_TEMPLATES


def _sma_series(closes: Sequence[float], n: int, cache: dict) -> list[Optional[float]]:
    """SMA at every bar, computed once per period; identical summation order to
    ``indicators.sma`` (``sum(closes[i-n+1:i+1]) / n``) so cross comparisons are
    bit-for-bit the same decisions as the event evaluator."""
    key = ("sma", n)
    if key in cache:
        return cache[key]
    out: list[Optional[float]] = [None] * len(closes)
    if n >= 1:
        for i in range(n - 1, len(closes)):
            out[i] = sum(closes[i - n + 1:i + 1]) / n
    cache[key] = out
    return out


def _sma_cross_events(
    closes: Sequence[float], fast: int, slow: int, cache: dict
) -> tuple[list[bool], list[bool]]:
    """(cross_up, cross_down) per bar, mirroring ``SmaCrossEvaluator``.

    ``_prev`` in the evaluator only advances on bars where both SMAs exist, so
    the first comparable pair establishes the baseline and the first *cross*
    can only happen one bar later — same here.
    """
    f = _sma_series(closes, fast, cache)
    s = _sma_series(closes, slow, cache)
    up = [False] * len(closes)
    down = [False] * len(closes)
    prev: Optional[tuple[float, float]] = None
    for i in range(len(closes)):
        if f[i] is None or s[i] is None:
            continue
        cur = (f[i], s[i])
        if prev is not None:
            pf, ps = prev
            if pf <= ps and cur[0] > cur[1]:
                up[i] = True
            elif pf >= ps and cur[0] < cur[1]:
                down[i] = True
        prev = cur
    return up, down


def _simulate_sma_cross(
    closes: Sequence[float], up: Sequence[bool], down: Sequence[bool],
    cash: float, quantity: float,
) -> dict:
    """State machine for the cross template (market orders at close, no costs)."""
    position = 0.0
    avg_cost: Optional[float] = None
    trip_realized = 0.0
    trades = 0
    closed = 0
    wins = 0
    equity: list[float] = []
    for i, c in enumerate(closes):
        if up[i] and position == 0:
            cost = quantity * c
            if cost <= cash:
                cash -= cost
                position = quantity
                avg_cost = c
                trip_realized = 0.0
                trades += 1
        elif down[i] and position > 0:
            qty = position
            cash += qty * c
            if avg_cost is not None:
                trip_realized += qty * (c - avg_cost)
            closed += 1
            if trip_realized > 0:
                wins += 1
            trip_realized = 0.0
            avg_cost = None
            position = 0.0
            trades += 1
        equity.append(cash + position * c)
    return {"equity": equity, "trade_count": trades, "closed_trips": closed,
            "winning_trips": wins}


def _simulate_dca(
    closes: Sequence[float], interval_bars: int, quantity: float, cash: float
) -> dict:
    """DCA template: buy ``quantity`` every ``interval_bars`` bars when affordable."""
    position = 0.0
    trades = 0
    equity: list[float] = []
    for i, c in enumerate(closes):
        if (i + 1) % interval_bars == 0:
            cost = quantity * c
            if cost <= cash:
                cash -= cost
                position += quantity
                trades += 1
        equity.append(cash + position * c)
    return {"equity": equity, "trade_count": trades, "closed_trips": 0,
            "winning_trips": 0}


def _stats_from_float_equity(
    equity: Sequence[float], initial_cash: Decimal, trade_count: int,
    closed_trips: int, winning_trips: int,
) -> dict:
    dec_equity = [Decimal(str(v)) for v in equity]
    stats = headline_stats(dec_equity, initial_cash, trade_count)
    stats["win_rate"] = (
        round(winning_trips / closed_trips, 6) if closed_trips else None
    )
    return stats


def scan_template(
    spec: TemplateSpec,
    bars: Sequence[Bar],
    initial_cash: Decimal,
    grid: Mapping[str, list],
    *,
    cache: Optional[dict] = None,
) -> list[dict]:
    """Scan every combination in ``grid`` against ``bars`` with the batch kernel.

    Returns rows ``{"params": combo, "stats": stats}`` in ``expand_grid`` order —
    the same shape the event-driven loop produced, so callers can rank / replace
    rows without a second representation.
    """
    if not supports(spec.template):
        raise ScanKernelUnsupported(
            f"template {spec.template!r} is not supported by the scan kernel "
            f"(supported: {', '.join(SUPPORTED_TEMPLATES)})"
        )
    if not bars:
        raise ScanKernelUnsupported("no bars to scan")
    closes = [float(b.close) for b in bars]
    cache = {} if cache is None else cache
    rows: list[dict] = []
    for combo in expand_grid(grid):
        merged = {**spec.params, **combo}
        scanned = validate_spec({
            "kind": spec.kind, "template": spec.template,
            "symbol": spec.symbol, "params": merged,
        })
        params = scanned.params
        if scanned.template == "sma_cross":
            fast, slow = int(params["fast"]), int(params["slow"])
            up, down = _sma_cross_events(closes, fast, slow, cache)
            sim = _simulate_sma_cross(
                closes, up, down, float(initial_cash), float(params["quantity"])
            )
        else:  # dca
            sim = _simulate_dca(
                closes, int(params["interval_bars"]), float(params["quantity"]),
                float(initial_cash),
            )
        stats = _stats_from_float_equity(
            sim["equity"], initial_cash, sim["trade_count"],
            sim["closed_trips"], sim["winning_trips"],
        )
        rows.append({"params": combo, "stats": stats})
    return rows


def parity_check(kernel_stats: Mapping[str, Any], event_stats: Mapping[str, Any]) -> dict:
    """Compare a kernel row against the event-driven replay of the same params.

    Judged on three fields that would catch any semantic drift: trade count
    (exact), final equity (relative tolerance ``PARITY_TOLERANCE``) and
    total return (absolute 1e-6, they are already rounded to 6 dp).
    """
    k_fe = kernel_stats.get("final_equity")
    e_fe = event_stats.get("final_equity")
    if k_fe is None or e_fe is None:
        rel = None
    elif e_fe == 0:
        rel = 0.0 if k_fe == 0 else float("inf")
    else:
        rel = abs(float(k_fe) - float(e_fe)) / abs(float(e_fe))
    k_tr = kernel_stats.get("trade_count")
    e_tr = event_stats.get("trade_count")
    k_ret = kernel_stats.get("total_return")
    e_ret = event_stats.get("total_return")
    ret_diff = (
        abs(float(k_ret) - float(e_ret))
        if k_ret is not None and e_ret is not None else None
    )
    ok = (
        k_tr == e_tr
        and (rel is not None and rel <= PARITY_TOLERANCE)
        and (ret_diff is None or ret_diff <= 1e-6)
    )
    return {
        "ok": ok,
        "trade_count_equal": k_tr == e_tr,
        "final_equity_rel_diff": rel,
        "total_return_abs_diff": ret_diff,
    }