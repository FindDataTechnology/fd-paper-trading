# order-execution Specification (delta)

## MODIFIED Requirements

### Requirement: Buying-power check

For a `BUY`, the system SHALL reject the order with `400` code `insufficient_buying_power` when the
account's `cash_balance` is less than `quantity * ref_price`, where `ref_price` is the `ask` for
market and crossing-limit buys, the `limit_price` for resting limit buys, and the gap-aware upper
bound `max(stop_price, ask)` for stop buys (so the reservation is never below what the triggered
fill can cost). Sells are not subject to a cash buying-power check.

#### Scenario: Buy exceeding cash rejected
- **WHEN** a user with `1000` cash places a market `BUY` of `100000` shares
- **THEN** the system responds `400` with `{"error": {"code": "insufficient_buying_power", ...}}`

#### Scenario: Gapped stop buy is reserved at the reachable price
- **WHEN** a stop buy has `stop_price = 100`, cash covers `100 × quantity` but not `105 × quantity`,
  and the trigger quote's `ask = 105`
- **THEN** the buy is rejected with `insufficient_buying_power`, so the fill cannot drive cash negative

### Requirement: Per-account execution isolation

Orders SHALL be computed and filled independently per `account_id`. One account's order SHALL NOT
match against another account's book or affect another account's positions or cash. The simulated
`SIM` venue is shared across calculations but account state is partitioned by `account_id` in
PostgreSQL. Read-modify-write of account cash and positions — on the order-placement path, its
in-line stop evaluation, and the periodic sweep — SHALL take the account row lock and operate on
freshly read state, so a concurrent commit is never overwritten by a stale object (no lost update).

#### Scenario: Orders do not cross accounts
- **WHEN** two accounts each place orders on the same symbol
- **THEN** each account's fills, positions, and cash reflect only its own orders

#### Scenario: Concurrent fills do not lose cash updates
- **WHEN** two requests to the same account commit fills in interleaved order (one an ordinary order,
  one a stop trigger)
- **THEN** the account's `cash_balance` equals the sum of both fills' cash deltas, not just the later one

### Requirement: Order cancellation

An order in a non-terminal status (`PENDING`, `SUBMITTED`, `OPEN`, `PARTIALLY_FILLED`) SHALL be cancellable via `DELETE /api/v1/orders/{id}`, setting its status to `CANCELLED`. Cancelling a terminal order (`FILLED`, `CANCELLED`, `REJECTED`) SHALL be rejected with `400` code `not_cancellable`. Cancellation and an order amendment SHALL lock the target order row (`FOR UPDATE`), so a concurrent cancel against a stop trigger on the same order resolves to exactly one terminal state (never both a fill and a cancellation).

#### Scenario: Cancel a resting limit order
- **WHEN** a user cancels a resting (`OPEN`) limit order
- **THEN** the response is `200` with `status: CANCELLED`

#### Scenario: Cancel a filled order rejected
- **WHEN** a user cancels an already-`FILLED` order
- **THEN** the system responds `400` with `{"error": {"code": "not_cancellable", ...}}`

#### Scenario: Concurrent cancel and trigger resolve to one terminal state
- **WHEN** a cancel and a stop-trigger evaluation race on the same order
- **THEN** the order ends in exactly one of `CANCELLED` / `FILLED`, and fill and cancellation events do not both appear
