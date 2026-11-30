# Design

## D1 — Why a group key, not an account column

Limits are already group-scoped and resolved through `group_config(user, key)` with a default
fallback. Adding the cap there needs no migration (`user_groups.config` is JSONB and
`api/routes/groups.py` preserves unknown keys), and the admin panel can set it immediately. An
account column would need a migration and a separate admin surface for the same effect.

## D2 — Notional at the ask, on BUY only

The exposure being capped is "how much of this symbol could the account be long". For a BUY the
worst-case fill price is the ask (market/crossing) or the limit (resting); using `quote.ask` is the
conservative mark for the projected position and matches how `_check_buying_power` prices a buy.
SELLs reduce or flip exposure and are not capped here (flipping to short is a separate concern, out
of scope).

## D3 — Opt-in, so defaults never surprise

`max_position_value` defaults to `None`, and `_check_position_cap` returns immediately when it is
`None`. An existing group with no such key behaves exactly as before; only a group that sets the
cap is constrained. This mirrors `allowed_symbols=None` = "no allowlist".

## D4 — Ordering

The check runs after `_check_buying_power` (both need the quote) and before the order row is
created, so a rejected order leaves no row — same shape as the other pre-trade gates. It reuses
`PositionRepository.get`, which the fill path already uses.
