# Design

## D1 — Modify = cancel + re-place, in one transaction

The SIM v1 engine has no native amend. An "amend" is therefore a cancel of the old resting order
and a placement of a new one carrying the same account/symbol/side/order_type. Both operations run
inside the request's session; the route commits once. If the replacement is rejected (e.g. buying
power), the whole transaction — including the cancel — rolls back, so a failed modify never leaves
the account with neither order.

Replacement defaults: any field not supplied is copied from the original (`quantity`,
`limit_price`, `stop_price`). A new `client_order_id` is accepted but not required; the old one is
NOT reused (it is still bound to the cancelled row under `uq_orders_account_client_order_id`).

Eligibility: only `status == OPEN`. `OPEN` means resting and unfilled; `PARTIALLY_FILLED`,
`FILLED`, `CANCELLED`, `REJECTED`, `PENDING`, `SUBMITTED` are rejected with
`409 not_modifiable` (the caller should cancel/re-place or wait). Keeping it to fully-resting
orders avoids the partial-fill size arithmetic and its edge cases.

## D2 — Response echoes the chain

`PATCH` returns the *new* order (`OrderOut`) with `replaces_order_id` set to the cancelled order's
id (a response-only field, not persisted). The old order remains queryable in `CANCELLED` state, so
history is intact; the caller follows `replaces_order_id` to tie the pair.

## D3 — Bulk cancel is owner-scoped and idempotent

`list_active_for_account(account_id, user_id)` joins ownership in SQL (like `PositionRepository`).
The route cancels each cancellable order via the existing `cancel_order` (which already refuses
terminal states), commits once, broadcasts each over `/ws`, and returns the cancelled orders. A
second call returns an empty list — the endpoint is idempotent by construction.

## D4 — Broadcast

Each order event is broadcast after commit, mirroring `place_order`. For `PATCH` the caller sees a
`CANCELLED` event for the old id and an `order` event for the new one; for bulk cancel, one
`CANCELLED` event per order.
