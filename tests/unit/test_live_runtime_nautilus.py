"""Nautilus runtime wiring, verified against the real ``[live]`` package.

Skipped when the optional extra is not installed (the base image and the normal
CI do not install it). Run with ``uv sync --extra live`` to execute.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

pytest.importorskip("nautilus_trader")

from fd_paper_trading.live.data_client import make_data_client  # noqa: E402
from fd_paper_trading.live.runtime import NautilusLiveRuntime  # noqa: E402


class _Provider:
    async def get_bars(self, symbol, timeframe, limit):
        return []


def test_available_with_live_extra():
    assert NautilusLiveRuntime.available() is True


@pytest.mark.asyncio
async def test_paper_on_real_venue_node_builds_with_sandbox_exec():
    factory, config = make_data_client(_Provider(), ["BTC-USD"], interval_seconds=3600)
    node = NautilusLiveRuntime().build_paper_on_real_venue("SANDBOX", factory, config)
    try:
        assert node.is_built() is True
        assert str(node.trader_id) == "FD-PAPER-001"
    finally:
        node.dispose()
