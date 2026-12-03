# Proposal

## Why

后端在两处已经做了诚实表达，但 Web 层没接住——用户看到的是后端刻意避免的数字:

**A. Dashboard 编造汇率合成单一总权益（最严重）**
`web/src/pages/Dashboard.tsx:38-46` 把 `cash_balance`（账户币种，默认 USD）与各持仓
`quantity * mark`（币种各异：A 股 `CNY`、美股 `USD`、crypto 各异）**直接相加**成
`Equity (indicative)`（:65 显示）。后端 `accounts/service.py:89-98` 明确返回 `equity_by_currency`
+ `multi_currency`，`equity` 只取账户币种桶；`valuation.py:56` 声明「不隐含汇率换算」；
`asset-classes` spec 禁止「用未声明汇率 / 把跨资产类现金混成无类型总额」。
前端 `AccountSummary` 类型（`types.ts:28-36`）**根本没有** `equity_by_currency`/`multi_currency`——
后端给了真相、契约层没接，前端自算一个跨币种假总额。USD 账户持 A 股时这个数错约一个汇率量级
（CNY 数值当 USD 加）。

**B. OrdersList 不显示 REJECTED 原因（可用性）**
`web/src/components/OrdersList.tsx:96` 只渲染 `o.status` 裸文本；`OrderOut.reject_reason`
（`types.ts:81`）后端有值却从不显示。用户看到 `REJECTED` 却不知为何（买力不足/股数不够/币种不符），
无法自助修正。

两者同一根因：**后端 api 已给机器可读的诚实信号，前端没消费、反而自己合成了一个光鲜版本**。

## What Changes

- **A**：`AccountSummary` 类型补 `equity_by_currency` / `multi_currency`；Dashboard 在 `multi_currency`
  时按币种分桶展示权益（各自标币种）、MUST NOT 把它们加成单一数值；单币种时维持现有 indicative 展示。
- **B**：`OrdersList` 对 `REJECTED` 行显示 `reject_reason`（status 旁 title 或副行文本）。

## Impact

- `web/src/api/types.ts`、`web/src/pages/Dashboard.tsx`、`web/src/components/OrdersList.tsx`。
- Specs：`web-accounts`（多币种按桶展示不合成总额）、`web-order-entry`（拒绝原因可见）。
- 测试：USD 账户持 CNY 标的 → Dashboard 显示分币种权益、`multi_currency` 标注、无单一总额；
  REJECTED 单显示 reason 文本。
- 无后端改动（api 字段已存在，仅前端类型/渲染）。
- **不撞在途**：全在 web/，与 4a 在改的 Python 文件不重叠。
