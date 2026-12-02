# Spec Delta

## MODIFIED Requirements

### Requirement: Instrument resolution

`get_instrument(symbol)` SHALL return a non-`None` instrument value for a symbol the
provider knows, and `None` for one it does not. The instrument SHALL be the service's own
value type carrying at least the symbol, a display name, the trading venue identifier, the
asset class, the quote currency, the trading calendar, the settlement rule, and the price and
quantity precision used when quantizing fills — it SHALL NOT be a type supplied by a
third-party trading framework. Consumers SHALL treat a non-`None` instrument as the
precondition for accepting an order for that symbol.

#### Scenario: Known symbol returns an instrument

- **WHEN** the provider is asked for an instrument for a supported symbol
- **THEN** it returns a non-`None` instrument carrying that symbol, a venue, and an asset class

#### Scenario: Unknown symbol returns nothing

- **WHEN** the provider is asked for an instrument for a symbol outside its universe
- **THEN** the outcome is `None` or a rejection that prevents order acceptance

#### Scenario: Instrument carries class rules

- **WHEN** the provider returns an instrument
- **THEN** it carries the quote currency, trading calendar and settlement rule its asset class requires

### Requirement: Provider is swappable

The market-data layer SHALL expose a single interface so the simulated, Polygon, fd-open-data, astock, and MCP-backed real-data providers are interchangeable, and a real-time provider (e.g. Databento NBBO) can be added later without changing consumers. Selection SHALL be via `MARKET_DATA_SOURCE_ID`, a source id registered in the price-source registry: the declared `access.kind` decides the provider class (`federated_view` → the astock/federated provider, `fd_open_data_ontology` → the fd-open-data provider, `polygon` → the Polygon provider, `mcp_read_series` → the MCP-backed real-data provider, `simulated` → the simulated provider). An unset source id SHALL select the simulated provider. An id that is not registered SHALL fail startup with the id named — never a silent fallback to another provider. The legacy selectors `MARKET_DATA_PROVIDER` / `ASTOCK_SOURCE` / `ASTOCK_CALENDAR_REFS` were removed; a run that still has them set SHALL fail startup naming them, because "I changed it" and "it never took effect" must not look the same. A single deployment MAY configure one source per asset class, each resolved through this same registry; consumers SHALL route a symbol to the source that declares its asset class.

#### Scenario: Selecting the provider at startup
- **WHEN** `MARKET_DATA_SOURCE_ID` is unset
- **THEN** the app uses `SimulatedMarketDataProvider`
- **AND WHEN** `MARKET_DATA_SOURCE_ID=astock_daily` (registered, `access.kind=federated_view`, read-only DSN configured)
- **THEN** the app uses `AstockMarketDataProvider` with `db_source=astock_daily`
- **AND WHEN** `MARKET_DATA_SOURCE_ID` names an id the registry does not carry
- **THEN** startup fails with that id named, rather than falling through to another provider
- **AND WHEN** a legacy variable (`MARKET_DATA_PROVIDER` / `ASTOCK_SOURCE` / `ASTOCK_CALENDAR_REFS`) is still present in the environment
- **THEN** startup fails naming the offending variable(s)

#### Scenario: One source per asset class

- **WHEN** the deployment configures a CN-equity source and a crypto source
- **THEN** an order for a CN-equity symbol reads the CN-equity source
- **AND THEN** an order for a crypto symbol reads the crypto source, with no cross-class path

### Requirement: No third-party trading framework at runtime

The market-data layer, the fill calculator, the backtester, and the strategy sandbox SHALL
operate without importing or requiring a third-party trading framework. A clean
installation of the service SHALL NOT pull such a framework into the dependency graph. The
live execution runtime (capability `live-execution`) is the sole exception: a trading
framework MAY be present only as an optional extra and MAY be imported only by that
runtime; it SHALL NOT become a base dependency and SHALL NOT be reachable from the pricing
path.

#### Scenario: No framework imported by the pricing path

- **WHEN** the market-data layer is imported and exercised
- **THEN** no third-party trading framework is imported

#### Scenario: Clean install omits the framework

- **WHEN** the service is installed from its base declared dependencies into an empty environment
- **THEN** no third-party trading framework is present

#### Scenario: Live extra does not leak into pricing

- **WHEN** the live extra is installed and the pricing path is imported
- **THEN** no third-party trading framework is loaded by the pricing path

## ADDED Requirements

### Requirement: Real US-equity and crypto price sources

The service SHALL be able to read real US-equity and crypto price series through the
`fd-open-data-mcp` data plane, resolved by the same price-source registry as CN equity. A
configured source SHALL be served through either the in-process library or the MCP read
surface, and the provider SHALL return only data the source actually has — a symbol or range
the source cannot supply is a data gap, never a synthesized series.

#### Scenario: US-equity bars come from the configured source

- **WHEN** a US-equity symbol is requested from a configured US-equity source
- **THEN** the returned bars are the source's real daily bars, and a source with no coverage returns a gap

#### Scenario: Crypto bars come from the configured source

- **WHEN** a crypto symbol is requested from a configured crypto source
- **THEN** the returned bars are the source's real series for that instrument

#### Scenario: Missing coverage is a gap

- **WHEN** the configured source has no observations for a symbol
- **THEN** `get_quote` returns `None` and `get_bars` returns an empty or explicitly-gapped result
- **AND THEN** no synthetic price is produced
