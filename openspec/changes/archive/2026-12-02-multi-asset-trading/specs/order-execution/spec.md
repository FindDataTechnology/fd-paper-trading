# Spec Delta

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
a stop sell triggers when the quote's `bid` is at or below its `stop_price` and fills at the
`stop_price`; a stop buy triggers when the quote's `ask` is at or above its `stop_price` and
fills at the `stop_price`; a stop-limit order first applies the stop trigger rule, and once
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
- **THEN** the fill price is `s`, computed without touching account balances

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

## ADDED Requirements

### Requirement: Quantity is quantized to the instrument's size increment

Before any buying-power check or fill, the system SHALL quantize the order quantity to the
instrument's declared size increment. A quantity that is not a positive multiple of the
increment SHALL be rejected with a validation error naming the increment; the system SHALL
NOT round a user's quantity silently.

#### Scenario: Fractional crypto quantity is accepted

- **WHEN** a crypto instrument declares a size increment of `0.0001` and an order is placed for `0.0015`
- **THEN** the order is accepted and fills exactly `0.0015`

#### Scenario: Equity fractions are rejected

- **WHEN** a CN or US equity instrument declares a size increment of `1` and an order is placed for `10.5`
- **THEN** the order is rejected with a validation error naming the increment

#### Scenario: Derived order quantities use the same rule

- **WHEN** a strategy computes an order quantity from a notional and the instrument's price
- **THEN** the produced quantity is quantized to the increment before submission, and a residual too small for one increment produces no order

### Requirement: Fill price is quantized to the instrument's price tick

A computed fill price SHALL be quantized to the instrument's declared price tick, using the
instrument's precision, not a service-wide two-decimal default. A fill that would round a
price to zero SHALL be rejected rather than recorded at zero.

#### Scenario: Crypto tick precision is honoured

- **WHEN** an instrument declares a price tick of `0.01` and the computed fill is `123.456`
- **THEN** the recorded fill price is `123.46` (or the instrument's documented rounding), not `123.46`-style service default of `123`

#### Scenario: Zero-price fill is refused

- **WHEN** quantization of a positive fill price would yield zero at the declared tick
- **THEN** the order is rejected and no fill is recorded

### Requirement: Session-bound classes reject orders outside their calendar

For an instrument whose trading calendar is exchange sessions, an order submitted when the
market is closed SHALL be rejected with an explicit market-closed error unless the order is
a resting limit or stop accepted for the next session under the instrument's declared rule.
Crypto instruments, whose calendar is continuous, SHALL never be rejected for being outside
session.

#### Scenario: US-equity market order while closed is rejected

- **WHEN** a market order for a US-equity instrument is placed while its exchange session is closed
- **THEN** the order is rejected with a market-closed error

#### Scenario: Crypto is never market-closed

- **WHEN** a market order for a crypto instrument is placed at any hour
- **THEN** it is not rejected for being outside a session

#### Scenario: Resting order accepted for next session

- **WHEN** a limit order for a session-bound instrument is placed while closed and the instrument's rule admits after-hours resting orders
- **THEN** it rests and is evaluated when the next session opens
