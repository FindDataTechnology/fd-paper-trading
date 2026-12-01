# Proposal

## Why

`fd-paper-trading` is a working multi-tenant paper-trading service, but its universe is one asset class (A-share / US-equity-shaped symbols on the `SIM` venue) and its market data is one price family. Two product asks are blocked by that single-class assumption: **数字货币（crypto）和美股** cannot be traded, and the trading domain cannot draw on the three real data systems the workspace already runs — `fd-open-data-mcp` (price series + entity resolution), `fd-business-data-mcp` (business indicators + entity graph), and 知验台's finance ontology/graph. At the same time, the service has no path to the **real (live) trading** that `nautilus_trader` supports; it deliberately dropped the library in 2026-10, so "which Nautilus version" is currently unanswerable.

Doing this now is worth it because the supporting data is finally in place: `fd-open-data-protocol` already declares `crypto` / `exchange` entity types and `listed_as` / `traded_on` relations, and 知验台's finance ontology holds 6,666 instruments and 6,425 relations (A-share stock/fund/index). Extending the trading domain onto real data now, while the contracts are still free, is cheaper than back-filling a synthetic universe later.

## What Changes

- **Multi-asset paper trading.** The service supports three asset classes end-to-end — CN equity, US equity, crypto spot — with per-class pricing, precision, trading calendar and settlement. Accounts remain single-currency (`USD` base); crypto and US equity are quoted in USD, and the existing A-share-in-USD simplification is documented, not silently extended.
- **Real market data through the data plane.** `market-data` gains US-equity and crypto price sources resolved through `fd-open-data-mcp`'s price-source registry and on-demand fill; the synthetic `SIM` universe stays as the dev/test fallback.
- **Reference data and graph.** A new reference-data capability resolves instrument master data and relationships from 知验台's ontology/graph and enriches with `fd-business-data-mcp` `graph_search` (issuer → industry → index → venue). Missing reference data is a visible degradation, never a fabricated instrument.
- **`nautilus_trader` is re-introduced, pinned, and isolated.** It is added at **1.231.0** (stable; 2.0.0rc is excluded from production) as an **optional `[live]` extra**, used only by a new `live/` subsystem. The pricing path (market data / fill calculator / backtester / strategy sandbox) keeps its "no third-party trading framework" guarantee. **BREAKING:** the guard test and the `market-data` / `order-execution` specs are amended to permit Nautilus *only* inside `live/`, never on the pricing path.
- **Live (real-venue) execution, gated off.** The `live/` subsystem builds the Nautilus `LiveNode` path: our data client feeds quotes/bars, `add_simulated_exec_client` provides paper-on-real-venue, and real exchange adapters (Binance / OKX / Bybit / Interactive Brokers) are wired behind a per-account, explicitly-enabled switch that starts on testnet. Default for every account is **off**. Real money is a later, separately-reviewed change.
- **Ecosystem surface.** Instrument search/listing, order entry and charts gain an asset-class dimension; strategies may read business indicators and graph context as an opt-in data context.

## Capabilities

### New Capabilities

- `asset-classes`: the multi-asset instrument model and per-class trading rules — asset class, quote currency, venue, trading calendar, settlement rule, price/size precision, and which classes an account may trade.
- `reference-data`: instrument master resolution and relationship enrichment from 知验台's ontology/graph and `fd-open-data-mcp` / `fd-business-data-mcp`; degradation semantics when a reference or graph lookup is unavailable.
- `live-execution`: the Nautilus-backed live/sandbox execution runtime — data-client bridging, paper-on-real-venue, gated real-venue adapters, reconciliation, kill-switch, and the isolation boundary that keeps Nautilus off the pricing path.

### Modified Capabilities

- `market-data`: selection and semantics of real US-equity and crypto price sources; how the provider reads through the data plane; and the revised third-party-framework restriction (pricing path only).
- `order-execution`: per-asset-class fill semantics (fractional crypto sizing, 24/7 venues, US sessions) while retaining the stateless pure-Python calculator; revised third-party-framework clause.
- `settlement-and-lots`: settlement and lot rules become per-asset-class (CN T+1 whole-share, US T+1, crypto T+0 fractional) instead of a single global A-share rule.
- `paper-accounts`: an account's tradable asset classes and quote-currency semantics.
- `trading-api`: instrument/bars/search responses carry asset class and venue; orders and positions are resolvable per asset class.

## Impact

- **Code**: `marketdata/` (new US/crypto/MCP-backed providers), `execution/` (per-class fill and lot rules), `persistence/models.py` + Alembic (instrument metadata, asset-class fields), `strategy/` (data context, backtest over crypto/US), new `live/` subsystem, `api/routes` and `web/` (asset-class surfaces), `pyproject.toml` (`[live]` extra, `nautilus_trader==1.231.0`).
- **Dependencies**: `nautilus_trader==1.231.0` in an optional `live` extra only; base install stays free of trading frameworks. Builds are wheel-based (no Rust/Cython source build unless an adapter demands it).
- **Cross-repo**: `fd-open-data-mcp` adds US-equity and crypto price-source declarations plus on-demand fill; `law-bench-internal` seeds crypto, US equities, exchanges and `listed_as` / `traded_on` relations into the finance ontology; `fd-find-data-business-mcp` supplies graph/indicator reads through its internal service token. These are external dependencies of this change, tracked as their own tasks.
- **Guard/specs**: `tests/unit/test_no_third_party_trading_framework.py` is amended (base dependencies and pricing-path imports stay forbidden; `live` extra allowed); `CLAUDE.md`'s Nautilus mental model moves from `TradingNode` to `LiveNode.builder`.
- **Security/risk**: live-venue credentials are per-account secrets; live execution is off by default, testnet-first, with a kill-switch and reconciliation. Real-money trading remains out of scope for this change.
