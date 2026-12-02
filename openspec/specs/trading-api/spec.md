# trading-api Specification

## Purpose

约束版本化 REST API（/api/v1）：认证、账户、订单、行情、策略各端点的请求/响应契约与错误形状。

## Requirements

### Requirement: Versioned REST API under /api/v1

All trading endpoints SHALL be mounted under the `/api/v1` prefix. The service SHALL auto-serve OpenAPI docs at `/docs` and `/openapi.json`, and a `GET /health` endpoint returning `{"status": "ok"}` (unauthenticated).

#### Scenario: Health check
- **WHEN** a client calls `GET /health`
- **THEN** the system responds `200` with `{"status": "ok"}`

#### Scenario: OpenAPI is available
- **WHEN** a client calls `GET /docs` or `GET /openapi.json`
- **THEN** the system responds `200`

### Requirement: Standardized JSON error responses

Every error response SHALL use the shape `{"error": {"code": "...", "message": "...", "fields": [...]}}` (with `fields` omitted or empty when none). Request validation failures SHALL return `422` with code `validation_error` and a non-empty `fields` array (each `{"loc": [...], "message": "..."}`). Starlette `HTTPException`s SHALL be normalized to the same shape using a status-to-code map (`404 -> not_found`, `401 -> unauthorized`, `409 -> conflict`, etc.). Unknown routes SHALL return `404` with code `not_found` in the standardized shape.

#### Scenario: Validation error shape
- **WHEN** a client submits an invalid request body
- **THEN** the system responds `422` with `error.code == "validation_error"` and a non-empty `error.fields`

#### Scenario: Unknown route
- **WHEN** a client calls a non-existent `/api/v1/...` path
- **THEN** the system responds `404` with `{"error": {"code": "not_found", ...}}`

### Requirement: Authentication enforced on all endpoints

All `/api/v1` endpoints SHALL require a valid bearer credential (JWT or API token), except registration and login. Unauthenticated requests SHALL return `401` with code `unauthorized`.

#### Scenario: Protected endpoint without auth
- **WHEN** a client calls `GET /api/v1/accounts` with no `Authorization` header
- **THEN** the system responds `401` with `{"error": {"code": "unauthorized", ...}}`

### Requirement: Order placement, cancellation, and query endpoints

The API SHALL expose: `POST /api/v1/orders` (place a market, limit, stop or stop-limit order; returns `202 Accepted` with the order, including any synchronous fills); `DELETE /api/v1/orders/{id}` (cancel; `200`); `GET /api/v1/orders/{id}` (query one; `200`). The order request SHALL validate that `side` is `BUY`/`SELL`, `order_type` is `MARKET`/`LIMIT`/`STOP`/`STOP_LIMIT`, `quantity > 0`, and that `LIMIT` orders include a `limit_price > 0` (stop types require `stop_price`, and STOP_LIMIT requires `limit_price`). The order response SHALL carry the resolved instrument's asset class, quote currency, venue and settlement rule. Business rejections (unknown instrument, no quote, insufficient buying power, not cancellable) SHALL return `400` with the corresponding code; asset-class and session rejections SHALL return `400` with codes `asset_class_not_allowed` and `market_closed` respectively.

#### Scenario: Place a market order returns 202
- **WHEN** a user `POST /api/v1/orders` a valid market buy
- **THEN** the system responds `202` with the order (status `FILLED` for a market buy) and its fills

#### Scenario: Limit order without limit price rejected
- **WHEN** a user submits a `LIMIT` order with no `limit_price`
- **THEN** the system responds `422` with `{"error": {"code": "validation_error", ...}}`

#### Scenario: Query an unknown order
- **WHEN** a user `GET /api/v1/orders/{random-uuid}`
- **THEN** the system responds `404` with `{"error": {"code": "not_found", ...}}`

#### Scenario: Order echo identifies the asset class

- **WHEN** a valid crypto order is accepted
- **THEN** the response names its asset class, quote currency and settlement rule

#### Scenario: Disallowed asset class is a business rejection

- **WHEN** an account without crypto in its declared classes places a crypto order
- **THEN** the system responds `400` with `{"error": {"code": "asset_class_not_allowed", ...}}`

#### Scenario: Closed session is a business rejection

- **WHEN** a market order for a session-bound instrument is placed while its market is closed
- **THEN** the system responds `400` with `{"error": {"code": "market_closed", ...}}`

### Requirement: Account, position, and order-list endpoints

The API SHALL expose account management under `/api/v1/accounts` (list `200`, create `201`, get-summary `200`, deposit `200`, reset `200`) and reads of `GET /api/v1/accounts/{id}/positions` and `GET /api/v1/accounts/{id}/orders` (optional `?status=` filter). All SHALL be scoped to the authenticated user and return `404` (`not_found`) for resources owned by another user.

#### Scenario: Cross-account order placement denied
- **WHEN** user Bob places an order against Alice's account
- **THEN** the system responds `404` with `{"error": {"code": "not_found", ...}}`

### Requirement: Auth and API-token endpoints

The API SHALL expose `POST /api/v1/auth/register` (`201`), `POST /api/v1/auth/login` (`200`), `POST /api/v1/tokens` (`201`, plaintext returned once), `GET /api/v1/tokens` (`200`, no plaintext), and `DELETE /api/v1/tokens/{id}` (`204`). Token management SHALL require authentication and be scoped to the requesting user.

#### Scenario: Revoke token returns 204
- **WHEN** a user `DELETE /api/v1/tokens/{id}` their own token
- **THEN** the system responds `204`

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

### Requirement: Market-data and instrument endpoints are asset-class aware

`GET /api/v1/instruments/search` and `GET /api/v1/instruments/{symbol}/bars` SHALL return the asset class, quote currency and venue for each instrument, and search SHALL support filtering by asset class. The bars endpoint SHALL accept the timeframes the selected source can serve and SHALL reject an unsupported timeframe with a `4xx` that names it.

#### Scenario: Search filters by asset class

- **WHEN** a client searches with `asset_class=crypto_spot`
- **THEN** only crypto instruments are returned, each labelled with its class and venue

#### Scenario: Bars response labels its class

- **WHEN** a client requests bars for a US-equity instrument
- **THEN** the response identifies the instrument's asset class and quote currency

#### Scenario: Unsupported timeframe is a request error

- **WHEN** a client requests a timeframe the configured source cannot serve
- **THEN** the system responds with a `4xx` naming the timeframe, not a `500`

### Requirement: Reference and relationship endpoints

The API SHALL expose a read for an instrument's reference detail including its relationships (venue, issuer, industry, tracked index) when the reference sources declare them, and SHALL mark the response degraded when a source is unavailable or the reference is stale. The endpoint SHALL return `404` for a symbol no reference source resolves.

#### Scenario: Instrument detail includes relationships

- **WHEN** a client reads an instrument whose reference declares a venue and industry
- **THEN** the response includes those relationships

#### Scenario: Degraded reference is marked

- **WHEN** the reference source is unreachable and a cached reference is served
- **THEN** the response is marked degraded with the reference's as-of age

#### Scenario: Unresolved symbol is 404

- **WHEN** a client reads a symbol no reference source resolves
- **THEN** the system responds `404` with `{"error": {"code": "not_found", ...}}`
