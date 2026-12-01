"""Simulated execution: pure-Python SIM fill calculator + Postgres ledger.

``service`` and ``stop_sweeper`` are resolved on first use (module
``__getattr__``): they pull in SQLAlchemy, and the custom-code sandbox
subprocess imports the strategy package — which reaches this package through
``execution.costs`` — on every per-bar spawn. Paying the ORM import there cost
13-15 s per bar in the serving image (2026-12-02), over the sandbox's
wall-clock timeout.
"""

from .fill_engine import FillResult, SimFillEngine

_LAZY = {
    "OrderRejected": ".service",
    "PaperExecutionService": ".service",
    "StopSweeper": ".stop_sweeper",
}


def __getattr__(name: str):
    module = _LAZY.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    value = getattr(importlib.import_module(module, __name__), name)
    globals()[name] = value  # cache
    return value


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + list(_LAZY))


__all__ = [
    "FillResult",
    "SimFillEngine",
    "OrderRejected",
    "PaperExecutionService",
    "StopSweeper",
]
