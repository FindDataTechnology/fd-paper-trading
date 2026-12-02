# Design

## Context

See `proposal.md - Why`. Current state that shapes the approach:

- Fills are computed by a stateless pure-Python calculator; accounts/positions live in Postgres, isolated by `account_id` (`execution/service.py`, `execution/fill_engine.py`).
- Providers are selected through `fd-open-data-mcp`'s price-source registry by `access.kind` (`marketdata/selection.py`); no US/crypto source is declared today.
- Settlement is a single global A-share T+1 rule over whole-share lots (`execution/lots.py`).
- The service deliberately has **no** third-party trading framework; a CI guard forbids it in base dependencies and on the pricing path (`tests/unit/test_no_third_party_trading_framework.py`).
- 知验台's finance ontology holds 6,666 instruments and 6,425 relations but only CN stock/fund/index; fd-open-data-protocol already defines `crypto`, `exchange`, `listed_as`, `traded_on`.
- `nautilus_trader` latest stable is `1.231.0`; `2.0.0rc10` is a pre-release. The current live-runtime API is `LiveNode.builder(...)` + `add_data_client(...)` + `add_simulated_exec_client(...)`.

## Goals / Non-Goals

**Goals:**
- One instrument model that carries asset class and market rules, consumed identically by paper fills, backtests and live runs.
- Real data for US equity and crypto through the three existing data systems, with explicit degradation instead of fabricated prices.
- A Nautilus-backed live runtime that can be installed and enabled independently, without weakening the paper path.

**Non-Goals:**
- Real-money trading by default. The live gate defaults off; production real-venue trading is a later, separately-reviewed change.
- Multi-currency cash ledger and FX conversion. Accounts stay single-currency; holdings are reported per quote currency.
- Replacing the paper fill calculator with a Nautilus matching engine. The calculator remains the paper path for every class.
- Building a full order-book matching model (queue position, partial fills) in this change.

## Decisions

### D1. Data plane: MCP read surface for US/crypto, federated view for CN

Use `fd-open-data-mcp`'s `read_series` (HTTP/MCP) for US-equity and crypto price series, and keep the existing `federated_view` provider for CN equity. The MCP read is where coverage judgment, on-demand fill, and the "insert-only, never rewrite" cache semantics live; reading the platform DB directly would bypass them and require per-source credentials.

- **Alternative**: a single in-process library path for all classes. Rejected: on-demand fill and gap reporting for new classes would have to be reimplemented.
- **Alternative**: direct exchange WebSocket in the paper service. Rejected: duplicates the data plane and puts real-time connectivity in the pricing path.

The price-source registry gains the US and crypto declarations; the service maps `asset_class → source id` from configuration. `MARKET_DATA_SOURCE_ID` remains the single-source default; a new `MARKET_DATA_SOURCE_IDS` JSON map (`{"cn_equity": "...", "us_equity": "...", "crypto_spot": "..."}`) selects per class.

### D2. Reference data: ontology is the master, entity resolution is the fallback

Instrument references come from 知验台's finance ontology read face; `fd-open-data-mcp`'s `resolve_entity` is the fallback when the ontology has no entry. The service caches references in-process with a TTL and serves the last-known-good entry marked stale when a source is unavailable.

- **Alternative**: copy `instruments.json` into the trading repo. Rejected: two copies drift, and "which one is right" becomes unanswerable.
- The ontology must be seeded with crypto, US equities, exchanges and `listed_as`/`traded_on` relations (cross-repo task). Until then, US/crypto references resolve only via fallback and are visibly degraded.

### D3. Business graph: read-only HTTP with the internal service token

Use `fd-business-data-mcp`'s `graph_search` (`neighbors`/`ego_graph`) and indicator reads for enrichment and strategy context. It is a private service, consumed over HTTP with the internal token, never vendored as a library.

- All calls are fail-soft: an unavailable business graph removes the enrichment edge, never fabricates it and never blocks order placement.

### D4. Nautilus lives in one optional, isolated extra

`nautilus_trader==1.231.0` is declared only in a `[live]` optional extra and imported only by `fd_paper_trading/live/`. The guard test is amended to check three facts: the base dependency graph has no trading framework, the pricing-path imports load none, and the `live` extra is the sole declared home. A `[live]` install must still leave the pricing path framework-free.

- **Version**: pin `1.231.0` (stable, Python 3.12–<3.15). `2.0.0rc*` is excluded from production; adopting it is a separate change.
- **API**: build on `LiveNode.builder(...)`; the `TradingNode` / `SandboxLiveExecClientFactory` model in `CLAUDE.md` is retired and the doc is updated with the change.
- **Alternative**: keep the framework out entirely and write exchange clients by hand. Rejected: the product ask is explicitly the venues Nautilus supports, and hand-rolled venue REST/WS clients are more risk, not less.

