"""Nautilus market-data client fed by the service's own providers.

Only used by the opt-in ``[live]`` runtime: paper-on-real-venue in this service
does **not** need it (that path reads real quotes through the paper fill
engine). This client exists so a Nautilus ``TradingNode`` can subscribe to the
same instrument universe and receive bars published from the deployment's
providers, which keeps one data plane regardless of which runner executes.

API verified against nautilus_trader 1.231.0 (2026-12-02): the factory is a
``LiveDataClientFactory`` whose ``create(loop, name, config, msgbus, cache,
clock)`` returns a ``LiveMarketDataClient``; bars are published with
``_handle_data(bar)``.

Everything Nautilus-shaped is imported lazily inside ``make_data_client`` so
the base install never touches the framework.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence


def make_data_client(
    provider: Any,
    symbols: Sequence[str],
    *,
    interval_seconds: float = 60.0,
) -> tuple[Callable[[], Any], Any]:
    """Return ``(factory_class, LiveDataClientConfig)`` for a ``TradingNode``.

    The factory builds a ``LiveMarketDataClient`` that polls
    ``provider.get_bars(symbol, "1d", 2)`` and publishes the newest bar. A
    provider failure is logged and the subscription stays alive — a missing bar
    is a gap, never a fabricated tick.
    """
    from nautilus_trader.common.providers import InstrumentProvider
    from nautilus_trader.live.config import LiveDataClientConfig
    from nautilus_trader.live.data_client import LiveMarketDataClient
    from nautilus_trader.live.factories import LiveDataClientFactory

    class FdLiveDataClient(LiveMarketDataClient):
        def __init__(self, loop, client_id, venue, msgbus, cache, clock,
                     instrument_provider, config=None):
            super().__init__(
                loop=loop, client_id=client_id, venue=venue, msgbus=msgbus,
                cache=cache, clock=clock, instrument_provider=instrument_provider,
                config=config,
            )
            self._fd_provider = provider
            self._fd_symbols = tuple(symbols)
            self._fd_task = None

        async def _connect(self) -> None:
            import asyncio

            self._fd_task = asyncio.ensure_future(self._fd_poll())

        async def _disconnect(self) -> None:
            if self._fd_task is not None:
                self._fd_task.cancel()
                self._fd_task = None

        async def _subscribe(self, command) -> None:
            await self._fd_publish()

        async def _unsubscribe(self, command) -> None:
            return None

        async def _fd_poll(self) -> None:
            import asyncio

            while True:
                await self._fd_publish()
                await asyncio.sleep(interval_seconds)

        async def _fd_publish(self) -> None:
            from nautilus_trader.model import Bar as NautilusBar
            from nautilus_trader.model import BarSpecification, BarType, InstrumentId
            from nautilus_trader.model import Price, Quantity
            from nautilus_trader.model.enums import (
                AggregationSource, BarAggregation, PriceType,
            )

            for symbol in self._fd_symbols:
                try:
                    bars = await self._fd_provider.get_bars(symbol, "1d", 2)
                except Exception as exc:  # noqa: BLE001 - a gap, not a crash
                    self._log.error(f"fd provider bar fetch failed for {symbol}: {exc}")
                    continue
                if not bars:
                    continue
                bar = bars[-1]
                try:
                    bar_type = BarType(
                        InstrumentId.from_str(f"{symbol.upper()}.{self.venue}"),
                        BarSpecification(1, BarAggregation.DAY, PriceType.LAST),
                        AggregationSource.EXTERNAL,
                    )
                    ts_ns = int(bar.ts) * 1_000_000_000
                    # One bar per daily close: publishing it again on the next
                    # poll is harmless (same ts) and keeps the feed stateless.
                    self._handle_data(NautilusBar(
                        bar_type=bar_type,
                        open=Price.from_str(str(bar.open)),
                        high=Price.from_str(str(bar.high)),
                        low=Price.from_str(str(bar.low)),
                        close=Price.from_str(str(bar.close)),
                        volume=Quantity.from_str(str(bar.volume)),
                        ts_event=ts_ns, ts_init=ts_ns,
                    ))
                except Exception as exc:  # noqa: BLE001
                    self._log.error(f"fd bar publish failed for {symbol}: {exc}")

    class FdLiveDataClientFactory(LiveDataClientFactory):
        @staticmethod
        def create(loop, name, config, msgbus, cache, clock):
            from nautilus_trader.model import ClientId, Venue

            return FdLiveDataClient(
                loop=loop, client_id=ClientId(name), venue=Venue(name),
                msgbus=msgbus, cache=cache, clock=clock,
                instrument_provider=InstrumentProvider(config.instrument_provider),
                config=config,
            )

    return FdLiveDataClientFactory, LiveDataClientConfig()
