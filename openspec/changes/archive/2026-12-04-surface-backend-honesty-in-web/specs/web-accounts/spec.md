# web-accounts Specification (delta)

## ADDED Requirements

### Requirement: 多币种账户按币种分桶展示权益

账户仪表盘 SHALL 消费后端 `AccountSummary` 的 `equity_by_currency` 与 `multi_currency` 字段。当
`multi_currency=true` 时，SHALL 按币种分桶展示权益（每桶标注币种），MUST NOT 把不同币种的现金与
持仓市值加成单一总额——那等于隐含一个未声明的汇率。`AccountSummary` 类型 SHALL 包含这两个字段。
单币种账户（`multi_currency=false`）可保留单一 indicative 展示。

#### Scenario: 多币种不合成总额

- **WHEN** 一个 USD 现金账户持有 CNY 报价的标的，后端返回 `multi_currency=true`
- **THEN** 仪表盘按 USD / CNY 分桶展示各自权益并标注币种，不显示单一相加的"总权益"数字

#### Scenario: 单币种展示不变

- **WHEN** 账户所有持仓与其现金同币种
- **THEN** 仪表盘维持既有的单一 indicative 权益展示
