# order-execution Specification

## Purpose

约束订单撮合语义：无状态纯 Python 撮合计算器的市价/限价成交规则、购买力检查、成交记账（持仓/现金/已实现盈亏）、逐账户隔离与策略归因。

## Requirements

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

### Requirement: Market order fills

A market order SHALL fill immediately against the current quote: a buy fills at the `ask`, a sell fills at the `bid`. The resulting order status SHALL be `FILLED` when the full quantity is filled. Each fill SHALL be recorded as an immutable `Fill` row.

#### Scenario: Market buy fills at ask
- **WHEN** a user places a market `BUY` of `10` shares
- **THEN** the order status is `FILLED`, `filled_quantity` is `10`, `avg_fill_price > 0`, and exactly one fill is recorded

#### Scenario: Market sell after a buy reduces the position
- **WHEN** a user holds `10` long and places a market `SELL` of `4`
- **THEN** the position quantity becomes `6`

### Requirement: Limit order fills and resting

A limit order whose price crosses the quote SHALL fill immediately. A limit buy SHALL fill if its price is at or above the `ask`; otherwise it SHALL rest with status `OPEN` and `filled_quantity=0` (no position created, recorded as an open order). Limit orders require a `limit_price`.

#### Scenario: Crossing limit fills immediately
- **WHEN** a user places a limit `BUY` with a price far above the ask
- **THEN** the order status is `FILLED`

#### Scenario: Non-crossing limit rests
- **WHEN** a user places a limit `BUY` at a price below the ask
- **THEN** the order status is `OPEN`, `filled_quantity` is `0`, no position is created, and the order appears under `?status=OPEN`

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

### Requirement: Unknown instrument and missing quote rejection

If the provider returns no instrument for a symbol, the system SHALL reject placement with `400` code `unknown_instrument`. If the provider returns no quote (data gap), the system SHALL reject placement with `400` code `no_quote`.

#### Scenario: Unknown instrument
- **WHEN** a user places an order for a symbol the provider does not know
- **THEN** the system responds `400` with `{"error": {"code": "unknown_instrument", ...}}`

#### Scenario: No quote available
- **WHEN** a user places a market order for a symbol with no current quote
- **THEN** the system responds `400` with `{"error": {"code": "no_quote", ...}}`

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

### Requirement: Fill ledgering (position and cash)

Each fill SHALL be applied to a signed-quantity position (positive = long, negative = short) with a weighted-average cost basis. A fill that increases a position SHALL update the average price without realizing PnL. A fill that reduces, closes, or flips a position SHALL realize PnL = `(fill_price - avg_price) * closing_quantity * direction`, accumulating into `realized_pnl`; a flip SHALL reset the average price to the fill price. Each fill SHALL debit/credit cash by `-signed_qty * fill_price` (buys decrease cash, sells increase cash) and record both a `Fill` row and a `trade` `BalanceTransaction` with the resulting `balance_after`.

#### Scenario: Opening a long position debits cash
- **WHEN** a user buys `10` at fill price `avg`
- **THEN** the position is `+10` at `avg` and `cash_balance` decreases by `10 * avg`

#### Scenario: Closing part of a position realizes no PnL drift in cash beyond price
- **WHEN** a user sells `4` of a `10`-long position
- **THEN** the position becomes `+6` and cash increases by `4 * fill_price`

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

### Requirement: Strategy order attribution

Orders SHALL carry an optional `strategy_run_id` (nullable FK to `strategy_runs`, indexed). Orders placed by a live paper run SHALL have it set; manual orders SHALL have it null. The orders API SHALL expose `strategy_run_id` in order responses and SHALL support filtering an account's orders by it, so a run's order history is queryable. Attribution SHALL NOT change any execution semantics (fills, buying-power checks, cancellation are identical for attributed and manual orders).

#### Scenario: Strategy order is attributed
- **WHEN** a live paper run places an order
- **THEN** the order record and its API response include that run's `strategy_run_id`

#### Scenario: Manual order has no attribution
- **WHEN** a user places an order directly
- **THEN** the order's `strategy_run_id` is null

#### Scenario: Filter orders by run
- **WHEN** a client requests an account's orders filtered by a `strategy_run_id`
- **THEN** exactly the orders placed by that run are returned

#### Scenario: Execution semantics unchanged
- **WHEN** two identical orders are placed, one manual and one strategy-attributed
- **THEN** both receive the same fill price and ledger treatment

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

### Requirement: Resting stops are re-evaluated without user action

