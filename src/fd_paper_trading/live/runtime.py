"""Nautilus live-runtime adapter (real venues / paper-on-real-venue).

Paper-on-real-venue does NOT need this module: it is the existing paper engine
reading real quotes (provenance ``paper_on_real_market``). This adapter is for
the Nautilus twin and real exchange connectivity, where its adapters own venue
protocols. The import is lazy so the base install stays free of the framework.

API verified against nautilus_trader 1.231.0 (2026-12-02): the runtime is
``TradingNode(TradingNodeConfig(...))`` with ``Environment.LIVE`` for a real
venue and ``Environment.SANDBOX`` plus ``SandboxLiveExecClientFactory`` for
paper-on-real-venue. There is no ``LiveNode`` in this version.
"""

from __future__ import annotations

import importlib.util
from typing import Any, Sequence


class LiveRuntimeUnavailable(RuntimeError):
    pass


class NautilusLiveRuntime:
    def __init__(self, trader_id: str = "FD-PAPER-001", node_name: str = "fd-paper") -> None:
        self.trader_id = trader_id
        self.node_name = node_name

    @staticmethod
    def available() -> bool:
        return importlib.util.find_spec("nautilus_trader") is not None

    def _require(self) -> None:
        if not self.available():
            raise LiveRuntimeUnavailable(
                "nautilus_trader is not installed; install the `[live]` extra"
            )

    def build(
        self,
        data_clients: Sequence[tuple[str, Any, Any]],
        exec_clients: Sequence[tuple[str, Any, Any]],
    ) -> Any:
        """Build a live ``TradingNode``.

        Each tuple is ``(name, factory_class, config)``; the node instantiates
        the factory's client from the config at ``build()``.
        """
        self._require()
        from nautilus_trader.common import Environment
        from nautilus_trader.live.config import TradingNodeConfig
        from nautilus_trader.live.node import TradingNode
        from nautilus_trader.model import TraderId

        config = TradingNodeConfig(
            environment=Environment.LIVE,
            trader_id=TraderId(self.trader_id),
            data_clients={name: cfg for name, _f, cfg in data_clients},
            exec_clients={name: cfg for name, _f, cfg in exec_clients},
        )
        node = TradingNode(config)
        for name, factory, _cfg in data_clients:
            node.add_data_client_factory(name, factory)
        for name, factory, _cfg in exec_clients:
            node.add_exec_client_factory(name, factory)
        node.build()
        return node

    def build_paper_on_real_venue(
        self,
        venue: str,
        data_client_factory: Any,
        data_config: Any,
        *,
        starting_balances: Sequence[str] = ("100000 USD",),
    ) -> Any:
        """Real data client + the SANDBOX execution client; nothing leaves.

        Verified by construction against 1.231.0: the node builds a
        ``SimulatedExchange`` for the venue with the given starting balances.
        """
        self._require()
        from nautilus_trader.adapters.sandbox.config import SandboxExecutionClientConfig
        from nautilus_trader.adapters.sandbox.factory import SandboxLiveExecClientFactory
        from nautilus_trader.common import Environment
        from nautilus_trader.live.config import TradingNodeConfig
        from nautilus_trader.live.node import TradingNode
        from nautilus_trader.model import TraderId

        config = TradingNodeConfig(
            environment=Environment.SANDBOX,
            trader_id=TraderId(self.trader_id),
            data_clients={venue: data_config},
            exec_clients={
                venue: SandboxExecutionClientConfig(
                    venue=venue, starting_balances=list(starting_balances)
                )
            },
        )
        node = TradingNode(config)
        node.add_data_client_factory(venue, data_client_factory)
        node.add_exec_client_factory(venue, SandboxLiveExecClientFactory)
        node.build()
        return node
