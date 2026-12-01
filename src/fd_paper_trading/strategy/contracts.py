"""Evaluator contract pieces the sandbox worker can import cheaply.

The worker runs once per evaluated bar, so its import path must not drag in the
backtester (which owns pydantic spec models). ``EvaluationError`` and the
``BarEvaluator`` protocol live here; ``backtester`` re-exports them.
"""

from __future__ import annotations

from typing import Protocol

from .ctx import StrategyContext


class EvaluationError(Exception):
    """A bar evaluation failed; the run must transition to FAILED."""


class BarEvaluator(Protocol):
    """One strategy instance over one replay; holds cross-bar state."""

    async def evaluate(self, ctx: StrategyContext) -> None:
        """Run ``on_bar(ctx)`` for the bar at the end of ``ctx``'s window."""
        ...
