"""Stable live-order identity and strategy attribution.

A retried live submission must reach the venue **once**. The order's client
order id is the identity the venue dedupes on, so it is derived from the local
order (stable across retries and processes), never regenerated per attempt.
The submitter keeps the local order and its ``strategy_run_id`` next to that
id, which is what lets a later live fill be attributed back to the strategy run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


def client_order_id_for(order: Any) -> str:
    """The venue-side identity of a local order: client id, else derived from id."""
    existing = getattr(order, "client_order_id", None)
    if existing:
        return str(existing)
    return f"FD{order.id.hex[:24].upper()}"


@dataclass(frozen=True)
class SubmittedLiveOrder:
    client_order_id: str
    order_id: str
    strategy_run_id: str | None


class LiveOrderSubmitter:
    """Submit a live order at most once per client order id.

    ``submit(client_order_id, order, strategy_run_id)`` is the venue adapter
    call. A second ``submit`` for the same order returns the first receipt and
    issues no call — that is the retry guarantee.
    """

    def __init__(
        self,
        submit: Callable[[str, Any, str | None], None],
    ) -> None:
        self._submit = submit
        self._sent: dict[str, SubmittedLiveOrder] = {}

    def submit(self, order: Any) -> SubmittedLiveOrder:
        coid = client_order_id_for(order)
        receipt = self._sent.get(coid)
        if receipt is not None:
            return receipt
        run_id = getattr(order, "strategy_run_id", None)
        run_id = str(run_id) if run_id is not None else None
        self._submit(coid, order, run_id)
        receipt = SubmittedLiveOrder(
            client_order_id=coid, order_id=str(order.id), strategy_run_id=run_id
        )
        self._sent[coid] = receipt
        return receipt
