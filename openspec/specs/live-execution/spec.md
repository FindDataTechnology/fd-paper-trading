# live-execution Specification

## Purpose

Defines the Nautilus-backed live execution runtime: how real-venue connectivity is isolated from the paper pricing path, how paper-on-real-venue differs from real trading, and the gating, reconciliation and kill-switch guarantees that make live connectivity safe to offer.

## Requirements

### Requirement: Execution runtime isolation

The live execution runtime SHALL be the only part of the system permitted to depend on a third-party trading framework. The pricing path — market data, fill calculation, backtesting, and the strategy sandbox — SHALL NOT import or invoke that framework. Disabling or uninstalling the live runtime SHALL NOT change paper trading behaviour.

#### Scenario: Pricing path has no framework

- **WHEN** the pricing-path modules are imported in an environment without the live extra
- **THEN** import succeeds with no third-party trading framework loaded

#### Scenario: Paper trading works without live runtime

- **WHEN** the live runtime is not installed
- **THEN** simulated paper orders continue to fill using the service's own calculator

### Requirement: Live runtime version is pinned

The live runtime SHALL depend on a pinned, released version of the trading framework. A pre-release version SHALL NOT be used in production without an explicit, recorded decision.

#### Scenario: Pinned stable version

- **WHEN** the live extra is installed
- **THEN** the framework resolves to the pinned stable version recorded by the project

#### Scenario: Pre-release excluded

- **WHEN** the pinned version is stable
- **THEN** installation does not resolve to a release-candidate build

### Requirement: Paper-on-real-venue mode

The system SHALL support a mode in which real market data from a live venue drives simulated execution, producing fills without routing to the exchange. This mode SHALL distinguish its fills from both synthetic paper fills and real fills in the recorded provenance.

#### Scenario: Simulated execution on live data

- **WHEN** an account is in paper-on-real-venue mode
- **THEN** orders fill against live venue data using simulated execution
- **AND THEN** no order is sent to the exchange

#### Scenario: Provenance distinguishes the mode

- **WHEN** a fill is recorded in paper-on-real-venue mode
- **THEN** its provenance identifies the mode as simulated execution on live data

### Requirement: Real-venue execution is gated and off by default

Routing orders to a real venue SHALL require per-account, explicit enablement and configured credentials. Live execution SHALL default to disabled for every account, SHALL start against a venue testnet until an operator enables production, and SHALL reject live orders when the gate, credentials or testnet/production setting is absent or invalid.

#### Scenario: Live disabled by default

- **WHEN** an account has not been explicitly enabled for live execution
- **THEN** every order for that account is handled as paper, regardless of instrument

#### Scenario: Missing credentials reject live orders

- **WHEN** an account is enabled for live execution but its venue credentials are missing or invalid
- **THEN** live orders are rejected with an explicit error and no order is sent

#### Scenario: Testnet precedes production

- **WHEN** live execution is first enabled for a venue
- **THEN** it operates against the venue's testnet until production is separately enabled

### Requirement: Credentials are per-account secrets

Venue credentials SHALL be stored as per-account secrets, SHALL be used only by the live runtime, and SHALL NOT appear in API responses, logs, error messages, or recorded order/fill provenance.

#### Scenario: Credentials never echoed

- **WHEN** an account's live credentials are configured
- **THEN** no API response, log line or fill record contains the credential value

#### Scenario: Credentials are scoped

- **WHEN** the live runtime opens a venue connection
- **THEN** it uses the credentials of the account that owns the connection, not a service-wide credential

### Requirement: Reconciliation and kill-switch

On starting a live connection the system SHALL reconcile its recorded positions and open orders against the venue and SHALL surface any mismatch before accepting new orders. The system SHALL provide a kill-switch that halts new live orders and cancels resting live orders for an account or globally.

#### Scenario: Mismatch blocks new orders

- **WHEN** reconciliation finds a position or open-order mismatch
- **THEN** the account's live trading is held and the mismatch is reported

#### Scenario: Kill-switch halts live trading

- **WHEN** the kill-switch is engaged for an account
- **THEN** no new live order is accepted and resting live orders are cancelled
- **AND THEN** paper trading for the account is unaffected

### Requirement: Live order idempotency and attribution

Each live order SHALL carry a client-generated identity that is stable across retries, and every fill SHALL be attributable to the originating account and, where applicable, the strategy run that produced it.

#### Scenario: Retry does not double-submit

- **WHEN** a live order submission is retried after an ambiguous failure
- **THEN** the venue receives at most one order for that identity

#### Scenario: Fill attributes to its origin

- **WHEN** a live fill is recorded
- **THEN** it names the owning account and, if strategy-driven, the strategy run
