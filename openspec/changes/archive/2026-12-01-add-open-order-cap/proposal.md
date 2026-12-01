# Proposal

## Why

Group quotas bound daily order count, symbol allowlist, single-position value, universe size, and
subscriptions — but not how many orders may be *resting* at once. A strategy or a hand-placed
book can accumulate an unbounded number of open LIMIT/STOP orders, which is both a runaway
condition and an unintended load on stop evaluation. A group admin has no knob for it.

## What Changes

- New per-group config key `max_open_orders` (default `None` = unlimited; opt-in).
- `_enforce_group_limits` rejects a new order with `open_order_cap` when the account already holds
  `>= max_open_orders` non-terminal orders. Immediate-fill market orders don't accumulate, so they
  are effectively unaffected.

## Impact

- `persistence/models.py` (`DEFAULT_GROUP_CONFIG`), `execution/service.py` (`_enforce_group_limits`).
- Reuses the existing `OrderRepository.list_active_for_account`; no new query, no schema change.
- `api/routes/groups.py` preserves unknown keys, so the cap is settable via the existing admin
  surface; only the fallback default is added.
- Tests: `tests/test_group_limits.py`.
