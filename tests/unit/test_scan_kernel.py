"""Batch parameter-scan kernel parity (change: backtest-tearsheet-and-scan).

The kernel is only worth having if it produces the *same numbers* as the
event-driven reference. These tests compare every grid combination on both
engines (``replay`` with the same template spec) and require:

- identical trade count;
- final equity within ``PARITY_TOLERANCE`` (1e-9 relative);
- total return within 1e-6 absolute.

Two templates are covered (``sma_cross`` with several period pairs and both
cross directions, ``dca`` with an unaffordable-buy skip), plus the refusal
path for templates the kernel does not implement.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from fd_paper_trading.marketdata.provider import Bar
from fd_paper_trading.strategy import build_evaluator, replay, validate_spec
from fd_paper_trading.strategy.scan_kernel import (
    PARITY_TOLERANCE,
    ScanKernelUnsupported,
    parity_check,
    scan_template,
    supports,
)


def _bars(closes, volumes=None) -> list[Bar]:
    out = []
    for i, c in enumerate(closes):
        ts = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()) + i * 86_400
        px = Decimal(str(c))
        out.append(Bar(ts=ts, open=px, high=px, low=px, close=px,
                       volume=Decimal(str(volumes[i]) if volumes else "10000")))
    return out


def _wave(n: int) -> list[float]:
    """A deterministic zig-zag with enough crossings for SMA pairs."""
    out = []
    for i in range(n):
        base = 100 + i * 0.2
        swing = 6 * ((i % 12) - 6) / 6 if (i // 12) % 2 == 0 else 6 * (6 - (i % 12)) / 6
        out.append(round(base + swing, 4))
    return out


def _template_spec(template: str, params: dict):
    return validate_spec({
        "kind": "template", "template": template,
        "symbol": "600519.SH", "params": params,
    })


async def _event_stats(spec, bars, cash: Decimal) -> dict:
    res = await replay(bars, build_evaluator(spec), cash)
    return res.stats


@pytest.mark.asyncio
async def test_sma_cross_kernel_matches_event_driven_on_grid():
    bars = _bars(_wave(90))
    cash = Decimal("100000")
    base = _template_spec("sma_cross", {"fast": 3, "slow": 8, "quantity": 100})
    grid = {"fast": [2, 3, 5, 8], "slow": [10, 15, 25]}
    rows = scan_template(base, bars, cash, grid)
    assert len(rows) == 12
    trades_seen = 0
    for row in rows:
        spec = _template_spec(
            "sma_cross", {**base.params, **row["params"]}
        )
        ev = await _event_stats(spec, bars, cash)
        pc = parity_check(row["stats"], ev)
        assert pc["ok"], (row["params"], pc, row["stats"], ev)
        assert pc["trade_count_equal"]
        assert pc["final_equity_rel_diff"] <= PARITY_TOLERANCE
        trades_seen += int(ev.get("trade_count") or 0)
    # sanity: the fixture actually trades, otherwise parity is vacuous
    assert trades_seen > 0


@pytest.mark.asyncio
async def test_dca_kernel_matches_event_driven_including_unaffordable_skip():
    bars = _bars([10, 11, 12, 10, 9, 8, 9, 10, 11, 12, 13, 14])
    cash = Decimal("10000")
    base = _template_spec("dca", {"interval_bars": 2, "quantity": 10})
    grid = {"interval_bars": [1, 2, 3, 5], "quantity": [10, 150]}
    rows = scan_template(base, bars, cash, grid)
    assert len(rows) == 8
    for row in rows:
        spec = _template_spec("dca", {**base.params, **row["params"]})
        ev = await _event_stats(spec, bars, cash)
        pc = parity_check(row["stats"], ev)
        assert pc["ok"], (row["params"], pc, row["stats"], ev)
    # quantity=150 at ~10-14 costs 1500-2100: affordable here, but 150 fills are 150 units
    q150 = [r for r in rows if r["params"]["quantity"] == 150][0]
    assert q150["stats"]["trade_count"] >= 1


@pytest.mark.asyncio
async def test_dca_unaffordable_buy_is_skipped_in_both_engines():
    bars = _bars([100, 100, 100])
    cash = Decimal("50")
    base = _template_spec("dca", {"interval_bars": 1, "quantity": 1})
    rows = scan_template(base, bars, cash, {"interval_bars": [1]})
    assert rows[0]["stats"]["trade_count"] == 0
    ev = await _event_stats(_template_spec("dca", {"interval_bars": 1, "quantity": 1}),
                            bars, cash)
    assert ev["trade_count"] == 0
    assert parity_check(rows[0]["stats"], ev)["ok"]


def test_indicator_series_are_shared_across_combinations():
    bars = _bars(_wave(60))
    base = _template_spec("sma_cross", {"fast": 3, "slow": 8, "quantity": 100})
    cache: dict = {}
    scan_template(base, bars, Decimal("100000"),
                  {"fast": [2, 3], "slow": [10, 15]}, cache=cache)
    # 2 fast + 2 slow unique periods -> 4 SMA arrays, not 4 combos * 2 = 8
    assert set(cache) == {("sma", 2), ("sma", 3), ("sma", 10), ("sma", 15)}


def test_kernel_refuses_unsupported_template():
    assert supports("sma_cross") and supports("dca")
    assert not supports("rsi_reversion")
    bars = _bars([1, 2, 3, 4, 5])
    spec = _template_spec("rsi_reversion", {"quantity": 1})
    with pytest.raises(ScanKernelUnsupported):
        scan_template(spec, bars, Decimal("1000"), {"period": [14]})


def test_parity_check_flags_trade_count_and_equity_drift():
    k = {"final_equity": 100000.0, "trade_count": 2, "total_return": 0.0}
    assert parity_check(k, dict(k))["ok"] is True
    drift = {"final_equity": 100000.5, "trade_count": 2, "total_return": 0.0}
    pc = parity_check(k, drift)
    assert pc["ok"] is False and pc["trade_count_equal"] is True
    assert pc["final_equity_rel_diff"] > PARITY_TOLERANCE
    cnt = {"final_equity": 100000.0, "trade_count": 3, "total_return": 0.0}
    assert parity_check(k, cnt)["ok"] is False