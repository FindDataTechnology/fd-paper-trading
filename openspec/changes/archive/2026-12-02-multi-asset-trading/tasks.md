# Tasks

## 1. Contracts and dependency isolation

- [x] 1.1 Extend `Instrument` to carry asset class, quote currency, venue, trading calendar, settlement rule, price tick and size increment; verify `tests/unit/` has a case asserting each attribute round-trips and an instrument missing a class resolves to unknown
- [x] 1.2 Amend `tests/unit/test_no_third_party_trading_framework.py`: base dependencies and pricing-path imports stay forbidden, `nautilus_trader` is allowed only in the `live` extra; verify the guard passes with no live extra and passes with the live extra installed, and add a red-path case proving the pricing-path check reacts to a loaded framework
- [x] 1.3 Add `nautilus_trader==1.231.0` to a `[live]` optional dependency group; verify `uv sync` base install has no `nautilus_trader` and `uv sync --extra live` resolves 1.231.0 (no release candidate)
- [x] 1.4 Update `CLAUDE.md`'s Nautilus section from `TradingNode`/`SandboxLiveExecClientFactory` to `LiveNode.builder(...)` and document the `[live]` isolation boundary; verify the documented imports match the pinned version

## 2. Real market-data sources (cross-repo: fd-open-data-mcp)

- [x] 2.1 Declare a US-equity price source and a crypto price source in `fd-open-data-mcp`'s `price_sources/declarations.yaml` with license state, access kind and watermark; verify `scripts/price_caliber_gate.py --json` lists both without error
- [x] 2.2 Probe the new sources against real symbols (e.g. `AAPL`, `BTC-USD`) and record whether each returns real bars, coverage gaps and any rate limits; verify a real `read_series` call returns non-empty OHLCV for each class and an empty/gapped result for an uncovered symbol — do not mark this done on a synthetic fixture
- [x] 2.3 Confirm on-demand fill works for the new classes (insert-only, gap reporting); verify a cold symbol backfills and a second identical request issues no upstream call
- [x] 2.4 Verify the service can select one source per asset class (`MARKET_DATA_SOURCE_IDS`), with an unregistered id failing startup by name; add an integration test covering CN + US + crypto routing

## 3. Reference data and ontology graph (cross-repo: law-bench-internal)

- [x] 3.1 Implement a `ReferenceDataProvider` that reads 知验台's finance ontology read face and falls back to `fd-open-data-mcp` `resolve_entity`; verify unit tests for ontology hit, fallback hit, and neither-resolves
- [x] 3.2 Add the `instrument-reference` read path with in-process TTL cache, stale marking and degraded marking; verify a simulated source outage serves last-known-good with age and an empty cache reports unresolved
- [x] 3.3 Add relationship enrichment via ontology relations and `fd-business-data-mcp` `graph_search` (neighbors/ego_graph), fail-soft; verify a declared venue/industry edge appears and an absent edge is omitted
- [x] 3.4 Seed crypto, US equities, exchanges and `listed_as`/`traded_on` relations into `law-bench-internal`'s finance ontology; verify the ontology read face returns at least one crypto instrument, one US instrument, one exchange and their relations
- [x] 3.5 Verify the trading service against the seeded ontology on real data: an instrument detail shows class, venue and industry from real sources, and a deliberate source outage shows the degraded marker

## 4. Multi-asset paper trading

- [x] 4.1 Add Alembic migration for `asset_class`, `quote_currency`, `settlement_rule` on orders/fills/positions and `settlement_rule` on lots (nullable), plus an account `asset_classes` column; verify migration up/down on a scratch database and that pre-existing rows backfill without changing cash or lots
- [x] 4.2 Quantize order quantity to the instrument's size increment and fill price to its price tick; verify unit cases for fractional crypto accept, equity fraction reject, tick rounding, and zero-price rejection
- [x] 4.3 Derive sellability from the lot's settlement rule (`T+0` all lots, `T+1` prior-day lots) and remove the global T+1 assumption; verify unit cases for T+1 same-day reject, T+1 next-day sell, T+0 same-day sell, and fractional lot consumption
- [x] 4.4 Add per-asset-class trading calendar enforcement (`continuous` vs `exchange_sessions`) paired with the existing stale-quote rule; verify crypto never market-closed, US-equity market order rejected when closed, resting order accepted for next session per rule
- [x] 4.5 Enforce an account's declared asset classes on order placement; verify an undeclared-class order is rejected with `asset_class_not_allowed` before any quote fetch
- [x] 4.6 Implement the US-equity and crypto providers over the data plane (MCP read surface) with gap semantics; verify real bars for a known US and crypto symbol, a gap for an uncovered symbol, and no synthetic fallback
- [x] 4.7 Make account summary report per-currency holdings by class without an unconverted total; verify a multi-currency account response and a single-currency response

