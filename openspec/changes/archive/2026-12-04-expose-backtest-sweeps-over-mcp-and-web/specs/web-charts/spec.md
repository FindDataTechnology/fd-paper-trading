# web-charts Specification (delta)

## ADDED Requirements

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
