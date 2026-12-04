"""fix-paper-rejected-order-rollback: a rejected fill must leave no order row.

The bug lives below the HTTP layer: the API rolls the session back on
OrderRejected anyway. The strategy runner catches the rejection, records an
event and commits the same session, so a PENDING row flushed before the fill
would be persisted forever and count toward the open-order/daily caps.
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from fd_paper_trading.execution.service import OrderRejected
from fd_paper_trading.persistence.models import Account, Order, OrderStatus, Position
from fd_paper_trading.persistence.repositories import OrderRepository


async def test_same_day_sell_rejection_leaves_no_order_row(
    app, client, auth_headers, create_account
):
    h = await auth_headers("rollback@example.com")
    aid = (await create_account(h, starting_balance=Decimal("100000"))).json()["id"]
    uid = uuid.UUID(aid)
    service = app.state.execution_service

    async with app.state.db.session_factory() as session:
        account = await session.get(Account, uid)
        buy = await service.place_order(
            session, account, "AAPL", "BUY", "MARKET", Decimal("10")
        )
        assert buy.status == OrderStatus.FILLED
        await session.commit()
        cash_after_buy = account.cash_balance

        # T+1: the lot opened today is not sellable, so _apply_fill raises
        # *after* the SELL order row was flushed.
        with pytest.raises(OrderRejected) as excinfo:
            await service.place_order(
                session, account, "AAPL", "SELL", "MARKET", Decimal("10")
            )
        assert excinfo.value.code == "insufficient_position"
        # Exactly what the runner does after catching the rejection.
        await session.commit()

    async with app.state.db.session_factory() as session:
        orders = list(
            (await session.execute(select(Order).where(Order.account_id == uid))).scalars()
        )
        assert [(o.side, o.status) for o in orders] == [("BUY", OrderStatus.FILLED)]

        account = await session.get(Account, uid)
        # Numeric(20, 4) rounds the stored balance; compare at that precision.
        assert account.cash_balance == cash_after_buy.quantize(Decimal("0.0001"))

        position = (
            await session.execute(select(Position).where(Position.account_id == uid))
        ).scalar_one()
        assert position.quantity == Decimal("10")

        active = await OrderRepository(session).list_active_for_account(uid, account.user_id)
        assert active == [], "a rejected order must not occupy an active-order slot"


async def test_oversell_rejection_leaves_no_order_row(
    app, client, auth_headers, create_account
):
    """Same savepoint boundary: an oversell is refused too, with no phantom row."""
    h = await auth_headers("oversell@example.com")
    aid = (await create_account(h, starting_balance=Decimal("100000"))).json()["id"]
    uid = uuid.UUID(aid)
    service = app.state.execution_service

    async with app.state.db.session_factory() as session:
        account = await session.get(Account, uid)
        with pytest.raises(OrderRejected) as excinfo:
            await service.place_order(
                session, account, "AAPL", "SELL", "MARKET", Decimal("10")
            )
        assert excinfo.value.code == "insufficient_position"
        await session.commit()

    async with app.state.db.session_factory() as session:
        orders = list(
            (await session.execute(select(Order).where(Order.account_id == uid))).scalars()
        )
        assert orders == []
        account = await session.get(Account, uid)
        active = await OrderRepository(session).list_active_for_account(uid, account.user_id)
        assert active == []

