"""Strategy core: spec models, indicators, evaluation contract, templates.

Heavy modules are resolved on first use: the custom-code sandbox subprocess
imports this package (through ``-m fd_paper_trading.strategy.sandbox_worker``)
on every per-bar spawn, and the backtester/compute-plane chain pulls in pydantic
+ httpx (measured 5.4 s of the worker's import in the serving image; the earlier
eager SQLAlchemy path was 11-15 s and tripped the wall clock outright). Use the
module paths directly (``from fd_paper_trading.strategy.backtester import
replay``) or the names below (resolved via ``__getattr__``).
"""

from .costs import CostModel, CostTotals
from .ctx import Signal, StrategyContext
from .codegen import CodeValidationError, validate_source, validate_source_strict
from .templates import (
    CATALOG,
    TemplateValidationError,
    list_templates,
    make_evaluator,
    validate_template_params,
)

_LAZY = {
    "CodeSpec": ".spec",
    "Rebalance": ".spec",
    "SpecValidationError": ".spec",
    "StrategySpec": ".spec",
    "TemplateSpec": ".spec",
    "WeightSpec": ".spec",
    "spec_summary": ".spec",
    "validate_spec": ".spec",
    "PaperRunSupervisor": ".runner",
    "BacktestResult": ".backtester",
    "BarEvaluator": ".backtester",
    "EvaluationError": ".backtester",
    "build_evaluator": ".backtester",
    "compute_stats": ".backtester",
    "replay": ".backtester",
    "ComputePlaneUnavailable": ".compute_plane",
    "extended_stats": ".extended_stats",
    "run_walk_forward": ".walk_forward",
    "run_walk_forward_weight": ".walk_forward",
    "expand_grid": ".walk_forward",
    "grid_size": ".walk_forward",
    "sort_matrix": ".walk_forward",
    "RebalanceSnapshot": ".weight_backtester",
    "WeightBacktestResult": ".weight_backtester",
    "build_weight_evaluator": ".weight_backtester",
    "replay_weights": ".weight_backtester",
    "TradingRules": ".trading_rules",
    "TradingRulesError": ".trading_rules",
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
    "Signal",
    "StrategyContext",
    "PaperRunSupervisor",
    "BacktestResult",
    "BarEvaluator",
    "EvaluationError",
    "build_evaluator",
    "compute_stats",
    "replay",
    "CodeSpec",
    "Rebalance",
    "SpecValidationError",
    "StrategySpec",
    "TemplateSpec",
    "WeightSpec",
    "spec_summary",
    "validate_spec",
    "RebalanceSnapshot",
    "WeightBacktestResult",
    "build_weight_evaluator",
    "replay_weights",
    "CostModel",
    "CostTotals",
    "ComputePlaneUnavailable",
    "extended_stats",
    "run_walk_forward",
    "run_walk_forward_weight",
    "expand_grid",
    "grid_size",
    "sort_matrix",
    "CATALOG",
    "TemplateValidationError",
    "list_templates",
    "make_evaluator",
    "validate_template_params",
    "CodeValidationError",
    "validate_source",
    "validate_source_strict",
]
