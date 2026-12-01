"""Startup reconciliation and the held-on-mismatch gate for live accounts.

A live account's local ledger is only trustworthy while it matches the venue.
Reconciliation compares the two snapshots; any disagreement *holds* live
routing (``assert_live_allowed`` refuses with ``live_held``) until a later
reconciliation comes back clean. It never "fixes" the ledger by guessing.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping


@dataclass(frozen=True)
class ReconciliationReport:
    ok: bool
    mismatches: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "mismatches": list(self.mismatches)}


def _dec(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)


def compare_positions(
    local: Mapping[str, Any], venue: Mapping[str, Any]
) -> ReconciliationReport:
    """Compare position quantities symbol by symbol, in both directions."""
    problems: list[str] = []
    for symbol in sorted(set(local) | set(venue)):
        ours, theirs = _dec(local.get(symbol, 0)), _dec(venue.get(symbol, 0))
        if ours != theirs:
            problems.append(f"position {symbol}: local {ours} venue {theirs}")
    return ReconciliationReport(ok=not problems, mismatches=tuple(problems))


def apply(account, report: ReconciliationReport) -> None:
    block = dict(getattr(account, "live_execution", None) or {})
    if report.ok:
        block.pop("held", None)
        block.pop("held_reason", None)
    else:
        block["held"] = "reconciliation_mismatch"
        block["held_reason"] = "; ".join(report.mismatches)
    account.live_execution = block


async def reconcile_account(
    account, local_positions: Mapping[str, Any], snapshot
) -> ReconciliationReport:
    """Run one reconciliation against a venue snapshot provider.

    ``local_positions`` is ``{instrument_id: quantity}`` from the account's
    ledger; ``snapshot(account)`` returns the same shape from the venue. A
    provider that cannot answer is a mismatch with a reason — "could not ask"
    must never read as "matches".
    """
    try:
        venue = await snapshot(account)
    except Exception as exc:  # noqa: BLE001 - an unanswered snapshot holds live
        report = ReconciliationReport(
            ok=False, mismatches=(f"venue snapshot unavailable: {exc}",)
        )
        apply(account, report)
        return report
    if venue is None:
        report = ReconciliationReport(ok=False, mismatches=("venue snapshot unavailable",))
        apply(account, report)
        return report
    report = compare_positions(local_positions, venue)
    apply(account, report)
    return report


async def cancel_resting_live_orders(session, account_id=None) -> int:
    """Kill-switch companion: cancel non-terminal LIVE orders.

    With ``account_id`` only that account is touched; without it every account
    (the global switch engages across the deployment). Paper orders are
    untouched — the switch is about venue-exposed risk. Returns the number of
    orders cancelled.
    """
    from sqlalchemy import update

    from ..persistence.models import ACTIVE_ORDER_STATUSES, Order, OrderStatus

    stmt = update(Order).where(
        Order.execution_mode == "live",
        Order.status.in_(ACTIVE_ORDER_STATUSES),
    )
    if account_id is not None:
        stmt = stmt.where(Order.account_id == account_id)
    result = await session.execute(stmt.values(status=OrderStatus.CANCELLED))
    return result.rowcount or 0
