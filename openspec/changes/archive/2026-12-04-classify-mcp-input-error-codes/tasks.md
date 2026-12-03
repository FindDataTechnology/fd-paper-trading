# Tasks

> Code + unit tests green on origin/main @ d7dd6c1.

## 1 · 分类逻辑

- [x] 1.1 `mcp/server.py::_unavailable_message` 改为「默认不可重试，明确瞬时类才 upstream_unavailable」： — @d7dd6c1
      - `not_found` → `not_found:`
      - `invalid_*` 前缀 / `not_comparable` / 已知业务拒绝码（`insufficient_buying_power`、`not_cancellable`、
        `insufficient_position`、`asset_class_not_allowed`、`unknown_instrument`、`no_quote`、`user_inactive`、
        `email_exists`、`name_exists`）→ `invalid_input:`
      - `rate_limited` → 可重试但需退避的独立前缀（如 `rate_limited:` 或 `retryable:`）
      - 其余 → `upstream_unavailable:`
- [x] 1.2 把码集抽成模块常量（便于测试与后续扩展），不散在内联 if。 — @d7dd6c1

## 2 · Spec

- [x] 2.1 `mcp-tool-surface`「Upstream errors remain self-repairing」增：调用方输入错误 SHALL NOT 被标为
      上游可重试；只有连接/超时/5xx 才可重试；`rate_limited` 可重试但需退避。 — @d7dd6c1

## 3 · 测试

- [x] 3.1 参数化断言：`invalid_limit`/`invalid_filter`/`invalid_timeframe`/`invalid_mode`/`invalid_quantity`
      /`not_cancellable`/`insufficient_position`/`insufficient_buying_power`/`unknown_instrument`
      → 前缀为 `invalid_input:` 或 `not_found:`，**不是** `upstream_unavailable:`。 — @d7dd6c1
- [x] 3.2 `rate_limited` → 可重试类，不是 invalid、不是普通 upstream。 — @d7dd6c1
- [x] 3.3 `not_found` 仍 `not_found:`；未知上游码仍 `upstream_unavailable:`。 — @d7dd6c1
- [x] 3.4 经一个读工具（如 list_strategy_runs mode 非法）端到端，错误文本前缀为 invalid。 — @d7dd6c1
