# Design

## D1 · 从枚举白名单改成「默认不可重试，只有明确瞬时类才可重试」

现行是「白名单里算 invalid、其余全 upstream_unavailable」——默认偏向"可重试"，这对交易域是错的：
大多数错误是调用方输入/业务拒绝，重试无益。翻转为「**默认不可重试**，只有明确的连接/超时/5xx 类
归 upstream_unavailable」。这样新增一个 `invalid_*` 码天然正确，不必每次补白名单。

## D2 · `rate_limited` 是唯一需要退避重试的业务码

`rate_limited`（429）重试有意义（退避后），不能归 invalid、也不等于普通 upstream。给一个独立判定：
可重试但需退避。MCP 侧至少不能把它标成 invalid（会让 agent 改参数而非等待）。

## D3 · 只动 MCP 侧前缀，不动 API code

API 返回的 code 是契约，MCP 只做语义分类前缀。`place_order`/`cancel_order` 直接返回原始 dict 的
路径不动——那里消费方能读到结构化 code 自行判断。

## 分类表（目标）

| 类 | 判定 | 例 |
|---|---|---|
| not_found | 查询有效无此对象 | `not_found` |
| invalid_input | 调用方输入/业务拒绝，**重试无用** | `invalid_*`、`not_comparable`、`insufficient_buying_power`、`not_cancellable`、`insufficient_position`、`asset_class_not_allowed`、`unknown_instrument`、`no_quote`、`user_inactive`、`email_exists`、`name_exists` |
| retryable(backoff) | 可重试但需退避 | `rate_limited` |
| upstream_unavailable | 连接/超时/5xx | 其余真上游故障 |

## 风险

- `no_quote` 有时是"数据源暂时不可达"（可重试）——需与"该标的确实无行情"区分。倾向按当前语义归
  invalid（下单时无报价=不可下单），若实现发现它是瞬时的再单列。
- 翻转默认可能让某些真上游故障被误判为 invalid——靠「明确瞬时类白名单」兜底。
