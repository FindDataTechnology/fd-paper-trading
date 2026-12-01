"""Market-data provider interface."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

# Supported bar timeframes for historical OHLCV requests, mapped to their
# duration in seconds. The set is enforced by the bars endpoint.
SUPPORTED_TIMEFRAMES: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3_600,
    "1d": 86_400,
}
DEFAULT_BAR_LIMIT = 200
MAX_BAR_LIMIT = 1_000


class AssetClass(str, Enum):
    """The asset classes this service trades. Values are the public contract."""

    CN_EQUITY = "cn_equity"
    US_EQUITY = "us_equity"
    CRYPTO_SPOT = "crypto_spot"


def classify_symbol(symbol: str) -> AssetClass | None:
    """Infer the asset class from the symbol's shape.

    Shape only: consumers still resolve the instrument through reference data.
    ``600000`` / ``600000.SH`` -> CN equity; ``AAPL`` -> US equity;
    ``BTC-USD`` / ``ETH/USDT`` -> crypto spot.
    """
    s = (symbol or "").strip().upper()
    if not s:
        return None
    if "/" in s or "-" in s:
        return AssetClass.CRYPTO_SPOT
    head = s.split(".")[0]
    if head.isdigit():
        return AssetClass.CN_EQUITY
    if head.isalpha() and 1 <= len(head) <= 5:
        return AssetClass.US_EQUITY
    return None


class TradingCalendar(str, Enum):
    """Whether an instrument trades continuously or only in exchange sessions."""

    CONTINUOUS = "continuous"
    EXCHANGE_SESSIONS = "exchange_sessions"


class SettlementRule(str, Enum):
    """When a bought lot becomes sellable."""

    T0 = "T+0"
    T1 = "T+1"


@dataclass(frozen=True)
class Instrument:
    """A tradable instrument as this service understands it.

    ``symbol_id`` is the order-book identifier recorded on orders, fills and
    positions — the ``SYMBOL.VENUE`` form (e.g. ``AAPL.SIM``). ``asset_class``
    and the market attributes below are what every consumer must honour;
    they are never inferred from the symbol's shape at the consumer.
    """

    symbol: str
    symbol_id: str
    venue: str
    asset_class: AssetClass
    name: str = ""
    quote_currency: str = "USD"
    trading_calendar: TradingCalendar = TradingCalendar.EXCHANGE_SESSIONS
    settlement_rule: SettlementRule = SettlementRule.T1
    price_tick: Decimal = Decimal("0.01")
    size_increment: Decimal = Decimal("1")

    def __post_init__(self) -> None:
        if not isinstance(self.asset_class, AssetClass):
            raise ValueError(f"unknown asset class: {self.asset_class!r}")

    def __str__(self) -> str:
        return self.symbol_id


@dataclass(frozen=True)
class Quote:
    """A top-of-book quote for a symbol."""

    instrument_id: str
    bid: Decimal
    ask: Decimal
    ts_event: int = 0


@dataclass(frozen=True)
class InstrumentSearchResult:
    """A searchable instrument hit returned by ``search_instruments``."""

    symbol: str
    name: str
    venue: str
    asset_class: str = ""
    quote_currency: str = ""


@dataclass(frozen=True)
class Bar:
    """A single OHLCV bar. ``ts`` is a unix timestamp (seconds)."""

    ts: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class MarketDataProvider:
    """Abstract market-data provider.

    Implementations return the latest quote for a symbol and the service's
    own ``Instrument`` describing it. ``get_quote`` returns ``None`` when no
    live quote is available (a data gap). ``search_instruments`` and
    ``get_bars`` support the web UI's symbol search and charting.
    """

    #: Timeframes this provider can actually serve. Defaults to the full set
    #: (the simulated provider really does synthesize all of them); a provider
    #: fed by a daily-only source overrides this. The bars endpoint validates
    #: against THIS set, so a timeframe the provider cannot serve is a 4xx
    #: about the request rather than a 500 from inside the chart.
    supported_timeframes: tuple[str, ...] = tuple(SUPPORTED_TIMEFRAMES)

    async def get_quote(self, symbol: str) -> Quote | None:
        raise NotImplementedError

    def get_instrument(self, symbol: str) -> Instrument | None:
        raise NotImplementedError

    async def search_instruments(self, q: str) -> list[InstrumentSearchResult]:
        """Return instruments whose symbol or name match ``q``.

        Matching is case-insensitive containment. An empty or whitespace
        ``q`` returns an empty list (no expensive lookup).
        """
        raise NotImplementedError

    async def get_bars(
        self, symbol: str, timeframe: str, limit: int
    ) -> list[Bar]:
        """Return up to ``limit`` OHLCV bars for ``symbol``, oldest-first.

        ``timeframe`` must be one of ``SUPPORTED_TIMEFRAMES``; callers (the
        bars endpoint) validate this before calling.
        """
        raise NotImplementedError
