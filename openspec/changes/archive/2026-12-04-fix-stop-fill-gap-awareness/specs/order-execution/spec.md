# order-execution Specification (delta)

## MODIFIED Requirements

### Requirement: Stateless fill calculator

The system SHALL compute order fills with a stateless, pure-arithmetic fill calculator
that takes one quote and one order (and, for stop-type orders, the order's trigger state)
and returns the fill outcome, with no third-party matching engine and no per-order engine
construction. Account state (positions, balances) SHALL NOT live in the calculator; it
SHALL live in the database, so accounts are isolated by `account_id`. Because the calculator
is pure arithmetic over a handful of `Decimal` values, it runs synchronously in the caller;
the system SHALL NOT be required to offload it to a worker, and SHALL NOT pay a thread or
process hand-off for it. The calculator is the paper fill path for every asset class; the
live execution runtime (capability `live-execution`) SHALL NOT replace or alter it.

Fill semantics SHALL be: a market buy fills at the `ask`; a market sell fills at the `bid`;
a limit buy fills at the `ask` when its limit is at or above the `ask`, otherwise it rests;
a limit sell fills at the `bid` when its limit is at or below the `bid`, otherwise it rests;
a stop sell triggers when the quote's `bid` is at or below its `stop_price`, and once
triggered fills as a market sell at the reachable price (`min(stop_price, bid)`), so a gap
through the stop fills at the worse bid, never at the untradeable stop price; a stop buy
triggers when the quote's `ask` is at or above its `stop_price`, and once triggered fills at
`max(stop_price, ask)`; a stop-limit order first applies the stop trigger rule, and once
triggered follows the corresponding limit rule. The calculator SHALL NOT model queueing,
partial fills, slippage, or price movement.

#### Scenario: Calculator computes a fill price

- **WHEN** a market buy for a symbol with a current quote is placed
- **THEN** the calculator returns the fill price (the ask) without touching account balances

#### Scenario: No third-party matching engine is required

- **WHEN** a paper order is filled
- **THEN** the fill is computed in-process by the service's own calculator, with no
  third-party trading framework imported or invoked

#### Scenario: 计算器同步完成，不付线程交接成本

- **WHEN** 一次下单经过撮合
- **THEN** 成交结果是同一次调用内算出的，不跨线程、不跨进程、不等待 future

#### Scenario: Resting limit consumes no state

- **WHEN** a limit order does not cross the quote
- **THEN** the calculator reports a resting outcome with zero filled quantity and creates
  no position

#### Scenario: Stop sell triggers at the stop price

- **WHEN** a sell stop with `stop_price = s` is evaluated against a quote whose `bid ≤ s`
- **THEN** the order triggers and fills as a market sell at the reachable price — the bid
  (equivalently `min(s, bid)`) — never above the bid, computed without touching account
  balances

#### Scenario: Gapped stop fills at the reachable price, not the wish price

- **WHEN** a sell stop with `stop_price = 100` is evaluated against a quote whose `bid = 90`
- **THEN** the fill price is 90, not 100

#### Scenario: Stop not yet triggered stays resting

- **WHEN** a sell stop with `stop_price = s` is evaluated against a quote whose `bid > s`
- **THEN** the calculator reports a not-triggered outcome with zero filled quantity

#### Scenario: Stop-limit falls back to the limit rule after trigger

- **WHEN** a sell stop-limit with `stop_price = s` and `limit_price = l ≤ s` is evaluated
  against a quote whose `bid ≤ s`
- **THEN** the trigger condition is met and the subsequent fill follows the sell-limit rule
  against the same quote (fills at `bid` when `bid ≤ l`, otherwise rests as triggered-limit)

#### Scenario: Live runtime does not change paper fills

- **WHEN** the live runtime is installed but an account is not enabled for live execution
- **THEN** its orders fill through this calculator with the same semantics as before

### Requirement: Stop orders rest, trigger, and cancel like other orders

The service SHALL accept `STOP` and `STOP_LIMIT` orders with a required `stop_price`
(and `limit_price` for STOP_LIMIT). An untriggered stop order SHALL rest with status
`OPEN`, create no position, and hold no cash. Trigger evaluation SHALL happen when a new
quote for the symbol arrives (live tick, manual fill attempt, run tick, or a periodic
sweep); on trigger, the order fills as a market order at the reachable price (sell: `bid`,
buy: `ask`) and SHALL be recorded as `TRIGGERED` (STOP, then FILLED in the same step) or
`OPEN` (STOP_LIMIT resting as a triggered limit). The trigger moment SHALL be recorded only
when the quote actually crosses the stop price (buy: `ask >= stop_price`; sell:
`bid <= stop_price`) — never inferred from a resting status, because "resting" and
"triggered but resting" are different states that share one status value; a stop whose
trigger condition never held SHALL NOT fill at any number of evaluations. Untriggered stop
orders SHALL be cancellable via the existing cancellation path. Validation SHALL reject a
stop order whose `stop_price`/`limit_price` combination cannot trigger sensibly (a sell
stop-limit with `limit_price > stop_price` is rejected).

#### Scenario: Sell stop triggers on a new quote

- **WHEN** an account holds a position and a resting sell stop, and the latest close drops
  to or below the stop price
- **THEN** the next quote arrival triggers the order, which fills at the bid (the reachable
  price, which a gap may put below the stop) with an immutable `Fill` row, and the position
  decreases

#### Scenario: An untouched stop never fills

- **WHEN** a resting sell stop's stop price is below every quote seen since it was placed
- **THEN** no evaluation of that account's stops fills it, and its trigger moment is not recorded, however many times it is evaluated

#### Scenario: Trigger state agrees with the fill decision

- **WHEN** a stop order is evaluated against a quote
- **THEN** the order's recorded trigger moment is set if and only if the quote crossed its stop price (or the stop had already triggered), so a `STOP_LIMIT` resting as a triggered limit keeps that state on later evaluations

#### Scenario: Untriggered stop is cancellable

- **WHEN** a resting stop order is cancelled before its trigger
- **THEN** it becomes `CANCELLED`, no fill is recorded, and no position changed

#### Scenario: Nonsensical stop-limit combination is rejected

- **WHEN** a sell stop-limit is submitted with `limit_price > stop_price`
- **THEN** the order is rejected with a validation error naming the fields
