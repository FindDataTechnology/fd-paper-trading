# asset-classes Specification

## Purpose

Defines the multi-asset trading model: which asset classes the service trades, the per-class market rules (venue, calendar, settlement, precision) that pricing, fills and positions must honour, and how an account's tradable classes are declared.

## Requirements

### Requirement: Supported asset classes

The system SHALL support three asset classes: `cn_equity`, `us_equity`, and `crypto_spot`. Every instrument the service will accept an order for SHALL declare exactly one asset class. A symbol that cannot be resolved to a known instrument with a declared asset class SHALL be rejected before it reaches the fill calculator.

#### Scenario: Every tradable instrument has one asset class

- **WHEN** an instrument is resolved for an order
- **THEN** it carries exactly one of `cn_equity`, `us_equity`, or `crypto_spot`
- **AND THEN** an instrument with no declared class is treated as unknown and the order is rejected

#### Scenario: Unknown symbol is rejected

- **WHEN** a user places an order for a symbol the reference data cannot resolve to a declared instrument
- **THEN** the order is rejected with an unknown-instrument error
- **AND THEN** no fill, position or cash movement is created

### Requirement: Instrument market attributes

An instrument SHALL carry the attributes its class requires: quote currency, venue (an exchange code such as a MIC, or a trading-venue identifier), trading calendar (continuous 24/7 or exchange sessions), settlement rule (`T+0` or `T+1`), price tick, and size increment. These attributes SHALL be used when quantizing fills, deciding sellability, and deciding whether a market is open; they SHALL NOT be assumed from the symbol's shape.

#### Scenario: Fractional size is legal for crypto

- **WHEN** a crypto instrument declares a size increment of `0.0001`
- **THEN** an order for `0.0015` units is accepted as a legal quantity

#### Scenario: Whole units are enforced for CN equity

- **WHEN** a CN equity instrument declares a size increment of `1`
- **THEN** an order whose quantity is not a whole multiple of that increment is rejected

#### Scenario: Currency comes from the instrument

- **WHEN** a US-equity instrument declares quote currency `USD` and a CN-equity instrument declares `CNY`
- **THEN** each fill records the instrument's declared quote currency, not a service-wide default

### Requirement: Per-class trading calendar

The system SHALL treat crypto instruments as continuously tradable (24/7) and equity instruments as tradable only during their exchange's sessions. A quote or bar outside an instrument's trading calendar SHALL be treated as stale or absent according to the class's calendar, not by a single global market-hours rule.

#### Scenario: Crypto trades on a weekend

- **WHEN** an order for a crypto instrument is placed on a Saturday
- **THEN** the order is evaluated and filled normally

#### Scenario: Equity order outside session uses last available quote

- **WHEN** an order for a US-equity instrument is placed outside the exchange session and no fresh quote exists
- **THEN** the service applies its documented stale-quote rule and does not invent a price

### Requirement: Account tradable asset classes

A paper account SHALL declare the asset classes it may trade. An order for an asset class the account has not declared SHALL be rejected with an explicit error, even if the instrument is otherwise known.

#### Scenario: Undeclared asset class is rejected

- **WHEN** an account declared only `cn_equity` attempts to buy a crypto instrument
- **THEN** the order is rejected before any quote is fetched or fill computed
- **AND THEN** the error names the account's declared classes

#### Scenario: Account may declare several classes

- **WHEN** an account is created with `cn_equity`, `us_equity` and `crypto_spot`
- **THEN** orders in all three classes are accepted subject to the class rules

### Requirement: Class-aware positions and valuation

Positions SHALL be keyed by instrument and asset class, and valuation SHALL use the instrument's quote currency. The system SHALL NOT mix quantities or cash across asset classes into a single untyped total.

#### Scenario: Positions are separated by class

- **WHEN** an account holds a US-equity position and a crypto position
- **THEN** the position list reports each with its own asset class, quote currency and quantity precision

#### Scenario: Valuation does not cross-convert silently

- **WHEN** an account holds instruments quoted in more than one currency
- **THEN** the service reports each holding in its quote currency and does not apply an unstated FX rate
