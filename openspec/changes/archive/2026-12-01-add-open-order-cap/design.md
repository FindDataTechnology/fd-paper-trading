# Design

## D1 — Count non-terminal orders before placing

`list_active_for_account` already returns the account's non-terminal orders (PENDING/SUBMITTED/
OPEN/PARTIALLY_FILLED). If that count is already `>= cap`, the new order is rejected before it is
created. This caps the resting book without a new query and reuses ownership scoping.

## D2 — Immediate fills don't count

A market order that fills synchronously is never left non-terminal, so it does not raise the count
seen by the next placement. The cap therefore constrains resting orders (the runaway case) rather
than every order (the daily cap's job).

## D3 — Amend interaction

A `PATCH /orders/{id}` cancels the old order and flushes the status before `place_order` runs, so
the replacement re-counts the book without the old (now CANCELLED) order — an amend at the cap does
not spuriously reject.

## D4 — Opt-in

Default `None` = no cap; `_enforce_group_limits` skips the check, so existing groups are unchanged.
