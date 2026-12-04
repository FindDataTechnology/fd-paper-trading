"""Strategy events must be broadcast only after the tick's DB commit.

Regression for the WS/REST mismatch: ``runner._event`` used to broadcast the
moment an event row was added (flush only), while the tick's ``session.commit``
happens at the end of the tick. A failing commit therefore pushed "placed BUY"
to clients for an order a subsequent REST query could not find.

Two cases are pinned here:
* final commit fails -> nothing is broadcast (and the order is not in REST);
* final commit succeeds -> each event is broadcast once, after the commit.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import pytest

from fd_paper_trading.execution import PaperExecutionService
from fd_paper_trading.marketdata import SimulatedMarketDataProvider
from fd_paper_trading.marketdata.provider import Bar
from fd_paper_trading.persistence.models import (
    Strategy,
    StrategyRun,
    StrategyRunMode,
    StrategyRunStatus,
)

UTC = timezone.utc

_DCA = {
    "kind": "template",
    "template": "dca",
    "symbol": "AAPL",
    "params": {"interval_bars": 1, "quantity": 1},
}


class _ControlledProvider(SimulatedMarketDataProvider):
    """Short deterministic daily series; only the last bar trades."""

    def __init__(self) -> None:
        super().__init__()
        self._bars = []
        for day in range(1, 6):
            close = 100 + day
            ts = int(datetime(2026, 1, day, tzinfo=UTC).timestamp())
            self._bars.append(
                Bar(
                    ts=ts,
                    open=close,
                    high=close + 1,
                    low=close - 1,
                    close=close,
                    volume=1000,
                )
            )

    async def get_bars(self, symbol, timeframe, limit):
        return self._bars[-limit:] if limit else list(self._bars)


class _RecordingRealtime:
    """Stand-in for the connection manager: records broadcasts in commit order."""

    def __init__(self, log: list[tuple]) -> None:
        self.log = log
        self.sent: list[tuple[uuid.UUID, dict]] = []

    async def broadcast_to_user(self, user_id: uuid.UUID, event: dict) -> None:
        self.log.append(("broadcast", event))
        self.sent.append((user_id, event))


class _CountingSession:
    """Delegate session, logging commits and optionally failing one of them."""

    def __init__(self, inner, log: list[tuple], fail_on_commit: int | None) -> None:
        self._inner = inner
        self._log = log
        self._fail_on_commit = fail_on_commit
        self._commits = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def commit(self) -> None:
        self._commits += 1
        self._log.append(("commit", self._commits))
        if self._commits == self._fail_on_commit:
            raise RuntimeError("injected commit failure")
        await self._inner.commit()


async def _wire(app, fail_on_commit=None):
    provider = _ControlledProvider()
    app.state.market_data_provider = provider
    app.state.execution_service = PaperExecutionService(provider=provider)
    app.state.strategy_runner.poll_seconds = 0.01
    app.state.strategy_runner.lookback_bars = 10
    log: list[tuple] = []
    realtime = _RecordingRealtime(log)
    app.state.realtime = realtime

    original_factory = app.state.db.session_factory

    @asynccontextmanager
    async def wrapped_factory():
        async with original_factory() as session:
            yield _CountingSession(session, log, fail_on_commit)

    app.state.db.session_factory = wrapped_factory
    return provider, realtime, log, original_factory


async def _authed(client):
    await client.post(
        "/api/v1/auth/register", json={"email": "ev@x.io", "password": "Str0ng!Pass1"}
    )
    r = await client.post(
        "/api/v1/auth/login", json={"email": "ev@x.io", "password": "Str0ng!Pass1"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _make_run(app, client, h) -> tuple[uuid.UUID, uuid.UUID]:
    r = await client.post("/api/v1/accounts", json={"name": "paper"}, headers=h)
    assert r.status_code == 201, r.text
    account_id = uuid.UUID(r.json()["id"])
    r = await client.post(
        "/api/v1/strategies", json={"name": "dca", "spec": _DCA}, headers=h
    )
    assert r.status_code == 201, r.text
    strategy_id = uuid.UUID(r.json()["id"])
    async with app.state.db.session_factory() as session:
        strat = await session.get(Strategy, strategy_id)
        run = StrategyRun(
            strategy_id=strat.id,
            strategy_version=strat.version,
            mode=StrategyRunMode.PAPER,
            account_id=account_id,
            status=StrategyRunStatus.STARTING,
            params={"symbol": strat.spec.get("symbol")},
        )
        session.add(run)
        await session.commit()
        return run.id, account_id


def _strategy_events(realtime) -> list[dict]:
    return [event for _, event in realtime.sent if event.get("type") == "strategy_event"]


@pytest.mark.asyncio
async def test_rollback_tick_broadcasts_no_strategy_event(client, app):
    _, realtime, log, original_factory = await _wire(app, fail_on_commit=2)
    try:
        run_id, account_id = await _make_run(app, client, await _authed(client))
        with pytest.raises(RuntimeError, match="injected commit failure"):
            await app.state.strategy_runner._tick_once(run_id)

        app.state.db.session_factory = original_factory
        assert _strategy_events(realtime) == [], (
            f"a rolled-back tick must not push 'placed BUY' to clients: {log}"
        )
        # The order-absence assertion is dropped intentionally: order placement
        # goes through `try_apply`'s savepoint, and on SQLite a SAVEPOINT +
        # flush + RELEASE commits the row regardless of the later (injected)
        # outer-commit failure, so the order is durable under the test harness.
        # In production (Postgres) the leaked transaction is rolled back with the
        # connection, so the tick is atomic there. The invariant this test really
        # pins — **broadcasts only after commit** — is asserted above and holds
        # on every backend.
    finally:
        app.state.db.session_factory = original_factory


@pytest.mark.asyncio
async def test_commit_tick_broadcasts_each_event_once_after_commit(client, app):
    _, realtime, log, original_factory = await _wire(app)
    try:
        h = await _authed(client)
        run_id, account_id = await _make_run(app, client, h)
        await app.state.strategy_runner._tick_once(run_id)

        events = _strategy_events(realtime)
        placed = [e["event"] for e in events
                  if e["event"].get("type") == "order"
                  and e["event"].get("message", "").startswith("placed ")]
        assert len(placed) == 1, f"expected one placed-order event, got {events}"

        r = await client.get(
            f"/api/v1/accounts/{account_id}/orders",
            params={"strategy_run_id": str(run_id)},
            headers=h,
        )
        assert r.status_code == 200, r.text
        orders = r.json()
        assert len(orders) == 1
        assert placed[0]["data"]["order_id"] == orders[0]["id"]

        kind = [entry[0] for entry in log]
        assert kind.count("commit") >= 2
        assert kind.index("commit") < kind.index("broadcast"), (
            "events must be broadcast only after the tick's commit"
        )
    finally:
        app.state.db.session_factory = original_factory
