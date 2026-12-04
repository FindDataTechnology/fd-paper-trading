"""fix-paper-legacy-position-realized-pnl: selling a lot-less legacy position.

``_apply_fill`` initialised ``realized`` to 0 and only the "SELL with lots"
branch replaced it. ``_update_position``'s average-cost fallback runs only when
realized is None, so the 0 won and the sell recorded realized_pnl = 0.
"""

import uuid
from decimal import Decimal

from sqlalchemy import select

from fd_paper_trading.execution.costs import CostModel
from fd_paper_trading.execution.service import PaperExecutionService
from fd_paper_trading.marketdata.provider import Quote
from fd_paper_trading.marketdata.simulated import SimulatedMarketDataProvider
from fd_paper_trading.persistence.models import Account, Fill, Position


class TwelveDollarProvider(SimulatedMarketDataProvider):
    async def get_quote(self, symbol: str):
        return Quote(
            instrument_id=f"{symbol.upper()}.SIM",
            bid=Decimal("12"),
            ask=Decimal("12"),
        )


async def _legacy_position(session, account_id, quantity="100", avg="10") -> None:
    """A position from before lots existed: quantity + average cost, no rows."""
    session.add(
        Position(
            account_id=account_id,
            instrument_id="AAPL.SIM",
            symbol="AAPL",
            asset_class="us_equity",
            quote_currency="USD",
            settlement_rule="T+1",
            quantity=Decimal(quantity),
            avg_price=Decimal(avg),
            realized_pnl=Decimal("0"),
        )
    )
    await session.commit()


async def test_full_sell_of_lot_less_position_realizes_avg_cost_pnl(
    app, client, auth_headers, create_account
):
    h = await auth_headers("legacy@example.com")
    aid = (await create_account(h, starting_balance=Decimal("1000"))).json()["id"]
    uid = uuid.UUID(aid)
    service = PaperExecutionService(
        provider=TwelveDollarProvider(), cost_model=CostModel(enabled=False)
    )

    async with app.state.db.session_factory() as session:
        account = await session.get(Account, uid)
        await _legacy_position(session, uid)
        cash_before = account.cash_balance

        sell = await service.place_order(
            session, account, "AAPL", "SELL", "MARKET", Decimal("100")
        )
        await session.commit()

        fill = (
            await session.execute(select(Fill).where(Fill.order_id == sell.id))
        ).scalar_one()
        position = (
            await session.execute(select(Position).where(Position.account_id == uid))
        ).scalar_one()

    # (12 - 10) × 100 = 200, on both the fill and the position accumulator.
    assert fill.realized_pnl == Decimal("200")
    assert position.realized_pnl == Decimal("200")
    assert position.quantity == Decimal("0")
    assert account.cash_balance == cash_before + Decimal("1200")


async def test_partial_sell_of_lot_less_position_realizes_pro_rata(
    app, client, auth_headers, create_account
):
    h = await auth_headers("legacy-partial@example.com")
    aid = (await create_account(h, starting_balance=Decimal("1000"))).json()["id"]
    uid = uuid.UUID(aid)
    service = PaperExecutionService(
        provider=TwelveDollarProvider(), cost_model=CostModel(enabled=False)
    )

    async with app.state.db.session_factory() as session:
        account = await session.get(Account, uid)
        await _legacy_position(session, uid)
        sell = await service.place_order(
            session, account, "AAPL", "SELL", "MARKET", Decimal("50")
        )
        await session.commit()

        fill = (
            await session.execute(select(Fill).where(Fill.order_id == sell.id))
        ).scalar_one()
        position = (
            await session.execute(select(Position).where(Position.account_id == uid))
        ).scalar_one()

    assert fill.realized_pnl == Decimal("100")
    assert position.realized_pnl == Decimal("100")
    assert position.quantity == Decimal("50")
