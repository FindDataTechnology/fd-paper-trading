# Proposal

## Why

MCP 的错误分类函数 `_unavailable_message`（`mcp/server.py:51`）把 API 返回码分成四类前缀，但
`invalid_input` 的白名单只列了 `validation_error` / `invalid_method` / `invalid_input` /
`not_comparable`——**其余一切码都落 `upstream_unavailable`**（明示「可重试」）。

读工具会把调用方输入错误原样经这个函数出：`list_orders`（limit → `invalid_limit`，
`routes/orders.py:231`）、`list_strategy_runs`（mode/status → `invalid_filter`，`routes/strategies.py:855-858`）、
`get_bars`（timeframe → `invalid_timeframe`，`routes/instruments.py:100`）。这些是**参数不合法**，
重试永远不会成功，却被归成 `upstream_unavailable` → 消费方（agent）会据「可重试」反复重试一个死请求，
浪费轮次、且掩盖"该改参数而非重试"的正确动作。

这是上一轮已修的 `not_comparable` 归类 bug（被从 `upstream_unavailable` 移到 `invalid_input`）的
**同一形态、更大一片**：不是补一个码，而是这类 `invalid_*` / 明确不可重试的业务码整体漏了。

## What Changes

- MCP 错误分类从「白名单枚举」改为「前缀+已知集」：所有 `invalid_*` 前缀码、`not_found`、`not_comparable`、
  以及已知不可重试业务码（`insufficient_buying_power`、`not_cancellable`、`insufficient_position`、
  `asset_class_not_allowed`、`unknown_instrument`、`no_quote`、`user_inactive`、`email_exists`、
  `name_exists`）归**非瞬时**（`invalid_input` 或 `not_found`，按语义），只有真正的上游/连接/超时类归
  `upstream_unavailable`（可重试）。
- 保留 `rate_limited` 的处理：它是**可重试**的（退避后重试有意义），不得被并入 invalid——归一个明确的
  `rate_limited` 类或维持"可重试但需退避"。
- 补 `mcp-tool-surface` spec 场景：输入错误码不得被标为可重试。

## Impact

- `mcp/server.py::_unavailable_message`（分类逻辑）+ 可能新增常量表。
- Specs：`mcp-tool-surface`「Upstream errors remain self-repairing」增：调用方输入错误 SHALL NOT 被标为
  上游可重试。
- 测试：对 `invalid_limit`/`invalid_filter`/`invalid_timeframe`/`not_cancellable`/`insufficient_position`
  断言分类为 invalid/not_found 而非 upstream_unavailable；`rate_limited` 断言可重试；纯单元测试。

## 非目标

- 不改 API 返回的 code 本身（只是 MCP 侧的语义前缀）。
- `place_order`/`cancel_order` 直接返回原始错误 dict 的路径不动（它们已带结构化 code，消费方读得到）。
