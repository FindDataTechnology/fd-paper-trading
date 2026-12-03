"""Multi-asset rules: quantization, settlement, session, asset-class gate.

Change `multi-asset-trading` tasks 4.2-4.5. These exercise the pure helpers and
the lot rule directly — no HTTP, no database.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from fd_paper_trading.execution.lots import LotLike, available
from fd_paper_trading.execution.service import OrderRejected, PaperExecutionService
from fd_paper_trading.marketdata.provider import (
    AssetClass,
    Instrument,
    Quote,
    SettlementRule,
    TradingCalendar,
)
from fd_paper_trading.marketdata.sessions import is_market_open
from fd_paper_trading.persistence.models import Account, OrderSide, OrderType


def _crypto() -> Instrument:
    return Instrument(
        symbol="BTC-USD",
        symbol_id="BTC-USD.SIM",
        venue="SIM",
        asset_class=AssetClass.CRYPTO_SPOT,
        quote_currency="USD",
        trading_calendar=TradingCalendar.CONTINUOUS,
        settlement_rule=SettlementRule.T0,
        price_tick=Decimal("0.01"),
        size_increment=Decimal("0.0001"),
    )


def _us() -> Instrument:
    return Instrument(
        symbol="AAPL",
        symbol_id="AAPL.XNAS",
        venue="XNAS",
        asset_class=AssetClass.US_EQUITY,
        trading_calendar=TradingCalendar.EXCHANGE_SESSIONS,
        settlement_rule=SettlementRule.T1,
    )


def _cn() -> Instrument:
    return Instrument(
        symbol="600000",
        symbol_id="600000.XSHG",
        venue="XSHG",
        asset_class=AssetClass.CN_EQUITY,
        quote_currency="CNY",
        trading_calendar=TradingCalendar.EXCHANGE_SESSIONS,
        settlement_rule=SettlementRule.T1,
    )


def _svc() -> PaperExecutionService:
    from fd_paper_trading.marketdata.simulated import SimulatedMarketDataProvider

    return PaperExecutionService(provider=SimulatedMarketDataProvider())


def test_fractional_crypto_quantity_accepted():
    assert _svc()._quantize_quantity(_crypto(), Decimal("0.0015")) == Decimal("0.0015")


def test_equity_fraction_rejected():
    with pytest.raises(OrderRejected) as exc:
        _svc()._quantize_quantity(_us(), Decimal("10.5"))
    assert exc.value.code == "invalid_quantity"


def test_non_positive_quantity_rejected():
    with pytest.raises(OrderRejected):
        _svc()._quantize_quantity(_crypto(), Decimal("0"))


def test_price_is_quantized_to_tick():
    inst = _crypto()
    assert PaperExecutionService._quantize_price(inst, Decimal("123.456")) == Decimal("123.46")


def test_zero_price_rejected():
    inst = Instrument(
        symbol="TINY", symbol_id="TINY.SIM", venue="SIM",
        asset_class=AssetClass.CRYPTO_SPOT, price_tick=Decimal("1"),
    )
    with pytest.raises(OrderRejected):
        PaperExecutionService._quantize_price(inst, Decimal("0.4"))


def test_asset_class_gate():
    svc = _svc()
    svc._assert_asset_class_allowed(Account(asset_classes=None), _crypto())
    svc._assert_asset_class_allowed(Account(asset_classes=["crypto_spot"]), _crypto())
    with pytest.raises(OrderRejected) as exc:
        svc._assert_asset_class_allowed(Account(asset_classes=["cn_equity"]), _crypto())
    assert exc.value.code == "asset_class_not_allowed"


def _quote(inst: Instrument) -> Quote:
    return Quote(instrument_id=inst.symbol_id, bid=Decimal("9.99"), ask=Decimal("10"))


def test_usd_account_buying_cny_instrument_rejected_currency_mismatch():
    svc = _svc()
    account = Account(currency="USD", cash_balance=Decimal("100000"))
    with pytest.raises(OrderRejected) as exc:
        svc._check_buying_power(
            account, OrderSide.BUY, OrderType.MARKET, Decimal("10"),
            None, None, _quote(_cn()), _cn(),
        )
    assert exc.value.code == "currency_mismatch"
    assert "USD" in exc.value.message and "CNY" in exc.value.message
    assert account.cash_balance == Decimal("100000"), "rejection must not move cash"


def test_same_currency_buying_power_unaffected():
    svc = _svc()
    account = Account(currency="USD", cash_balance=Decimal("100000"))
    svc._check_buying_power(
        account, OrderSide.BUY, OrderType.MARKET, Decimal("10"),
        None, None, _quote(_us()), _us(),
    )
    with pytest.raises(OrderRejected) as exc:
        svc._check_buying_power(
            Account(currency="USD", cash_balance=Decimal("10")),
            OrderSide.BUY, OrderType.MARKET, Decimal("10"),
            None, None, _quote(_us()), _us(),
        )
    assert exc.value.code == "insufficient_buying_power"


def test_t0_lot_sellable_same_day():
    lot = LotLike(remaining=Decimal("2"), unit_cost=Decimal("1"), opened_on=date(2026, 12, 1), settlement_rule="T+0")
    assert available([lot], date(2026, 12, 1)) == Decimal("2")


def test_t1_lot_not_sellable_same_day():
    lot = LotLike(remaining=Decimal("2"), unit_cost=Decimal("1"), opened_on=date(2026, 12, 1), settlement_rule="T+1")
    assert available([lot], date(2026, 12, 1)) == Decimal("0")
    assert available([lot], date(2026, 12, 2)) == Decimal("2")


def test_crypto_session_is_continuous():
    closed_now = datetime(2026, 12, 5, 3, 0, tzinfo=ZoneInfo("UTC"))  # Saturday
    assert is_market_open(_crypto(), at=closed_now) is True


def test_us_session_closed_on_weekend():
    weekend = datetime(2026, 12, 5, 15, 0, tzinfo=ZoneInfo("America/New_York"))
    assert is_market_open(_us(), at=weekend) is False


def test_us_session_open_during_regular_hours():
    open_time = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    assert is_market_open(_us(), at=open_time) is True


def test_cn_session_lunch_break_closed():
    lunch = datetime(2026, 12, 1, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert is_market_open(_cn(), at=lunch) is False


def test_market_order_rejected_when_closed(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(
        "fd_paper_trading.marketdata.sessions.is_market_open", lambda *a, **k: False
    )
    with pytest.raises(OrderRejected) as exc:
        svc._assert_session_open(_us(), "MARKET")
    assert exc.value.code == "market_closed"


def test_resting_order_accepted_when_closed(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(
        "fd_paper_trading.marketdata.sessions.is_market_open", lambda *a, **k: False
    )
    svc._assert_session_open(_us(), "LIMIT")  # no raise
