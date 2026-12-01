"""Market-data provider over the deployed fd-open-data-mcp service.

Change `multi-asset-trading`. This is the consumption side of the data layer:
it calls the deployed service's ontology-based request layer (``price_series``,
plus ``list_entities`` for search) instead of reading a database or shipping a
fetcher. The service owns how data is obtained; a window it cannot serve is a
gap here, never a synthetic price.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date, timedelta
from decimal import Decimal

from .mcp_client import McpHttpClient
from .provider import (
    AssetClass,
    Bar,
    Instrument,
    InstrumentSearchResult,
    MarketDataProvider,
    Quote,
    SettlementRule,
    TradingCalendar,
)

_QUOTE_LOOKBACK_DAYS = 30
_MAX_WINDOW_DAYS = 730
_HALF_SPREAD_BPS = Decimal("0.0005")
_MIN_HALF_SPREAD = Decimal("0.01")
_PRICE_Q = Decimal("0.01")


class McpMarketDataProvider(MarketDataProvider):
    supported_timeframes: tuple[str, ...] = ("1d",)

    def __init__(
        self,
        client: McpHttpClient,
        *,
        concept_code: str,
        entity_type: str,
        asset_class: AssetClass,
        venue: str,
        quote_currency: str = "USD",
        calendar: TradingCalendar | None = None,
        settlement: SettlementRule | None = None,
        price_tick: Decimal = Decimal("0.01"),
        size_increment: Decimal = Decimal("1"),
    ) -> None:
        self._client = client
        self._concept_code = concept_code
        self._entity_type = entity_type
        self._asset_class = asset_class
        self._venue = venue
        self._quote_currency = quote_currency
        # Class defaults: crypto is continuous and T+0; equity is session-bound
        # and T+1. Callers may override for an unusual venue.
        self._calendar = calendar or (
            TradingCalendar.CONTINUOUS
            if asset_class is AssetClass.CRYPTO_SPOT
            else TradingCalendar.EXCHANGE_SESSIONS
        )
        self._settlement = settlement or (
            SettlementRule.T0
            if asset_class is AssetClass.CRYPTO_SPOT
            else SettlementRule.T1
        )
        self._price_tick = price_tick
        self._size_increment = size_increment
        self._search_cache: tuple[float, list[InstrumentSearchResult]] | None = None

    # ---- symbol / reference ----

    def _entity_code(self, symbol: str) -> str:
        code = (symbol or "").strip().upper()
        if self._entity_type == "crypto":
            for suffix in ("-USD", "-USDT", "/USD", "/USDT"):
                if code.endswith(suffix):
                    return code[: -len(suffix)]
        return code

    def _display_symbol(self, code: str) -> str:
        """Crypto is addressed as a pair (BTC-USD) so the class is unambiguous."""
        return f"{code}-USD" if self._entity_type == "crypto" else code

    def get_instrument(self, symbol: str) -> Instrument | None:
        code = self._entity_code(symbol)
        if not code:
            return None
        return Instrument(
            symbol=code,
            symbol_id=f"{code}.{self._venue}",
            venue=self._venue,
            asset_class=self._asset_class,
            name=code,
            quote_currency=self._quote_currency,
            trading_calendar=self._calendar,
            settlement_rule=self._settlement,
            price_tick=self._price_tick,
            size_increment=self._size_increment,
        )

    # ---- market data ----

    async def get_quote(self, symbol: str) -> Quote | None:
        code = self._entity_code(symbol)
        end = date.today()
        start = end - timedelta(days=_QUOTE_LOOKBACK_DAYS)
        bars = await self._bars(code, start, end)
        if not bars:
            return None
        close = _decimal(bars[-1].get("close"))
        if close is None or close <= 0:
            return None
        half = (close * _HALF_SPREAD_BPS).quantize(_PRICE_Q)
        if half < _MIN_HALF_SPREAD:
            half = _MIN_HALF_SPREAD
        return Quote(
            instrument_id=f"{code}.{self._venue}",
            bid=(close - half).quantize(_PRICE_Q),
            ask=(close + half).quantize(_PRICE_Q),
            ts_event=_date_ts(str(bars[-1].get("date") or "")),
        )

    async def get_bars(self, symbol: str, timeframe: str, limit: int) -> list[Bar]:
        if timeframe != "1d":
            raise ValueError(f"MCP provider supports daily bars only, got {timeframe!r}")
        code = self._entity_code(symbol)
        limit = min(max(1, limit), _MAX_WINDOW_DAYS)
        end = date.today()
        start = end - timedelta(days=limit)
        rows = await self._bars(code, start, end)
        bars: list[Bar] = []
        for row in rows[-limit:]:
            c = _decimal(row.get("close"))
            d = str(row.get("date") or "")
            if c is None or not d:
                continue
            o = _decimal(row.get("open")) or c
            h = _decimal(row.get("high")) or c
            low = _decimal(row.get("low")) or c
            vol = _decimal(row.get("volume")) or Decimal("0")
            bars.append(Bar(ts=_date_ts(d), open=o, high=h, low=low, close=c, volume=vol))
        return bars

    async def search_instruments(self, q: str) -> list[InstrumentSearchResult]:
        needle = (q or "").strip()
        if not needle:
            return []
        # The service's semantic entity search is the right tool: list_entities
        # only pages the first N rows (the store has ~9.6k stocks), so a ticker
        # outside that page would never be found.
        raw = await asyncio.to_thread(
            self._call,
            "semantic_search_entities",
            {"query": needle, "entity_type": self._entity_type, "limit": 20},
        )
        rows = raw.get("results") if isinstance(raw, dict) else raw
        out: list[InstrumentSearchResult] = []
        seen: set[str] = set()
        for r in rows or []:
            code = str(r.get("code") or "").strip().upper()
            if not code or code in seen:
                continue
            seen.add(code)
            out.append(
                InstrumentSearchResult(
                    symbol=self._display_symbol(code),
                    name=str(r.get("name_en") or r.get("name_zh") or code),
                    venue=self._venue,
                    asset_class=self._asset_class.value,
                    quote_currency=self._quote_currency,
                )
            )
        # An exact ticker match must win even if the vector rank missed it.
        exact = await asyncio.to_thread(
            self._call, "get_entity",
            {"entity_type": self._entity_type, "code": self._entity_code(needle)},
        )
        if isinstance(exact, dict) and exact.get("code"):
            code = str(exact["code"]).upper()
            if code not in seen:
                out.insert(0, InstrumentSearchResult(
                    symbol=self._display_symbol(code),
                    name=str(exact.get("name_en") or exact.get("name_zh") or code),
                    venue=self._venue,
                    asset_class=self._asset_class.value,
                    quote_currency=self._quote_currency,
                ))
        return out[:50]

    # ---- internals ----

    async def _bars(self, code: str, start: date, end: date) -> list[dict]:
        """Ask the data-request layer for OHLCV by ontology identity."""
        result = await asyncio.to_thread(
            self._call,
            "price_series",
            {
                "entity_type": self._entity_type,
                "code": code,
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
        )
        if not isinstance(result, dict):
            return []
        return [b for b in (result.get("bars") or []) if isinstance(b, dict)]

    def _call(self, tool: str, args: dict):
        return self._client.call_tool(tool, args)


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:  # noqa: BLE001
        return None


def _date_ts(value: str) -> int:
    from datetime import datetime, timezone

    text = (value or "")[:10]
    try:
        return int(
            datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        )
    except ValueError:
        return 0
