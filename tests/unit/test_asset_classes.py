"""The multi-asset instrument contract (change `multi-asset-trading`, task 1.1)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fd_paper_trading.marketdata.provider import (
    AssetClass,
    Instrument,
    SettlementRule,
    TradingCalendar,
)


def test_instrument_carries_market_attributes() -> None:
    inst = Instrument(
        symbol="BTC-USD",
        symbol_id="BTC-USD.SIM",
        venue="SIM",
        asset_class=AssetClass.CRYPTO_SPOT,
        name="Bitcoin",
        quote_currency="USD",
        trading_calendar=TradingCalendar.CONTINUOUS,
        settlement_rule=SettlementRule.T0,
        price_tick=Decimal("0.01"),
        size_increment=Decimal("0.0001"),
    )
    assert inst.asset_class is AssetClass.CRYPTO_SPOT
    assert inst.quote_currency == "USD"
    assert inst.trading_calendar is TradingCalendar.CONTINUOUS
    assert inst.settlement_rule is SettlementRule.T0
    assert inst.price_tick == Decimal("0.01")
    assert inst.size_increment == Decimal("0.0001")
    assert str(inst) == "BTC-USD.SIM"


def test_asset_class_is_a_value() -> None:
    assert AssetClass.CN_EQUITY == "cn_equity"
    assert AssetClass.US_EQUITY == "us_equity"
    assert AssetClass.CRYPTO_SPOT == "crypto_spot"
    assert SettlementRule.T0 == "T+0"
    assert SettlementRule.T1 == "T+1"


def test_missing_or_invalid_asset_class_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown asset class"):
        Instrument(
            symbol="X",
            symbol_id="X.SIM",
            venue="SIM",
            asset_class="equity",  # type: ignore[arg-type]
        )
