# web-charts Specification

## Purpose

约束 Web 端图表：TradingView lightweight-charts 的 K 线渲染、实时报价联动与时间框切换。

## Requirements

### Requirement: Historical bars endpoint
The system SHALL expose an authenticated REST endpoint `GET /api/v1/instruments/{symbol}/bars?timeframe=<tf>&limit=<n>` that returns OHLCV bars for the symbol, via a new `get_bars` method on `MarketDataProvider`.

#### Scenario: Fetch bars for a symbol
- **WHEN** an authenticated user requests `/api/v1/instruments/AAPL.SIM/bars?timeframe=1m&limit=200`
- **THEN** the system returns up to 200 one-minute OHLCV bars for that symbol, ordered oldest-first

#### Scenario: Default limit is applied
- **WHEN** no `limit` is provided
- **THEN** the system applies a sensible default limit and returns at most that many bars

#### Scenario: Invalid timeframe is rejected
- **WHEN** the `timeframe` parameter is not a supported value
- **THEN** the system returns `400 Bad Request` with a descriptive error

#### Scenario: Unauthenticated request is rejected
- **WHEN** an unauthenticated request is made to the bars endpoint
- **THEN** the system returns `401 Unauthorized`

### Requirement: Interactive price chart
The system SHALL render an interactive price chart for a selected symbol using TradingView `lightweight-charts`, supporting candlestick and line views and timeframe selection.

#### Scenario: Render candlestick chart
- **WHEN** a user opens a symbol's chart view
- **THEN** the SPA fetches historical bars and renders a candlestick chart

#### Scenario: Switch chart type
- **WHEN** a user toggles between candlestick and line view
- **THEN** the SPA re-renders the chart in the selected type without refetching bars

#### Scenario: Change timeframe
- **WHEN** a user selects a different timeframe (e.g. 5m, 1h, 1d)
- **THEN** the SPA fetches bars for the new timeframe and updates the chart

### Requirement: Live quote overlay and streaming update
The system SHALL overlay the current quote on the chart and append or update the latest bar in real time as quote ticks arrive over the WebSocket.

#### Scenario: Quote overlay is shown
- **WHEN** a chart is displayed and a current quote is available
- **THEN** the SPA shows the latest price, bid, and ask near the chart

#### Scenario: Latest bar updates on tick
- **WHEN** a quote tick arrives over `/ws` for the displayed symbol
- **THEN** the SPA updates the latest bar's close (and high/low as needed) on the chart in place

#### Scenario: Simulated data is labeled
- **WHEN** the data source is the simulated provider
- **THEN** the chart view displays a visible "simulated data" indicator

### Requirement: Backtest panel can launch sweeps, not only render them

The backtest panel SHALL let a user initiate a walk-forward run (train/test/step windows), a
parameter-grid scan (with a sort key), and benchmark selection, in addition to the plain
start/end/cash backtest. These advanced inputs SHALL live behind a collapsed section so the
default single-window path is unchanged. Grid-size and window-validity rejections SHALL be
surfaced from the server response, not re-implemented client-side.

#### Scenario: Launch a walk-forward run from the panel

- **WHEN** the user enables walk-forward with a valid three-window config and submits
- **THEN** the panel starts a run whose result shows walk-forward windows

#### Scenario: Launch a parameter grid from the panel

- **WHEN** the user enters a parameter grid and a sort key and submits
- **THEN** the panel starts a run and renders the sorted combination matrix

#### Scenario: Oversized grid is rejected by the server and shown

- **WHEN** the user submits a grid above the server's limit
- **THEN** the panel shows the server's rejection message rather than starting a doomed run

### Requirement: Panel can compare two runs

The UI SHALL provide an entry to compare two runs of the same strategy and render the result
faithfully: `comparable: true` shows both stats and per-field diffs; `comparable: false` shows the
per-dimension difference reasons and MUST NOT show a side-by-side statistics table.

#### Scenario: Incomparable comparison renders reasons, not stats

- **WHEN** the user compares two runs with different cost models
- **THEN** the UI shows `comparable: false` with the differing dimensions and no stats table

#### Scenario: Comparable comparison renders diffs

- **WHEN** the user compares two identical-dimension runs
- **THEN** the UI shows both stats and per-field diffs
