"""MCP-backed market-data provider: calls the deployed data service."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fd_paper_trading.marketdata.mcp_provider import McpMarketDataProvider
from fd_paper_trading.marketdata.provider import AssetClass


class FakeClient:
    def __init__(self):
        self.calls = []

    def call_tool(self, name, args):
        self.calls.append((name, args))
        if name == "list_concepts":
            return [{"id": 7, "code": "CRYPTO_PRICE", "entity_type": "crypto"}]
        if name == "get_entity":
            return {"id": 73, "code": "BTC"} if args.get("code") == "BTC" else None
        if name == "price_series":
            return {
                "bars": [
                    {"date": "2026-08-13", "open": 59000, "high": 59000,
                     "low": 59000, "close": 59000, "volume": 1},
                    {"date": "2026-08-14", "open": 60000, "high": 60000,
                     "low": 60000, "close": 60000, "volume": 1},
                ],
            }
        if name == "semantic_search_entities":
            return {"results": [{"code": "BTC", "name_en": "Bitcoin"}]}
        if name == "get_entity":
            return {"id": 73, "code": "BTC"} if args.get("code") == "BTC" else None if args.get("code") == "BTC" else None
        return None


def _crypto() -> McpMarketDataProvider:
    return McpMarketDataProvider(
        FakeClient(),
        concept_code="CRYPTO_PRICE",
        entity_type="crypto",
        asset_class=AssetClass.CRYPTO_SPOT,
        venue="CRYPTO",
        quote_currency="USD",
        price_tick=Decimal("0.01"),
        size_increment=Decimal("0.0001"),
    )


def test_crypto_instrument_from_service_provider():
    inst = _crypto().get_instrument("BTC-USD")
    assert inst is not None
    assert inst.asset_class is AssetClass.CRYPTO_SPOT
    assert inst.venue == "CRYPTO"
    assert inst.settlement_rule.value == "T+0"


@pytest.mark.asyncio
async def test_bars_come_from_the_service():
    bars = await _crypto().get_bars("BTC-USD", "1d", 10)
    assert len(bars) == 2
    assert bars[-1].close == Decimal("60000")


@pytest.mark.asyncio
async def test_quote_derives_from_the_last_service_point():
    q = await _crypto().get_quote("BTC-USD")
    assert q is not None
    assert q.bid < Decimal("60000") < q.ask


@pytest.mark.asyncio
async def test_unknown_entity_is_a_gap():
    client = FakeClient()
    client.call_tool = lambda name, args: (
        {"bars": []} if name == "price_series"
        else FakeClient.call_tool(client, name, args)
    )
    p = McpMarketDataProvider(
        client, concept_code="CRYPTO_PRICE", entity_type="crypto",
        asset_class=AssetClass.CRYPTO_SPOT, venue="CRYPTO",
    )
    assert await p.get_bars("NOPE-USD", "1d", 10) == []
    assert await p.get_quote("NOPE-USD") is None


@pytest.mark.asyncio
async def test_search_uses_the_service_entity_list():
    hits = await _crypto().search_instruments("bit")
    assert [h.symbol for h in hits] == ["BTC-USD"]
    assert hits[0].asset_class == "crypto_spot"


def test_build_uses_the_mcp_service_when_configured():
    from fd_paper_trading.config import Settings
    from fd_paper_trading.marketdata import build_market_data_provider

    settings = Settings(
        fd_open_data_mcp_url="http://fd-open-data-mcp:8300/mcp",
        market_data_source_id="",
    )
    provider = build_market_data_provider(settings)
    assert provider.get_instrument("AAPL").asset_class is AssetClass.US_EQUITY
    assert provider.get_instrument("BTC-USD").asset_class is AssetClass.CRYPTO_SPOT
    assert provider.get_instrument("600000") is None  # no CN source configured


def test_default_build_without_any_source_is_simulated():
    """The no-MCP/no-source path must still bind AssetClass (startup regression)."""
    from fd_paper_trading.config import Settings
    from fd_paper_trading.marketdata import build_market_data_provider
    from fd_paper_trading.marketdata.simulated import SimulatedMarketDataProvider

    provider = build_market_data_provider(Settings(market_data_source_id=""))
    assert isinstance(provider, SimulatedMarketDataProvider)


def test_sse_multiline_data_is_reassembled():
    from fd_paper_trading.marketdata.mcp_client import McpHttpClient

    text = (
        "event: message\n"
        "data: {\"jsonrpc\":\"2.0\",\"id\":2,\n"
        ' "result":{"content":[{"text":"ok"}]}}\n'
        "\n"
    )
    msg = McpHttpClient._parse_sse(text, 2)
    assert msg is not None
    assert msg["result"]["content"][0]["text"] == "ok"


def test_mcp_client_rehandshakes_when_session_is_lost(monkeypatch):
    from fd_paper_trading.marketdata.mcp_client import McpHttpClient

    class Resp:
        def __init__(self, status, text="", content=b""):
            self.status_code = status
            self.text = text
            self.content = content
            self.headers = {}

        def json(self):
            import json as _j

            return _j.loads(self.text)

    class FakeHttp:
        def __init__(self):
            self.responses = [
                Resp(404, '{"error":"Session not found"}'),
                Resp(200, '{"jsonrpc":"2.0","id":1,"result":{"ok":true}}', b"x"),
            ]

        def post(self, *a, **k):
            return self.responses.pop(0)

    c = McpHttpClient("http://mcp")
    c._http = FakeHttp()
    c._session_id = "stale"
    reinit = []
    monkeypatch.setattr(c, "_initialize", lambda: reinit.append(1))
    msg = c._request({"jsonrpc": "2.0", "id": 1, "method": "tools/call"})
    assert reinit == [1]
    assert msg["result"] == {"ok": True}


def test_structured_result_envelope_is_unwrapped():
    from fd_paper_trading.marketdata.mcp_client import McpHttpClient

    class Resp:
        status_code = 200
        headers = {}
        text = ""
        content = b"x"

        def json(self):
            return {"jsonrpc": "2.0", "id": 1,
                    "result": {"structuredContent": {"result": {"code": "AAPL"}}}}

    class Http:
        def post(self, *a, **k):
            return Resp()

    c = McpHttpClient("http://mcp", token="t")
    c._http = Http()
    # Skip the handshake: the session id is already set.
    c._session_id = "s"
    out = c.call_tool("get_entity", {"entity_type": "stock", "code": "AAPL"})
    assert out == {"code": "AAPL"}
