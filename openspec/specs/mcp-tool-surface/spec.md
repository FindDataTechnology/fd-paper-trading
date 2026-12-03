# mcp-tool-surface Specification

## Purpose
The service's MCP surface: which tools it exposes, how a caller's identity is carried from
the platform to this service, and the 上牌 obligations that make the server referenceable
by packs and drivable by agents.

## Requirements

### Requirement: Tool inventory

The MCP server SHALL expose these tools: account and order operations (`create_account`,
`list_accounts`, `get_account`, `list_positions`, `place_order`, `cancel_order`,
`list_orders`), market inspection (`search_instruments`, `get_bars`), and strategy
operations (`list_strategy_templates`, `create_strategy`, `update_strategy`,
`list_strategies`, `get_strategy`, `run_backtest`, `get_strategy_run`,
`list_strategy_runs`, `start_strategy`, `stop_strategy`). Every tool SHALL be available on
both transports (stdio and streamable HTTP) with no transport-specific code.

#### Scenario: Account lifecycle is reachable from conversation

- **WHEN** an agent lists tools
- **THEN** `create_account` is present, so an agent can open a paper account for a caller
  who has none, without resorting to the web interface

#### Scenario: Position detail is reachable from conversation

- **WHEN** an agent lists tools
- **THEN** `list_positions` is present, so per-symbol holdings, average cost, and
  unrealized P&L are observable rather than only the account-level cash figure

#### Scenario: Market inspection is reachable from conversation

- **WHEN** an agent lists tools
- **THEN** `search_instruments` and `get_bars` are present, so symbol discovery and
  historical series are available for analysis

#### Scenario: Both transports expose the same set

- **WHEN** a client connects over stdio and another over streamable HTTP
- **THEN** both list the same tool set

### Requirement: Cash adjustments are not exposed as tools

The MCP surface SHALL NOT expose the deposit or account-reset operations. Opening an
account SHALL establish its starting balance; later cash adjustments and resets SHALL
remain reachable only through the authenticated REST/web surface.

#### Scenario: No deposit tool

- **WHEN** the MCP tool list is inspected
- **THEN** no tool deposits funds or resets an account

#### Scenario: Opening an account establishes the balance

- **WHEN** an agent creates an account without specifying a starting balance
- **THEN** the account is created with the configured default starting balance

### Requirement: Caller identity is delegated, not substituted

The MCP server SHALL forward the inbound request's `Authorization` credential to the REST
API, so that each caller acts as themselves. When an inbound request carries no credential
— the stdio case — the server SHALL fall back to the operator-configured token. The server
SHALL NOT substitute a single configured identity for an inbound credential that is
present.

#### Scenario: Distinct callers act as distinct users

- **WHEN** two callers with different credentials call the same tool on one running server
- **THEN** each call reaches the API as its own caller, and neither can observe the other's
  accounts, orders, positions, or strategies

#### Scenario: Inbound credential wins over configuration

- **WHEN** a request arrives carrying a credential while a fallback token is also configured
- **THEN** the inbound credential is used for that call

#### Scenario: stdio keeps working without a header

- **WHEN** a local client connects over stdio and the operator-configured token is set
- **THEN** tool calls succeed using that token

#### Scenario: No credential anywhere fails closed

- **WHEN** a call arrives with no inbound credential and no operator-configured token
- **THEN** the call fails with an authorization error rather than reaching the API
  unauthenticated

#### Scenario: Inbound credential is read from the raw request

- **WHEN** the server reads the inbound credential
- **THEN** it obtains it from the raw HTTP request headers, not from a header accessor that
  strips authorization

### Requirement: Upstream errors remain self-repairing

Tool failures SHALL be returned to the caller as structured results carrying a machine
code and message (and field-level detail where the API provides it), so a model can correct
its arguments and retry in the same conversation. Authorization failures SHALL be returned
distinguishably from validation failures **and SHALL be raised as failed tool results**
(error-flagged, carrying the rejection wording) rather than ordinary ones, so a consuming
platform can detect the rejection and retire the stored credential, and so no caller can
mistake a refused credential for an empty result. No tool SHALL convert an authorization
failure into an empty success value.

#### Scenario: Validation error enumerates fields

- **WHEN** a tool is called with arguments the API rejects as invalid
- **THEN** the result carries the API's error code and the offending fields

#### Scenario: Authorization failure is distinguishable

- **WHEN** the upstream API rejects the credential
- **THEN** the result reports an authorization code rather than a generic failure

#### Scenario: Authorization failure is a failed result

- **WHEN** the upstream API answers a tool call with 401
- **THEN** the tool call fails as an error (not an ordinary result), and the failure text
  carries the authorization wording, so a consuming platform can retire the credential

#### Scenario: List tools do not swallow authorization failures

- **WHEN** a list-shaped tool (`list_accounts`, `list_orders`, `list_positions`,
  `list_strategies`, `list_strategy_runs`, `get_bars`, `search_instruments`) is called
  with a credential the API rejects
- **THEN** the call fails rather than returning an empty list, because an empty list
  would read as "no data" and hide the credential failure

### Requirement: 上牌 manifest and selfcheck

The repository SHALL maintain a tool-surface manifest declaring every tool's exposure
level and the hosting forms the server supports, plus a selfcheck that asserts both
directions: the manifest agrees with the registered tool set, and any declared commercial
exposure is a subset of the manifest. The manifest SHALL declare the hosting form the
service is actually deployed in.

#### Scenario: Manifest matches the registered tools

- **WHEN** the selfcheck runs after a tool is added or removed without updating the manifest
- **THEN** it fails and names the differing tools

#### Scenario: Manifest declares hosting form

- **WHEN** the manifest is inspected
- **THEN** it declares the shared-instance hosting form with the mesh upstream address and
  the expected tool count

#### Scenario: Server is eligible for pack reference

- **WHEN** a pack declares tools from this server
- **THEN** the declared tools fall within the manifest's commercial set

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

### Requirement: 错误分类区分「改参数」与「重试」

MCP 工具失败结果的语义前缀 SHALL 依据错误是否可重试来分类，MUST NOT 把调用方输入错误标为可重试：
输入不合法或以业务理由被拒（`invalid_*` 及已知业务拒绝码）归非瞬时 `invalid_input`；`not_found` 归
`not_found`；`rate_limited` 归可重试但需退避的一类；只有连接/超时/5xx 归 `upstream_unavailable`（可重试）。
具体码见下方场景与 design 分类表。

#### Scenario: 输入错误不被标为可重试

- **WHEN** 读工具因非法参数被 API 拒绝（如 `list_strategy_runs` 的 mode 非法、`get_bars` 的 timeframe 非法）
- **THEN** 工具失败结果的前缀是 `invalid_input`，不是 `upstream_unavailable`

#### Scenario: 业务拒绝不被标为可重试

- **WHEN** 下单因 `insufficient_buying_power` 或撤单因 `not_cancellable` 被拒
- **THEN** 结果前缀是非瞬时类，消费方不会据"可重试"死循环重试

#### Scenario: 限流可重试但需退避

- **WHEN** API 返回 `rate_limited`
- **THEN** 结果被标为可重试（退避），不是 `invalid_input`

#### Scenario: 真实上游故障仍可重试

- **WHEN** API 因连接/超时/5xx 失败
- **THEN** 结果前缀是 `upstream_unavailable`（可重试）