### D5. Our data plane feeds Nautilus, not Nautilus's data adapters

A thin `FdLiveDataClient` publishes `QuoteTick`/`Bar` into the Nautilus node from the service's own providers. This keeps one price world (the `market-data` requirement) and means "which venue's data" is a source-registry decision, not a second integration.

- Paper-on-real-venue registers the sandbox execution client alongside our data client.
- Real-venue adapters (Binance / OKX / Bybit / Interactive Brokers) are added behind the live gate; they do not replace the data client.

### D6. Asset-class facts are snapshotted on orders, positions and fills

Orders, fills and positions gain `asset_class`, `quote_currency` and `settlement_rule` at the time of the event. Historical records never re-interpret when reference data changes.

- **Alternative**: join live reference data at read time. Rejected: a reference reclassification would silently change the meaning of old fills.

### D7. Settlement is per instrument, stored on the lot

`PositionLot` stores its `settlement_rule` at open. `available(lots, as_of)` sums all remaining lots for `T+0` and only lots opened before today for `T+1`. CN and US equity default `T+1`; crypto spot defaults `T+0`.

- **Alternative**: keep one global setting. Rejected: it makes the crypto and CN rules mutually exclusive.

### D8. Calendar comes from the instrument and the data, not a global market-hours constant

`instrument.calendar` is `continuous` (crypto) or `exchange_sessions` (equity). Exchange sessions use configured hours; the "is it open" decision is paired with the existing quote-staleness guard rather than a hardcoded holiday table in the fill path. The source's coverage watermark remains the authority for whether a bar exists.

- **Alternative**: embed a full holiday calendar. Deferred: the data-source coverage already expresses closures; a duplicated calendar is a second truth.

### D9. Strategies receive precomputed fundamentals/graph context; sandbox never networks

The live runner fetches business indicators and graph context before evaluating a bar and passes plain data into `on_bar(ctx)`. The sandbox worker keeps its no-import, no-network posture; it only sees the data handed to it.

- **Alternative**: let custom code call MCPs. Rejected: it breaks the sandbox's isolation and determinism.

### D10. Simulated provider maps its curated universe to a class

The synthetic provider assigns `us_equity` (venue `SIM`) to its curated US tickers and recognises crypto-shaped symbols as `crypto_spot` (venue `SIM`), so local dev and tests exercise the multi-asset code paths without real sources. Existing `SIM` rows are backfilled as `us_equity`.

- **Alternative**: add a fourth `simulated` class. Rejected: it would leak a dev-only concept into the public contract.

## Risks / Trade-offs

- **[Upstream US/crypto coverage is unproven]** → P1 ships a real-data probe for each new source before any UI/workflow claims support; a source that cannot serve a symbol reports a gap, never a synthetic price.
- **[Ontology lacks US/crypto instruments]** → seed them in the same program; until then references resolve via fallback and are marked degraded. The gap is visible, not hidden.
- **[Nautilus wheel/build availability]** → wheels are the supported path; CI verifies the `[live]` extra installs on the target platform before the runtime is enabled.
- **[444 MB dependency leaks into base install]** → the guard test enforces base-install exclusion; the extra is opt-in.
- **[Single-currency accounts misstate cross-currency equity]** → the summary reports per-currency holdings and refuses an unconverted total; the limitation is documented. FX is a later change.
- **[Live credentials become a new secret surface]** → per-account secrets, never echoed; live off by default; testnet first; reconciliation and kill-switch before any production enablement.
- **[Session/calendar edge cases]** → the fill path pairs session checks with quote staleness; a stale or absent quote remains a rejection, not a guessed price.

## Migration Plan

1. Add nullable `asset_class`, `quote_currency`, `settlement_rule` columns (Alembic) to orders/fills/positions and `settlement_rule` to lots; backfill existing rows as `us_equity` / `USD` / `T+1`.
2. Ship the reference-data and provider interfaces with CN sources unchanged; enable US/crypto sources per deployment only after the source probe passes.
3. Add the `[live]` extra and the `live/` subsystem; ship with the live gate off for every account.
4. Rollback: keep new columns nullable and gate US/crypto/live by configuration; reverting the image restores prior behavior without a destructive migration.

## Open Questions

- Which real venue ships first (Binance / OKX / Bybit / Interactive Brokers) is deferred to the live phase; it depends on credential availability and testnet onboarding, not on the paper design.
- The exact upstream source for US daily bars versus the canonical store is decided by the P1 probe; the contract (gap, not synthetic) is fixed.
