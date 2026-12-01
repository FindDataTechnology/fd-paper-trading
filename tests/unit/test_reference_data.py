"""Reference data: ontology master, fallback, degradation (tasks 3.1-3.3)."""

from __future__ import annotations

import pytest

from fd_paper_trading.reference.provider import ReferenceDataProvider


def _ok(payload):
    async def _lookup(symbol):
        return payload
    return _lookup


async def _none(_symbol):
    return None


async def _boom(_symbol):
    raise RuntimeError("source down")


@pytest.mark.asyncio
async def test_ontology_resolves_first():
    provider = ReferenceDataProvider(
        _ok({"asset_class": "crypto_spot", "venue": "BINANCE", "quote_currency": "USDT", "name": "BTC"}),
        _none,
    )
    ref = await provider.resolve("BTC-USD")
    assert ref is not None
    assert ref.asset_class == "crypto_spot"
    assert ref.source == "ontology"


@pytest.mark.asyncio
async def test_fallback_to_entity_resolution():
    provider = ReferenceDataProvider(
        _none,
        _ok({"asset_class": "us_equity", "venue": "XNAS", "quote_currency": "USD"}),
    )
    ref = await provider.resolve("AAPL")
    assert ref is not None and ref.source == "fd-open-data"


@pytest.mark.asyncio
async def test_neither_source_resolves():
    provider = ReferenceDataProvider(_none, _none)
    assert await provider.resolve("NOPE") is None


@pytest.mark.asyncio
async def test_outage_serves_last_known_good_degraded():
    payload = {"asset_class": "us_equity", "venue": "XNAS", "quote_currency": "USD"}
    provider = ReferenceDataProvider(_ok(payload), _none, ttl_seconds=0)
    first = await provider.resolve("AAPL")
    assert first is not None and first.degraded is False
    provider._ontology = _boom
    ref = await provider.resolve("AAPL")
    assert ref is not None
    assert ref.degraded is True
    assert ref.source == "ontology"  # last good source is preserved


@pytest.mark.asyncio
async def test_stale_marking():
    provider = ReferenceDataProvider(
        _ok({"asset_class": "us_equity", "venue": "XNAS"}), _none, freshness_seconds=0
    )
    ref = await provider.resolve("AAPL")
    assert ref is not None and ref.stale is True


@pytest.mark.asyncio
async def test_graph_enrichment_and_failure():
    facts = {"venue": "XNAS", "industry": "Software"}
    provider = ReferenceDataProvider(
        _ok({"asset_class": "us_equity", "venue": "XNAS"}), _none, _ok(facts)
    )
    detail = await provider.detail("AAPL")
    assert detail is not None
    assert detail["relationships"]["industry"] == "Software"

    provider._graph = _boom
    degraded = await provider.detail("AAPL")
    assert degraded is not None and degraded["degraded"] is True
    assert degraded["relationships"] == {"degraded": True}


@pytest.mark.asyncio
async def test_reference_without_asset_class_is_refused():
    provider = ReferenceDataProvider(_ok({"venue": "XNAS"}), _none)
    with pytest.raises(ValueError, match="asset_class"):
        await provider.resolve("AAPL")


@pytest.mark.asyncio
async def test_live_reference_wiring_uses_open_data_and_business_graph(monkeypatch):
    import fd_paper_trading.reference.live as live

    class FakeClient:
        def __init__(self, url, token=""):
            self.url = url

        def call_tool(self, name, args):
            if name == "get_entity":
                return {"code": "AAPL", "name_en": "Apple Inc.",
                        "metadata": {"exchange": "NASDAQ"}}
            if name == "graph_search":
                return {"results": [{"code": "gics_45", "name": "Technology"}]}
            return None

    monkeypatch.setattr(live, "McpHttpClient", FakeClient)
    provider = live.build_reference_provider(
        "http://open-data/mcp", "", "http://business/mcp", ""
    )
    assert provider is not None
    ref = await provider.resolve("AAPL")
    assert ref is not None
    assert ref.asset_class == "us_equity"
    assert ref.venue == "NASDAQ"
    detail = await provider.detail("AAPL")
    assert detail["relationships"]["neighbors"][0]["code"] == "gics_45"