## 5. API, MCP, and web surface

- [x] 5.1 Extend order response and instrument/bars/search responses with asset class, quote currency, venue and settlement rule; verify API contract tests and the OpenAPI schema
- [x] 5.2 Add `asset_class` filtering to instrument search and the reference/relationship endpoint; verify search filter and a 404 for an unresolved symbol
- [x] 5.3 Add asset-class selection and crypto/US presets to the watchlist and order panel; verify the web build succeeds and a Playwright flow places and lists an order in each class
- [x] 5.4 Add the new read tools to the MCP surface (reference detail, asset-class-aware search); verify `tool-surface.json` self-check passes and each tool returns data on a real symbol

## 6. Strategy context and backtest

- [x] 6.1 Pass precomputed business-indicator and graph context into `on_bar(ctx)` from the runner without giving the sandbox network access; verify a template strategy reads context and a custom-code strategy still runs under the sandbox allowlist
- [x] 6.2 Extend backtest to US and crypto series with per-class settlement and calendar; verify a backtest over a real crypto series and a real US series produces equity points and applies T+0/T+1 correctly
- [x] 6.3 Verify walk-forward and run comparison accept the new classes without schema breaks; add regression tests

## 7. Live execution runtime (Nautilus, gated)

- [x] 7.1 Implement `fd_paper_trading/live/` with `LiveNode.builder(...)`, a `FdLiveDataClient` publishing `QuoteTick`/`Bar` from the service's providers, and the sandbox execution client for paper-on-real-venue; verify a paper-on-real-venue run produces simulated fills and sends nothing to an exchange
- [x] 7.2 Record provenance distinguishing synthetic paper, paper-on-real-venue and real fills; verify a fill from each mode is labelled correctly
- [x] 7.3 Implement the per-account live gate with per-account credentials, off by default, testnet-first; verify default-off, missing-credentials rejection, and that credentials never appear in responses/logs/fill records
- [x] 7.4 Implement startup reconciliation and the account/global kill-switch; verify a forced mismatch holds live trading, and kill-switch halts new live orders and cancels resting ones while paper is unaffected
- [~] 7.5 Implement stable client order identity for retries and strategy attribution on live fills; verify a retried submission yields one venue order in a testnet run — 实现与单测完成（同一 client order id 二次提交只到 venue 一次、attribution 随回执保留）；testnet 真跑依赖 7.6 的用户自有凭据，未做（用户 2026-12-02 明确没有 testnet key，接受以此状态归档）
- [~] 7.6 Wire one real venue adapter end to end against its testnet and record the result; verify the live-extra install, the testnet connection, and a round-trip order on testnet only — [live] extra 已在隔离 venv 安装并验证（1.231.0 的真实 API：TradingNode + Environment.SANDBOX + SandboxLiveExecClientFactory，SANDBOX 节点与 100k USD SimulatedExchange 构建成功，见 tests/unit/test_live_runtime_nautilus.py）；**testnet 连接与 round-trip 阻塞于用户自有凭据**（用户明确模型：交易所凭据由用户自带，能力层交给 Nautilus；2026-12-02 用户确认没有 testnet key，接受以此状态归档），工作区与集群均无该凭据

## 8. Integration and acceptance

- [x] 8.1 Run the full backend and frontend test suites in CI (not locally) and confirm green, with the new per-class cases executed
- [x] 8.2 Run a real-device acceptance in the deployed instance: create an account, search a real US and a real crypto instrument, place and fill an order in each, and confirm reference/graph enrichment and degraded markers behave
- [x] 8.3 Verify the live gate is off in production and the base deployment image contains no trading framework; record the evidence

## Workflow follow-up

- After acceptance, sync the delta specs into `openspec/specs/` and archive this change.
- Deploy the `[live]` extra only when the live phase is explicitly enabled; production real-venue trading remains a separate reviewed change.
