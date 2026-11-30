# Proposal

## Why

Resting orders are write-once today. To change a resting LIMIT/STOP's price or size a user (or an
agent) must cancel and re-place it themselves, with no linkage and no guard that the original is
still open. And there is no account-level "flatten my book" action: cancelling N resting orders is
N authenticated round-trips, so an operator reacting to a quote move is slower than the market.

Both are trading-domain ergonomics with a safety edge — bulk cancel is the panic button.

## What Changes

- **Modify a resting order** — `PATCH /api/v1/orders/{id}`. Allowed only when the order is `OPEN`
  (resting) and unfilled; changing quantity/limit_price/stop_price. Implemented as
  cancel-original + place-replacement inside one transaction, so the book never holds both. The
  new order echoes `replaces_order_id` so the caller can follow the chain.
- **Bulk cancel an account's book** — `DELETE /api/v1/accounts/{account_id}/orders`. Cancels every
  non-terminal order on the account the caller owns; returns the cancelled orders. Owner-scoped:
  another user's account id yields an empty result, never a 403 (same non-confirmation stance as
  `GET /accounts/{id}/fills`).

## Impact

- `src/fd_paper_trading/api/routes/orders.py`, `api/schemas.py`, `execution/service.py` (a
  `replace_order` helper reusing `cancel_order` + `place_order`),
  `persistence/repositories.py` (`list_active_for_account`).
- No schema change, no migration. No change to existing endpoints' behavior.
- Tests: `tests/test_orders.py` (or a new `tests/test_order_modify.py`).
- Out of scope: MCP tools for these actions (follow-up); partial-fill modification (an `OPEN`
  order is by definition unfilled here).
