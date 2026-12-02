# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
