# order-execution Specification (delta)

## ADDED Requirements

### Requirement: 买入力比较要求同币种

买入力检查 SHALL 以账户现金币种与标的报价币种一致为前提进行比较。两者不一致时系统 MUST 拒绝下单
（错误码 `currency_mismatch`，文案指明账户币种与标的币种），MUST NOT 用未声明的汇率做 1:1 比较，
MUST NOT 把不同币种的现金混成单一数值后再比。这是 `asset-classes`「不得使用未声明的汇率、不得把跨
资产类现金混成无类型总额」在执行面的落地。

#### Scenario: 跨币种下单被拒

- **WHEN** 一个 USD 现金账户对 CNY 报价的 A 股下单
- **THEN** 下单被拒，错误码 `currency_mismatch`，文案含 `USD` 与 `CNY`

#### Scenario: 同币种正常

- **WHEN** 账户现金币种与标的报价币种一致
- **THEN** 买入力按既有含费口径正常判断，行为不变

#### Scenario: 暂不提供汇率换算

- **WHEN** 账户与其标的币种不同且无显式汇率来源
- **THEN** 系统拒绝而非猜测汇率；换算能力若有需另行声明汇率来源
