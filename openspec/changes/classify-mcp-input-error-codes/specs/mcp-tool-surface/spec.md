# mcp-tool-surface Specification (delta)

## ADDED Requirements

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
