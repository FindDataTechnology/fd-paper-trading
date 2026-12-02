# market-data Specification

## Purpose

约束行情供给抽象：provider 接口、三种 provider 类（模拟/Polygon/fd-open-data，仅模拟与联邦视图族可由配置选中）的语义与数据缺口表达（None=gap）、概念族可配置，以及回测/实盘/撮合共用同一价格世界。

## Requirements

### Requirement: MarketDataProvider interface

The system SHALL define a `MarketDataProvider` abstraction with these operations:
`get_quote(symbol) -> Quote | None` (async), `get_instrument(symbol) -> Instrument | None`,
`search_instruments(query)`, and `get_bars(symbol, timeframe, limit)`. A `Quote` SHALL carry
`instrument_id`, `bid`, `ask`, and `ts_event`. `get_quote` returning `None` SHALL signify a
data gap (no live quote available). The provider is selected at app startup via
`MARKET_DATA_SOURCE_ID` resolved through the price-source registry (see "Provider is
swappable"); this requirement does not carry its own provider enumeration, so adding a source
does not require editing it.

#### Scenario: Quote carries bid and ask

- **WHEN** the provider returns a quote for a symbol
- **THEN** the quote has a `bid`, an `ask`, and an `instrument_id`

#### Scenario: Data gap signaled as None

- **WHEN** no quote is available for a symbol
- **THEN** `get_quote` returns `None`

### Requirement: Simulated provider (deterministic)

The `SimulatedMarketDataProvider` SHALL return a deterministic quote per symbol (derived
from a hash of the symbol) so tests are reproducible, with `bid`/`ask` straddling a base
price. The simulated provider SHALL always return a quote (no data gaps).

#### Scenario: Deterministic quote

- **WHEN** the simulated provider is asked for the same symbol twice
- **THEN** it returns identical `bid`/`ask` values, with `ask > bid`

### Requirement: Polygon provider (real previous-close)

The `PolygonMarketDataProvider` class SHALL remain in the codebase and SHALL, when
constructed directly, derive a quote from Polygon's previous-close aggregate (free tier):
the last close is the reference price, and a small spread (5 bps each side, `$0.01` floor)
is synthesized around it to produce `bid`/`ask`. Quotes SHALL be cached per symbol for a TTL
(default 300s). The provider SHALL return `None` when there is no API key, on HTTP error, on
a non-200 response (rate-limited / not entitled / unknown symbol), or when no close is
present. Instruments SHALL come from the service's own instrument value type.

Because provider selection resolves exclusively through the price-source registry's declared
`access.kind` (see "Provider is swappable"), and no registered source declares a Polygon-kind
access, this class SHALL NOT be selectable through configuration today. Its presence is
library code, not a supported deployment option; the system SHALL NOT present it as one to
operators or to the product surface.

#### Scenario: No API key returns no quote

- **WHEN** the Polygon provider is configured with an empty API key
- **THEN** `get_quote` returns `None`

#### Scenario: Synthesized spread around previous close

- **WHEN** the Polygon provider fetches a previous close of `c`
- **THEN** the returned `bid < c < ask` and `bid != ask`

#### Scenario: 配置选不到 Polygon

- **WHEN** 运维只通过 `MARKET_DATA_SOURCE_ID` 选择行情源，且注册表里没有任何源声明 Polygon 访问类型
- **THEN** 不存在任何配置组合会选中 `PolygonMarketDataProvider`
- **AND THEN** 该事实对运维可见（文档与 provider 清单不把 Polygon 列为可选项）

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

### Requirement: fd-open-data provider (real daily bars and latest-close quotes)

The `FdOpenDataMarketDataProvider` SHALL be backed by the `fd-open-data-mcp` package
imported as a library (in-process; no MCP client). `get_bars(symbol, "1d", limit)` SHALL
return real historical daily OHLCV bars loaded through a bulk range read (`read_range`) —
one upstream range call per concept, not one dispatch per date. `get_quote(symbol)` SHALL
derive a quote from the latest available daily close with a synthetic half-spread (5 bps
each side, `$0.01` floor — the same derivation as the Polygon provider), returning `None`
when no close is available (data gap). `get_instrument` SHALL keep the curated universe;
`search_instruments` SHALL resolve entities through `fd-open-data-mcp`'s entity identifiers
with fallback to the curated universe. The provider SHALL resolve the concept family it
reads from configuration. Timeframes other than `1d` are unsupported by this provider.

#### Scenario: Real daily bars served

- **WHEN** `get_bars` is called for a symbol and the fd-open-data store has that range cached or fetchable
- **THEN** it returns real historical daily bars in chronological order (not a synthesized random walk)

#### Scenario: Quote derived from latest close

- **WHEN** the latest daily close for a symbol is `c`
- **THEN** `get_quote` returns `bid < c < ask` with `bid != ask`

#### Scenario: No data is a gap

- **WHEN** the fd-open-data store has no close for a symbol
- **THEN** `get_quote` returns `None`

### Requirement: One price world for backtest, live, and manual fills

Whichever provider the startup selection resolves to (see "Provider is swappable"), that same
provider instance SHALL feed strategy backtests (historical daily bars), live strategy ticks
(latest bar), and order fills (quote). Consumers SHALL NOT mix price series across providers
within one app process.

#### Scenario: Backtest and fills share the series
- **WHEN** a strategy is backtested and its signals reference bar closes
- **THEN** manual and live orders on the same symbol fill against quotes derived from that same series' closes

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

### Requirement: Concept family is configuration, not code

The concept code, entity type, and frequency the fd-open-data provider reads SHALL be
supplied by configuration, defaulting to a family that is live in the catalog. The
provider SHALL resolve exactly one concept per family and SHALL treat a deprecated concept
as absent, reporting a data gap rather than an error.

#### Scenario: Family selected by configuration

- **WHEN** the provider is configured with a live concept family
- **THEN** it reads that family's concept without code changes

#### Scenario: Deprecated concept is a gap, not a crash

- **WHEN** the configured concept is deprecated in the catalog
- **THEN** the provider yields no data for that symbol and does not raise

#### Scenario: One concept resolved per family

- **WHEN** several concepts match the configured family (for example across sources)
- **THEN** the provider deterministically selects one and reads only from it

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
