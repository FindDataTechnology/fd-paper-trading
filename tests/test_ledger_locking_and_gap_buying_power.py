"""Red/green evidence for fix-ledger-locking-and-gap-buying-power.

Three defects, three deterministic interleavings:
A. a fill committed by another session between the order commit and the in-line
   stop evaluation must not be clobbered by a stale ORM object;
B. a gapped stop BUY must reserve at the reachable ask (the same field the
   landed stop-fill fix uses), never at the stop price;
C. cancel/replace must re-read the Order row under FOR UPDATE so a competing
   terminal transition is visible before the state machine decides.

SQLite does not emit FOR UPDATE, so the lock itself is asserted through the
`AsyncSession.get` call signature; the stale-state assertions use two sessions
on the shared test database and are red on the unfixed code.
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from fd_paper_trading.execution.service import OrderRejected
from fd_paper_trading.marketdata.simulated import SimulatedMarketDataProvider
from fd_paper_trading.persistence.models import Account, Order, OrderStatus


class MoveableProvider(SimulatedMarketDataProvider):
    """Simulated provider whose base price the test can move (a new close)."""

    def __init__(self) -> None:
        self.overrides: dict[str, Decimal] = {}

    async def get_quote(self, symbol: str):
        from fd_paper_trading.marketdata.provider import Quote

        base = self.overrides.get(symbol.upper())
        if base is None:
            return await super().get_quote(symbol)
        return Quote(
            instrument_id=f"{symbol.upper()}.SIM",
            bid=base - Decimal("0.05"),
            ask=base + Decimal("0.05"),
        )


def _dec(value) -> Decimal:
    return Decimal(str(value))


def _order_payload(aid, **extra):
    return {"account_id": str(aid), "symbol": "AAPL", **extra}


async def _account_cash(app, aid) -> Decimal:
    async with app.state.db.session_factory() as session:
        account = await session.get(Account, uuid.UUID(str(aid)))
        return account.cash_balance


# ---- A: lost update on the account row --------------------------------------


async def test_inline_stop_evaluation_uses_a_fresh_locked_account(
    app, client, auth_headers, create_account, monkeypatch
):
    """A competing fill committed after the order commit must not be overwritten."""
    headers = await auth_headers("ledger-a@example.com")
    aid = (await create_account(headers, starting_balance=Decimal("10000"))).json()["id"]
    service = app.state.execution_service

    seen_balances: list[Decimal] = []
    get_kwargs: list[dict] = []
    original_get = AsyncSession.get

    async def spy_get(self, entity, ident, **kwargs):
        if entity is Account and kwargs.get("with_for_update"):
            get_kwargs.append(kwargs)
            # Competing fill commits in the gap between the order commit and
            # the account re-fetch.
            async with app.state.db.session_factory() as other:
                other_account = await original_get(other, Account, uuid.UUID(str(aid)))
                other_account.cash_balance -= Decimal("100")
                await other.commit()
        return await original_get(self, entity, ident, **kwargs)

    async def interleaved_evaluate(session, account, symbol=None):
        seen_balances.append(account.cash_balance)
        # This path's own ledger write, based on whichever account object it got.
        account.cash_balance -= Decimal("1")
        return []

    monkeypatch.setattr(AsyncSession, "get", spy_get)
    monkeypatch.setattr(service, "evaluate_open_stops", interleaved_evaluate)

    placed = await client.post(
        "/api/v1/orders",
        json=_order_payload(
            aid,
            side="BUY",
            order_type="LIMIT",
            quantity="1",
            limit_price="1.00",
        ),
        headers=headers,
    )
    assert placed.status_code == 202, placed.text

    assert seen_balances == [Decimal("9900")], (
        f"stop evaluation saw a stale account: {seen_balances}"
    )
    assert await _account_cash(app, aid) == Decimal("9899")
    assert any(
        call.get("with_for_update") is True and call.get("populate_existing") is True
        for call in get_kwargs
    ), f"account was not re-read under FOR UPDATE: {get_kwargs}"


# ---- B: gap-aware buying power -----------------------------------------------


async def test_gapped_stop_buy_is_rejected_at_the_reachable_ask(
    app, client, auth_headers, create_account
):
    """A gap-up fill above the stop must not drive cash negative.

    ask=99.05 at placement, ask=105.05 at trigger, stop=100, 100 shares,
    cash=10010: the stop-price reservation (10002.50 with fees) passes, but
    the reachable ask costs 10507.63 and must be refused.
    """
    headers = await auth_headers("ledger-b@example.com")
    aid = (await create_account(headers, starting_balance=Decimal("10010"))).json()["id"]
    provider = MoveableProvider()
    provider.overrides["AAPL"] = Decimal("99.00")
    app.state.execution_service.provider = provider

    placed = await client.post(
        "/api/v1/orders",
        json=_order_payload(
            aid,
            side="BUY",
            order_type="STOP",
            quantity="100",
            stop_price="100.00",
        ),
        headers=headers,
    )
    assert placed.status_code == 202, placed.text
    order_id = placed.json()["id"]
    assert placed.json()["status"] == "OPEN", "the stop should rest below the market"

    provider.overrides["AAPL"] = Decimal("105.00")
    async with app.state.db.session_factory() as session:
        account = await session.get(Account, uuid.UUID(str(aid)), with_for_update=True)
        await app.state.execution_service.evaluate_open_stops(
            session, account, symbol="AAPL"
        )
        await session.commit()

    fill = (await client.get(f"/api/v1/orders/{order_id}", headers=headers)).json()
    assert fill["status"] == "REJECTED", fill
    assert fill["reject_reason"].startswith("insufficient_buying_power"), fill
    assert await _account_cash(app, aid) == Decimal("10010"), "no cash may move on a rejection"


# ---- C: cancel/replace lock the target order row -----------------------------


async def test_cancel_locks_order_and_sees_a_competing_terminal_state(
    app, client, auth_headers, create_account, place_order, monkeypatch
):
    headers = await auth_headers("ledger-c1@example.com")
    aid = (await create_account(headers, starting_balance=Decimal("10000"))).json()["id"]
    placed = await place_order(
        headers, aid, order_type="LIMIT", quantity="1", limit_price="1.00"
    )
    oid = uuid.UUID(placed.json()["id"])
    service = app.state.execution_service

    get_kwargs: list[dict] = []
    original_get = AsyncSession.get

    async def spy_get(self, entity, ident, **kwargs):
        if entity is Order:
            get_kwargs.append(kwargs)
        return await original_get(self, entity, ident, **kwargs)

    async with app.state.db.session_factory() as session:
        stale = await original_get(session, Order, oid)
        # A concurrent stop trigger fills the same order before we take the lock.
        async with app.state.db.session_factory() as other:
            other_order = await original_get(other, Order, oid)
            other_order.status = OrderStatus.FILLED
            await other.commit()

        monkeypatch.setattr(AsyncSession, "get", spy_get)
        with pytest.raises(OrderRejected) as exc:
            await service.cancel_order(session, stale)
        assert exc.value.code == "not_cancellable"

    assert any(
        call.get("with_for_update") is True and call.get("populate_existing") is True
        for call in get_kwargs
    ), f"cancel did not lock the Order row: {get_kwargs}"


async def test_replace_locks_order_and_sees_a_competing_terminal_state(
    app, client, auth_headers, create_account, place_order, monkeypatch
):
    headers = await auth_headers("ledger-c2@example.com")
    aid = (await create_account(headers, starting_balance=Decimal("10000"))).json()["id"]
    placed = await place_order(
        headers, aid, order_type="LIMIT", quantity="1", limit_price="1.00"
    )
    oid = uuid.UUID(placed.json()["id"])
    service = app.state.execution_service

    get_kwargs: list[dict] = []
    original_get = AsyncSession.get

    async def spy_get(self, entity, ident, **kwargs):
        if entity is Order:
            get_kwargs.append(kwargs)
        return await original_get(self, entity, ident, **kwargs)

    async with app.state.db.session_factory() as session:
        stale = await original_get(session, Order, oid)
        account = await original_get(session, Account, uuid.UUID(str(aid)))
        async with app.state.db.session_factory() as other:
            other_order = await original_get(other, Order, oid)
            other_order.status = OrderStatus.CANCELLED
            await other.commit()

        monkeypatch.setattr(AsyncSession, "get", spy_get)
        with pytest.raises(OrderRejected) as exc:
            await service.replace_order(
                session, account, stale, quantity=Decimal("2")
            )
        assert exc.value.code == "not_modifiable"

    assert any(
        call.get("with_for_update") is True and call.get("populate_existing") is True
        for call in get_kwargs
    ), f"replace did not lock the Order row: {get_kwargs}"
