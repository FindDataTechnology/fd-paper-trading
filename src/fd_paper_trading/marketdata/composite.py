"""Route market data by asset class to one provider per class.

Change `multi-asset-trading`, task 2.4. One deployment can hold several real
sources (e.g. the A-share federated family and the US Polygon-sourced family);
a symbol goes to the provider that declares its class, and an unconfigured
class is a data gap — never a silent fallback to the simulated universe.
"""

from __future__ import annotations

from .provider import (
    AssetClass,
    Bar,
    Instrument,
    InstrumentSearchResult,
    MarketDataProvider,
    Quote,
    classify_symbol,
)


class CompositeMarketDataProvider(MarketDataProvider):
    def __init__(self, providers: dict[AssetClass, MarketDataProvider]) -> None:
        self._providers = dict(providers)
        timeframes: list[str] = []
        for p in self._providers.values():
            for tf in getattr(p, "supported_timeframes", ()):
                if tf not in timeframes:
                    timeframes.append(tf)
        self.supported_timeframes = tuple(timeframes) or ("1d",)

    def _route(self, symbol: str) -> MarketDataProvider | None:
        cls = classify_symbol(symbol)
        return self._providers.get(cls) if cls is not None else None

    def classes(self) -> tuple[AssetClass, ...]:
        return tuple(self._providers)

    async def get_quote(self, symbol: str) -> Quote | None:
        provider = self._route(symbol)
        return await provider.get_quote(symbol) if provider else None

    def get_instrument(self, symbol: str) -> Instrument | None:
        provider = self._route(symbol)
        if provider is None:
            return None
        instrument = provider.get_instrument(symbol)
        expected = classify_symbol(symbol)
        if instrument is not None and expected is not None and instrument.asset_class is not expected:
            # The provider and the symbol shape disagree: do not let one class
            # answer for another.
            return None
        return instrument

    async def search_instruments(self, q: str) -> list[InstrumentSearchResult]:
        out: list[InstrumentSearchResult] = []
        for provider in self._providers.values():
            out.extend(await provider.search_instruments(q))
        return out

    async def get_bars(self, symbol: str, timeframe: str, limit: int) -> list[Bar]:
        provider = self._route(symbol)
        return await provider.get_bars(symbol, timeframe, limit) if provider else []