The service SHALL re-evaluate resting `STOP`/`STOP_LIMIT` orders on its own, so a stop on an account that no user action touches still triggers when the price crosses. The evaluation SHALL run on a configurable cadence (`STOP_SWEEP_SECONDS`, default 60; `0` disables it) and SHALL go through the same trigger/fill path as a quote arriving from an order placement, so no fill, buying-power or staleness rule is duplicated. A sweep SHALL NOT fabricate prices: it reads the market-data provider's real quote, not the realtime stream's display wobble. A sweep SHALL NOT take over the stops of an account that has an active strategy run, because that run evaluates them itself and records the trigger in the run's event log.

#### Scenario: A manual account's stop triggers on its own

- **WHEN** an account with no strategy run holds a resting sell stop and the close falls to or below the stop price
- **THEN** a later sweep triggers it without any further request from the owner, and the resulting order event reaches the owner over `/ws`

#### Scenario: A sweep does not steal a run's stops

- **WHEN** the account holding a resting stop has an active strategy run
- **THEN** the sweep skips that account, leaving the trigger and its run-log entry to the run's own evaluation

#### Scenario: Zero disables the sweep

- **WHEN** `STOP_SWEEP_SECONDS` is `0`
- **THEN** no sweep task runs and resting stops are only evaluated when a quote arrives from another path

### Requirement: 交收规则生效后的卖出约束

卖出订单 SHALL 受持仓的**可卖数量**约束，而非持仓总量：数量不得超过可卖数量，超出时被拒绝并在错误中同时给出可卖数量与持仓总量。可卖数量由持仓批次与交收规则（`settlement-and-lots`）推出。成交记账 SHALL 应用成交成本（`trading-costs`）并记录费用明细，已实现盈亏 SHALL 按 FIFO 批次消耗计算。

持仓总量与平均成本 SHALL 继续对持仓视图（`positions` 端点）可见，但 MUST NOT 再作为卖出校验或已实现盈亏的唯一依据。

#### Scenario: 当日买入当日卖出被拒

- **WHEN** 用户在买入某标的的同一交易日提交卖出
- **THEN** 系统以 `insufficient_position` 拒绝，错误文本同时给出可卖数量 0 与持仓总量

#### Scenario: 成交扣费并记录明细

- **WHEN** 一笔卖出成交
- **THEN** `Fill` 行记录佣金与印花税，现金按其净额增加

#### Scenario: 止损对当日买入的仓位不可执行

- **WHEN** 当日买入的仓位在当日触达止损价
- **THEN** 触发被记录为交收不可执行，仓位不变，且不产生成交或平仓记录

### Requirement: Order amendment preserves instrument and side

An amendment SHALL keep the original order's `account_id`, `symbol`, `instrument_id`, `side`, and
`order_type` unchanged; only `quantity`, `limit_price`, and `stop_price` MAY change. Fields not
supplied SHALL be copied from the original order.

#### Scenario: Unspecified fields carry over

- **WHEN** a resting `LIMIT BUY` of quantity 10 is amended with only a new `limit_price`
- **THEN** the replacement is a `LIMIT BUY` of quantity 10 at the new price

#### Scenario: Instrument identity is not rewritable

- **WHEN** a client attempts to amend an order by changing its symbol or side
- **THEN** those fields are ignored/rejected and the replacement keeps the original
  symbol and side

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

### Requirement: 买入力比较要求同币种

买入力检查 SHALL 以账户现金币种与标的报价币种一致为前提进行比较。两者不一致时系统 MUST 拒绝下单
（错误码 `currency_mismatch`，文案指明账户币种与标的币种），MUST NOT 用未声明的汇率做 1:1 比较，
MUST NOT 把不同币种的现金混成单一数值后再比。这是 `asset-classes`「不得使用未声明的汇率、不得把跨
资产类现金混成无类型总额」在执行面的落地。

#### Scenario: 跨币种下单被拒

- **WHEN** 一个 USD 现金账户对 CNY 报价的 A 股下单
- **THEN** 下单被拒，错误码 `currency_mismatch`，文案含 `USD` 与 `CNY`

#### Scenario: 同币种正常

- **WHEN** 账户现金币种与标的报价币种一致
- **THEN** 买入力按既有含费口径正常判断，行为不变

#### Scenario: 暂不提供汇率换算

- **WHEN** 账户与其标的币种不同且无显式汇率来源
- **THEN** 系统拒绝而非猜测汇率；换算能力若有需另行声明汇率来源
