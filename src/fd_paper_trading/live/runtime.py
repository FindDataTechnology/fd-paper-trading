"""Nautilus live-runtime adapter (real venues only).

Paper-on-real-venue does NOT need this module: it is the existing paper engine
reading real quotes (provenance ``paper_on_real_market``). Nautilus is reserved
for real exchange connectivity, where its adapters own venue protocols. The
import is lazy so the base install stays free of the framework.
"""

from __future__ import annotations

import importlib.util
from typing import Any


class LiveRuntimeUnavailable(RuntimeError):
    pass


class NautilusLiveRuntime:
    def __init__(self, trader_id: str = "FD-PAPER-001", node_name: str = "fd-paper") -> None:
        self.trader_id = trader_id
        self.node_name = node_name

    @staticmethod
    def available() -> bool:
        return importlib.util.find_spec("nautilus_trader") is not None

    def build(self, data_clients: list[Any], exec_clients: list[Any]) -> Any:
        """Build a LiveNode with the given client factories/configs.

        Raises ``LiveRuntimeUnavailable`` when the optional ``[live]`` extra is
        not installed — the caller must never fall back to paper silently.
        """
        if not self.available():
            raise LiveRuntimeUnavailable(
                "nautilus_trader is not installed; install the `[live]` extra"
            )
        from nautilus_trader.common import Environment
        from nautilus_trader.live import LiveNode
        from nautilus_trader.model import TraderId

        builder = LiveNode.builder(
            self.node_name, TraderId(self.trader_id), Environment.LIVE
        )
        for factory, config in data_clients:
            builder = builder.add_data_client(None, factory(), config)
        for factory, config in exec_clients:
            builder = builder.add_exec_client(None, factory(), config)
        return builder.build()

    def build_paper_on_real_venue(
        self, venue: str, data_client_factory: Any, data_config: Any
    ) -> Any:
        """LiveNode over real market data with SIMULATED execution.

        Nothing leaves the process: the real data client feeds quotes/bars and
        ``add_simulated_exec_client`` fills locally, so this is the Nautilus
        twin of the service's ``paper_live`` mode.
        """
        if not self.available():
            raise LiveRuntimeUnavailable(
                "nautilus_trader is not installed; install the `[live]` extra"
            )
        from nautilus_trader.common import Environment
        from nautilus_trader.live import LiveNode
        from nautilus_trader.model import TraderId

        environment = getattr(Environment, "PAPER", Environment.LIVE)
        builder = LiveNode.builder(
            self.node_name, TraderId(self.trader_id), environment
        )
        builder = builder.add_data_client(
            venue, data_client_factory(), data_config
        )
        return builder.add_simulated_exec_client(venue).build()
