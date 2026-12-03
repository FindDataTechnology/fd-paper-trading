# mcp-tool-surface Specification (delta)

## ADDED Requirements

### Requirement: Backtest sweeps are reachable from conversation

`run_backtest` SHALL accept the sweep fields the REST backtest endpoint accepts: `walk_forward`
(`{train_window, test_window, step}`), `param_grid`, and `sort_by`. These SHALL be forwarded
verbatim to the REST payload and omitted when not given, so a call that omits them is unchanged.
Walk-forward semantics (window ordering, grid-size limit, benchmark comparison) are the server's;
the tool MUST NOT re-implement them.

#### Scenario: Walk-forward requested over MCP produces walk-forward windows

- **WHEN** an agent calls `run_backtest` with `walk_forward={train_window,test_window,step}`
- **THEN** the resulting run's `walkforward_windows` (via `get_strategy_run`) is non-empty

#### Scenario: Parameter grid requested over MCP produces a sortable matrix

- **WHEN** an agent calls `run_backtest` with `param_grid` and `sort_by`
- **THEN** the run records the grid and the sorted combination matrix

#### Scenario: Omitted sweep fields leave the request unchanged

- **WHEN** an agent calls `run_backtest` with only `start`/`end`/`initial_cash`
- **THEN** the REST payload contains no walk-forward or grid keys, and the run is a plain
  single-window backtest (backward compatible)

### Requirement: The strategy catalog is reachable from conversation

The MCP server SHALL expose the authoring catalog (`templates` + `spec_kinds` + `weight_track`
metadata) so an LLM tool can author all three spec kinds without hardcoding the weight-track
shape. This satisfies the "Weight track surface is queryable" obligation (spec
`strategy-management`) at the conversation surface, which the bare template list does not.

#### Scenario: Weight track is discoverable from conversation

- **WHEN** an agent lists the authoring catalog
- **THEN** the response includes `spec_kinds` containing `weight` and the weight-track metadata
  (universe limit, rebalance field, both source forms)

#### Scenario: An agent can author a weight strategy without a template

- **WHEN** an agent, using only the catalog, builds a `{"kind":"weight",...}` spec
- **THEN** it succeeds without that agent having concluded "no weight mode is available"

### Requirement: Two runs can be compared from conversation

The MCP server SHALL expose a `compare_runs(run_id, other_run_id)` tool backed by the existing
run-comparison endpoint. It SHALL return the comparison verbatim, including `comparable: false`
with the per-dimension difference list, and MUST NOT raise on incomparability nor return a
statistics diff table for incomparable runs. Only a missing run (404) or a cross-strategy pair
(400) SHALL raise a tool error.

#### Scenario: Incomparable runs return false, not an error

- **WHEN** an agent compares two runs with different cost models
- **THEN** `compare_runs` returns `comparable: false` with `cost_model` in the difference list
  and no statistics diff fields

#### Scenario: Comparable runs return per-field diffs

- **WHEN** an agent compares two runs identical in every comparison dimension
- **THEN** `compare_runs` returns `comparable: true` with both stats and per-field diffs

#### Scenario: Missing run raises

- **WHEN** an agent calls `compare_runs` with a run id that does not exist
- **THEN** the tool raises a tool error naming the missing run
