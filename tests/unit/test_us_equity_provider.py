"""US-equity provider over the federated view (task 4.6) + composite routing (2.4)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fd_paper_trading.marketdata.composite import CompositeMarketDataProvider
from fd_paper_trading.marketdata.provider import (
    AssetClass,
    Quote,
    classify_symbol,
)
from fd_paper_trading.marketdata.us_equity import UsEquityMarketDataProvider


class _FakeFetcher:
    async def __call__(self, sql: str, *args):
        if "from concepts" in sql:
            return [
                {"id": 1, "code": "price.open", "verified": True},
                {"id": 2, "code": "price.high", "verified": True},
                {"id": 3, "code": "price.low", "verified": True},
                {"id": 4, "code": "price.close", "verified": True},
                {"id": 5, "code": "trading_volume", "verified": True},
            ]
        if "select id from entities" in sql:
            return [{"id": 10}] if args[0] == "AAPL" else []
        if "from semantic_observations_all" in sql:
            return [
                {"date": "2026-08-13", "open": 220, "high": 224, "low": 219,
                 "close": 222, "volume": 1000},
                {"date": "2026-08-14", "open": 222, "high": 226, "low": 221,
                 "close": 225, "volume": 1200},
            ]
        if "name_en" in sql:
            return [{"code": "AAPL", "name_en": "Apple Inc."}]
        return []


def _provider() -> UsEquityMarketDataProvider:
    return UsEquityMarketDataProvider(fetcher=_FakeFetcher(), source="polygon")


def test_us_instrument_is_a_us_equity():
    inst = _provider().get_instrument("aapl")
    assert inst is not None
    assert inst.asset_class is AssetClass.US_EQUITY
    assert inst.venue == "XNAS"
    assert inst.quote_currency == "USD"
    assert inst.settlement_rule.value == "T+1"


def test_unknown_shape_has_no_instrument():
    assert _provider().get_instrument("BTC-USD") is None


@pytest.mark.asyncio
async def test_real_bars_are_returned():
    bars = await _provider().get_bars("AAPL", "1d", 100)
    assert len(bars) == 2
    assert bars[-1].close == Decimal("225")


@pytest.mark.asyncio
async def test_quote_derives_from_latest_close():
    q = await _provider().get_quote("AAPL")
    assert q is not None
    assert q.bid < Decimal("225") < q.ask


@pytest.mark.asyncio
async def test_unsupported_timeframe_is_rejected():
    with pytest.raises(ValueError):
        await _provider().get_bars("AAPL", "1m", 10)


def test_crypto_instrument_via_fd_provider():
    from fd_paper_trading.marketdata.fd_open_data import FdOpenDataMarketDataProvider

    p = FdOpenDataMarketDataProvider(
        concept_code="CRYPTO_PRICE", entity_type="crypto", frequency="daily"
    )
    inst = p.get_instrument("BTC-USD")
    assert inst is not None
    assert inst.asset_class is AssetClass.CRYPTO_SPOT
    assert inst.venue == "CRYPTO"
    assert inst.settlement_rule.value == "T+0"
    assert inst.size_increment == Decimal("0.0001")
    assert p._entity_code("eth/usdt") == "ETH"


def test_classifier():
    assert classify_symbol("600000") is AssetClass.CN_EQUITY
    assert classify_symbol("600000.SH") is AssetClass.CN_EQUITY
    assert classify_symbol("AAPL") is AssetClass.US_EQUITY
    assert classify_symbol("BTC-USD") is AssetClass.CRYPTO_SPOT
    assert classify_symbol("ETH/USDT") is AssetClass.CRYPTO_SPOT


class _Stub:
    def __init__(self, cls):
        self._cls = cls

    def get_instrument(self, symbol):
        from fd_paper_trading.marketdata.provider import Instrument

        return Instrument(
            symbol=symbol.upper(), symbol_id=f"{symbol.upper()}.T",
            venue="T", asset_class=self._cls,
        )

    async def get_quote(self, symbol):
        return Quote(instrument_id=symbol, bid=Decimal("1"), ask=Decimal("2"))

    async def search_instruments(self, q):
        return []

    async def get_bars(self, symbol, timeframe, limit):
        return []


@pytest.mark.asyncio
async def test_composite_routes_by_class():
    providers = {
        AssetClass.CN_EQUITY: _Stub(AssetClass.CN_EQUITY),
        AssetClass.US_EQUITY: _Stub(AssetClass.US_EQUITY),
        AssetClass.CRYPTO_SPOT: _Stub(AssetClass.CRYPTO_SPOT),
    }
    comp = CompositeMarketDataProvider(providers)
    assert comp.get_instrument("600000").asset_class is AssetClass.CN_EQUITY
    assert comp.get_instrument("AAPL").asset_class is AssetClass.US_EQUITY
    assert comp.get_instrument("BTC-USD").asset_class is AssetClass.CRYPTO_SPOT


@pytest.mark.asyncio
async def test_unconfigured_class_is_a_gap():
    comp = CompositeMarketDataProvider({AssetClass.US_EQUITY: _Stub(AssetClass.US_EQUITY)})
    assert comp.get_instrument("600000") is None
    assert await comp.get_quote("600000") is None
    assert await comp.get_bars("600000", "1d", 10) == []


class _SearchStub(_Stub):
    def __init__(self, cls, hits):
        super().__init__(cls)
        self._hits = hits

    async def search_instruments(self, q):
        from fd_paper_trading.marketdata.provider import InstrumentSearchResult

        return [
            InstrumentSearchResult(symbol=sym, name=sym, venue="T")
            for sym in self._hits
        ]


@pytest.mark.asyncio
async def test_composite_search_drops_mislabelled_hits():
    cn = _SearchStub(AssetClass.CN_EQUITY, ["AAPL", "600000"])
    us = _SearchStub(AssetClass.US_EQUITY, ["AAPL"])
    comp = CompositeMarketDataProvider(
        {AssetClass.CN_EQUITY: cn, AssetClass.US_EQUITY: us}
    )
    hits = await comp.search_instruments("a")
    symbols = [h.symbol for h in hits]
    assert set(symbols) == {"AAPL", "600000"}
    # AAPL must come from the US provider (the CN one is filtered out).
    assert symbols.count("AAPL") == 1
