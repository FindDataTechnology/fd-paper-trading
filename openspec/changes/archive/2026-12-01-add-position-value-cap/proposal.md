# Proposal

## Why

Group quotas exist for order count, symbol allowlist, active strategies, universe size, and
subscriptions — but nothing bounds how large a single position may grow. A paper user (or an
unattended strategy run) can drive one symbol to an arbitrarily large share of the account, which
is the most common risk-control need and the one a group admin would reach for first.

## What Changes

- New per-group config key `max_position_value` (default `None` = unlimited; opt-in, so no existing
  behavior changes).
- On a BUY, `place_order` computes the resulting position's notional at the current ask
  (`(current_qty + order_qty) × ask`) and rejects with `position_cap_exceeded` when it exceeds the
  group's cap. SELLs are never capped (they reduce exposure).

## Impact

- `persistence/models.py` (`DEFAULT_GROUP_CONFIG`), `execution/service.py`
  (`_check_position_cap`, called from `place_order`).
- `api/routes/groups.py` already preserves unknown config keys, so no route change is needed to set
  it; only the fallback default is added.
- Tests: `tests/test_group_limits.py` (cap blocks an oversized buy; unlimited default and sells are
  unaffected).
- No schema/migration change: the key lives in the existing `user_groups.config` JSONB.
