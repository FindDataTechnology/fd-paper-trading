"""US-equity daily provider over the deployed federated view.

Change `multi-asset-trading` task 4.6. The rows already exist in the deployed
data plane: US tickers under ``source_used='polygon'`` in
``semantic_observations_all`` (verified 2026-12-01: AAPL 499 daily
OHLC+vwap from 2024-08-19). This provider reads them with the same SELECT-only
reader the A-share provider uses; it does not call an exchange API and it never
synthesizes a price.

Daily only, one pinned source per instance — the same "one series, one source"
rule as the A-share provider.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from .astock import _AsyncpgReader, _date_str, _date_to_ts, _to_decimal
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

_SYMBOL_RE = re.compile(r"^(?P<code>[A-Z]{1,5})$", re.I)

_CONCEPT_SPECS: tuple[tuple[str, str], ...] = (
    ("price.open", "open"),
    ("price.high", "high"),
    ("price.low", "low"),
    ("price.close", "close"),
    ("price.volume", "volume"),
    ("trading_volume", "volume"),
)


def normalize_us_symbol(symbol: str) -> str | None:
    m = _SYMBOL_RE.match((symbol or "").strip())
    return m.group("code").upper() if m else None


class UsEquityMarketDataProvider(MarketDataProvider):
    """Real US-equity daily bars + close-derived quotes from the federated view."""

    supported_timeframes: tuple[str, ...] = ("1d",)

    def __init__(self, dsn: str = "", fetcher=None, source: str = "polygon"):
        if not source:
            raise ValueError("US provider requires an explicit pinned source")
        if fetcher is None:
            if not dsn:
                raise ValueError(
                    "US provider needs a read-only DSN (ASTOCK_DSN); "
                    "no implicit fallback to another provider"
                )
            fetcher = _AsyncpgReader(dsn)
        self._fetch = fetcher
        self._source = source
        self._concepts: dict[str, int] | None = None

    # ---- public interface ----

    def get_instrument(self, symbol: str) -> Instrument | None:
        code = normalize_us_symbol(symbol)
        if code is None:
            return None
        return Instrument(
            symbol=code,
            symbol_id=f"{code}.XNAS",
            venue="XNAS",
            asset_class=AssetClass.US_EQUITY,
            name=code,
            quote_currency="USD",
            trading_calendar=TradingCalendar.EXCHANGE_SESSIONS,
            settlement_rule=SettlementRule.T1,
            price_tick=Decimal("0.01"),
            size_increment=Decimal("1"),
        )

    async def get_quote(self, symbol: str) -> Quote | None:
        code = normalize_us_symbol(symbol)
        if code is None:
            return None
        end = date.today()
        start = end - timedelta(days=_QUOTE_LOOKBACK_DAYS)
        rows = await self._query_bars(code, start.isoformat(), end.isoformat())
        if not rows:
            return None
        last_date, bar = rows[-1]
        close = bar.close
        if close is None or close <= 0:
            return None
        half = (close * _HALF_SPREAD_BPS).quantize(_PRICE_Q)
        if half < _MIN_HALF_SPREAD:
            half = _MIN_HALF_SPREAD
        return Quote(
            instrument_id=f"{code}.XNAS",
            bid=(close - half).quantize(_PRICE_Q),
            ask=(close + half).quantize(_PRICE_Q),
            ts_event=_date_to_ts(last_date),
        )

    async def get_bars(self, symbol: str, timeframe: str, limit: int) -> list[Bar]:
        if timeframe != "1d":
            raise ValueError(
                f"US provider supports daily bars only, got {timeframe!r}"
            )
        code = normalize_us_symbol(symbol)
        if code is None:
            return []
        limit = min(max(1, limit), _MAX_WINDOW_DAYS)
        end = date.today()
        start = end - timedelta(days=limit)
        rows = await self._query_bars(code, start.isoformat(), end.isoformat())
        return [bar for _, bar in rows][-limit:]

    async def search_instruments(self, q: str) -> list[InstrumentSearchResult]:
        needle = (q or "").strip()
        if not needle:
            return []
        rows = await self._fetch(
            "select code, name_en from entities "
            "where entity_type = 'stock' and code ~ '^[A-Z]{1,5}$' "
            "and (code ilike $1 or name_en ilike $1) order by code limit 20",
            f"%{needle}%",
        )
        return [
            InstrumentSearchResult(
                symbol=r["code"],
                name=r.get("name_en") or r["code"],
                venue="XNAS",
                asset_class=AssetClass.US_EQUITY.value,
                quote_currency="USD",
            )
            for r in rows
        ]

    # ---- internals ----

    async def _concept_ids(self) -> dict[str, int]:
        if self._concepts is not None:
            return self._concepts
        rows = await self._fetch(
            "select id, code, verified from concepts "
            "where entity_type = 'stock' and frequency = 'daily' "
            "and code = any($1::text[]) "
            "order by verified desc nulls last, id asc",
            [code for code, _ in _CONCEPT_SPECS],
        )
        ids: dict[str, int] = {}
        for r in rows:
            for code, name in _CONCEPT_SPECS:
                if r["code"] == code and name not in ids:
                    ids[name] = int(r["id"])
        self._concepts = ids
        return ids

    async def _query_bars(
        self, code: str, start_s: str, end_s: str
    ) -> list[tuple[str, Bar]]:
        concepts = await self._concept_ids()
        if "close" not in concepts:
            return []
        entity = await self._fetch(
            "select id from entities where entity_type='stock' and code=$1 "
            "order by id asc limit 1",
            code,
        )
        if not entity:
            return []
        eid = int(entity[0]["id"])
        close_id = concepts["close"]
        open_id = concepts.get("open", close_id)
        high_id = concepts.get("high", close_id)
        low_id = concepts.get("low", close_id)
        vol_id = concepts.get("volume")
        ids = [open_id, high_id, low_id, close_id] + ([vol_id] if vol_id else [])
        rows = await self._fetch(
            "select date, "
            "max(case when concept_id = $1 then value end) as open, "
            "max(case when concept_id = $2 then value end) as high, "
            "max(case when concept_id = $3 then value end) as low, "
            "max(case when concept_id = $4 then value end) as close, "
            "max(case when concept_id = $5 then value end) as volume "
            "from semantic_observations_all "
            "where entity_id = $6 and concept_id = any($7::bigint[]) "
            "and granularity = 'day' and source_used = $8 "
            "and date >= $9 and date <= $10 "
            "group by date order by date asc",
            open_id, high_id, low_id, close_id, vol_id or -1,
            eid, ids, self._source, start_s, end_s,
        )
        out: list[tuple[str, Bar]] = []
        for r in rows:
            o = _to_decimal(r.get("open"))
            h = _to_decimal(r.get("high"))
            low = _to_decimal(r.get("low"))
            c = _to_decimal(r.get("close"))
            if None in (o, h, low, c):
                continue
            d = _date_str(r.get("date"))
            out.append(
                (
                    d,
                    Bar(
                        ts=_date_to_ts(d),
                        open=o, high=h, low=low, close=c,
                        volume=_to_decimal(r.get("volume")) or Decimal("0"),
                    ),
                )
            )
        return out
