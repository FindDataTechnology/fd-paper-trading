# Spec Delta

## Purpose

Expose two order-management actions the API lacked: amending a resting order without losing its
identity in the book, and cancelling an account's whole resting book in one call.

## ADDED Requirements

### Requirement: Amend a resting order

The API SHALL expose `PATCH /api/v1/orders/{order_id}` that changes the `quantity`,
`limit_price`, and/or `stop_price` of a resting order without requiring the caller to cancel and
re-place it. The amendment SHALL be atomic: on success the book holds exactly the replacement
order, never both, and on any rejection the original order SHALL remain in its prior state.

#### Scenario: Amend price of a resting limit order

- **WHEN** a client PATCHes an `OPEN` limit order with a new `limit_price` (and no `quantity`)
- **THEN** the original order is `CANCELLED`, a replacement `OPEN` order exists with the new
  `limit_price` and the original `quantity`, and the response is the replacement with
  `replaces_order_id` equal to the original id

#### Scenario: Amend is refused for a non-resting order

- **WHEN** a client PATCHes an order whose status is not `OPEN` (e.g. `FILLED`, `CANCELLED`,
  `PARTIALLY_FILLED`)
- **THEN** the request fails with `409 not_modifiable` and no order state changes

#### Scenario: Amend rolls back when the replacement is rejected

- **WHEN** a replacement order would be rejected (e.g. buying power)
- **THEN** the original order is NOT cancelled and the request returns the rejection error

### Requirement: Bulk cancel an account's resting orders

The API SHALL expose `DELETE /api/v1/accounts/{account_id}/orders` that cancels every
non-terminal order on the caller's own account in one request, and SHALL return the cancelled
orders.

#### Scenario: Cancel all resting orders

- **WHEN** the owner calls the endpoint on an account with several `OPEN` orders
- **THEN** every one of them is `CANCELLED` and returned in the response

#### Scenario: Idempotent on an empty book

- **WHEN** the endpoint is called again after the book is empty
- **THEN** it returns an empty list and makes no state change

#### Scenario: Foreign account yields no confirmation

- **WHEN** a user calls the endpoint with another user's account id
- **THEN** it returns an empty list (no 403, no existence signal)
