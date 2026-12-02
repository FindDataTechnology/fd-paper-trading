# Spec Delta

## MODIFIED Requirements

### Requirement: Multi-account ownership

A user MAY own zero or more paper trading accounts. Each account SHALL be scoped to exactly one owning user and isolated from all other users' accounts. Each account SHALL have a unique simulated venue identifier of the form `PAPER-<12-hex>`, a currency (default `USD`), and a declared set of tradable asset classes. An order whose asset class is not in the account's declared set SHALL be rejected.

#### Scenario: A user creates multiple accounts
- **WHEN** a user creates two accounts (e.g. `acct1`, `acct2`)
- **THEN** `GET /api/v1/accounts` returns both accounts for that user only

#### Scenario: Venue is assigned on creation
- **WHEN** a user creates an account
- **THEN** the account's `venue` starts with `PAPER-`

#### Scenario: Default tradable classes
- **WHEN** an account is created without an explicit asset-class set
- **THEN** it may trade all supported classes (`cn_equity`, `us_equity`, `crypto_spot`)

#### Scenario: Undeclared class rejected
- **WHEN** an account is created with only `cn_equity` and an order for a crypto instrument is placed
- **THEN** the order is rejected naming the account's declared classes

### Requirement: Account creation with starting balance

`POST /api/v1/accounts` SHALL create an account with a `name` (default `"default"`), an optional `starting_balance` (>= 0, default `100000.0000` in the configured account currency), and an optional `asset_classes` set. The `cash_balance` SHALL equal the starting balance at creation, and an initial `deposit` `BalanceTransaction` SHALL be recorded. The response SHALL be `201` with `id`, `name`, `venue`, `currency`, `asset_classes`, `starting_balance`, `cash_balance`, and `created_at`.

#### Scenario: Default starting balance
- **WHEN** a user creates an account without a `starting_balance`
- **THEN** `cash_balance` is `100000` and `name` is `"default"`

#### Scenario: Custom starting balance
- **WHEN** a user creates an account with `starting_balance: 50000`
- **THEN** `cash_balance` is `50000`

#### Scenario: Custom asset classes are recorded
- **WHEN** a user creates an account with `asset_classes: ["cn_equity", "crypto_spot"]`
- **THEN** the response echoes that set and US-equity orders are rejected for the account

## ADDED Requirements

### Requirement: Account summary is explicit about currency and class

An account summary SHALL report its cash and positions with their quote currency, and SHALL NOT present a single cross-currency equity total when holdings span more than one quote currency unless a disclosed FX rate is applied. The summary SHALL expose positions grouped or labelled by asset class.

#### Scenario: Single-currency account reports one equity

- **WHEN** an account holds only instruments quoted in the account currency
- **THEN** its summary reports a single equity total in that currency

#### Scenario: Multi-currency account does not fake a total

- **WHEN** an account holds instruments quoted in more than one currency
- **THEN** the summary reports per-currency holdings and does not present an unconverted single total as if it were comparable

### Requirement: Existing accounts gain the multi-asset capability without data loss

Accounts created before this capability SHALL retain their cash, positions, orders and lots, and SHALL be treated as declaring all supported asset classes unless constrained later. Migration SHALL NOT reset balances or drop position lots.

#### Scenario: Pre-existing account keeps its state

- **WHEN** an account created before multi-asset support is read after migration
- **THEN** its cash and positions are unchanged and it can place orders in the newly supported classes
