# user-groups Specification

## Purpose

约束用户组限额模型：每组可配活跃策略数、回测天数、日订单数、自定义代码门与标的白名单五键，含默认组种子、注册挂组与组切换语义。

## Requirements

### Requirement: User groups with config

The system SHALL persist user groups: `user_groups(id, name unique, config JSONB, created_at)`. Recognized config keys with defaults: `max_active_strategies` (3), `max_backtest_days` (730), `max_orders_per_day` (20), `allow_custom_code` (false), `allowed_symbols` (null = all symbols), `max_subscriptions` (50, where `0` means unlimited). Every user SHALL belong to exactly one group; a migration SHALL seed a `default` group with the defaults and assign all existing users to it.

#### Scenario: Default group seeded
- **WHEN** the migration runs on an existing database
- **THEN** a `default` group exists and every pre-existing user belongs to it

#### Scenario: Missing config keys fall back to defaults
- **WHEN** a group's config omits `max_active_strategies`
- **THEN** the effective value is 3

### Requirement: Limits enforced at the API layer

Group limits SHALL be enforced at these points: starting a paper run (`max_active_strategies` concurrent runs per user), requesting a backtest (`max_backtest_days` window), strategy-run order placement (`max_orders_per_day` per run per day), strategy create/update (`allow_custom_code` gate, `allowed_symbols` allowlist when non-null), and `/ws` quote subscription (`max_subscriptions` distinct symbols per user across all of that user's connections). Enforcement SHALL produce clear errors naming the limit.

#### Scenario: Symbol allowlist enforced
- **WHEN** a user whose group has `allowed_symbols: ["AAPL"]` creates a strategy on `TSLA`
- **THEN** the system responds `400`/`403` naming the allowed symbols

#### Scenario: Backtest window enforced
- **WHEN** a user whose group allows 730 backtest days requests a 5-year window
- **THEN** the system responds `400` naming the limit

#### Scenario: Subscription cap enforced over the WebSocket
- **WHEN** a user exceeds the group's `max_subscriptions` distinct symbols
- **THEN** the server rejects the extra subscribe with an error event whose `code` is `subscription_limit` and whose message names the limit

### Requirement: Admin flag and group management API

Users SHALL have an `is_admin` flag (default false). The first admin(s) SHALL be bootstrapped via the `FD_ADMIN_EMAILS` environment variable (comma-separated emails granted `is_admin` at registration) or direct DB update. Admin-only endpoints: `GET /api/v1/groups`, `POST /api/v1/groups`, `PATCH /api/v1/groups/{id}`, `POST /api/v1/users/{id}/group`. Non-admin callers SHALL receive `403`.

#### Scenario: Env-bootstrapped admin
- **WHEN** a user registers with an email listed in `FD_ADMIN_EMAILS`
- **THEN** their account is created with `is_admin = true`

#### Scenario: Non-admin rejected from group API
- **WHEN** a non-admin user calls `POST /api/v1/groups`
- **THEN** the system responds `403`

#### Scenario: Admin reassigns a user's group
- **WHEN** an admin posts a user's id to a different group
- **THEN** subsequent limit checks for that user use the new group's config

### Requirement: Per-user configuration via one-person groups

Per-user customization SHALL be achieved by creating a one-person group and assigning the user to it; the system SHALL NOT maintain a parallel per-user override layer.

#### Scenario: Special-case one user
- **WHEN** an admin creates group `vip-alice` with raised limits and assigns user alice to it
- **THEN** alice's limit checks use `vip-alice`'s config while other users keep their groups' configs

### Requirement: A group MAY cap the notional value of a single position

A group's config SHALL support `max_position_value` (default unlimited). When set, a BUY order whose
resulting position notional at the current ask (`(current_quantity + order_quantity) × ask`)
exceeds the cap SHALL be rejected with `position_cap_exceeded`, and no order row SHALL be created.
SELL orders SHALL NOT be capped by this key.

#### Scenario: Oversized buy is rejected

- **WHEN** a user in a group with `max_position_value` set places a BUY that would push the symbol's
  position value above the cap
- **THEN** the order is rejected with `position_cap_exceeded` and no order is recorded

#### Scenario: A buy within the cap fills

- **WHEN** the resulting position value stays at or below the cap
- **THEN** the order proceeds normally

#### Scenario: Unlimited by default

- **WHEN** the group does not set `max_position_value`
- **THEN** buys of any size are allowed (subject to the other gates), unchanged from before

#### Scenario: Sells are not capped

- **WHEN** a SELL reduces the position
- **THEN** `max_position_value` does not reject it

### Requirement: A group MAY cap the number of resting orders on an account

A group's config SHALL support `max_open_orders` (default unlimited). When set, placing a new order
on an account that already holds `>= max_open_orders` non-terminal orders SHALL be rejected with
`open_order_cap`, and no order row SHALL be created.

#### Scenario: Resting book at the cap rejects a new order

- **WHEN** an account already has `max_open_orders` open orders and a new order is placed
- **THEN** it is rejected with `open_order_cap` and no order is recorded

#### Scenario: Below the cap proceeds

- **WHEN** the account holds fewer than the cap
- **THEN** the order proceeds normally

#### Scenario: Unlimited by default

- **WHEN** the group does not set `max_open_orders`
- **THEN** no open-order limit applies

#### Scenario: Amend does not double-count

- **WHEN** an order at the cap is amended (cancel + re-place)
- **THEN** the replacement is not rejected merely because the old order existed
