# Spec Delta

## Purpose

Add order-amendment semantics to the execution layer: an amend is an atomic cancel-and-replace
that preserves symbol, side, and order type, and only applies to fully resting orders.

## ADDED Requirements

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
