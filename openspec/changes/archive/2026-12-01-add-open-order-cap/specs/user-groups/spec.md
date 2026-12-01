# Spec Delta

## ADDED Requirements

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
