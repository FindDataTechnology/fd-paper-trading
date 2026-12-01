"""Backtest settlement is per asset class (change multi-asset-trading, 6.2)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fd_paper_trading.marketdata.provider import Bar
from fd_paper_trading.strategy.backtester import replay


class _SameBarRoundTrip:
    async def evaluate(self, ctx) -> None:
        ctx.buy(1)
        ctx.sell(1)


def _bars() -> list[Bar]:
    return [
        Bar(ts=1, open=Decimal("10"), high=Decimal("10"), low=Decimal("10"),
            close=Decimal("10"), volume=Decimal("0")),
        Bar(ts=2, open=Decimal("10"), high=Decimal("10"), low=Decimal("10"),
            close=Decimal("10"), volume=Decimal("0")),
    ]


@pytest.mark.asyncio
async def test_t1_blocks_same_bar_round_trip():
    res = await replay(_bars(), _SameBarRoundTrip(), Decimal("1000"),
                       settlement_rule="T+1")
    assert res.stats["trade_count"] == 3  # bar1: buy only; bar2: buy + yesterday's share sells
    assert res.equity_points[-1][1] == Decimal("1000")


@pytest.mark.asyncio
async def test_t0_allows_same_bar_round_trip():
    res = await replay(_bars(), _SameBarRoundTrip(), Decimal("1000"),
                       settlement_rule="T+0")
    assert res.stats["trade_count"] == 4  # both buys and both sells fill
    assert res.equity_points[-1][1] == Decimal("1000")
