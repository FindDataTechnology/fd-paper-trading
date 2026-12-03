# Proposal

## Why

多资产（`cn_equity` / `us_equity` / `crypto_spot` 同账户）刚上线，但**费用与买入力两条路径不感知
asset_class / currency**，导致非 A 股标的被按 A 股口径算错钱。

**A. 印花税对所有卖出无差别征收（crypto/美股被收 A 股印花税）**
`execution/costs.py:164` 的 `apply_costs` 在 SELL 分支无条件 `stamp = notional * model.stamp_tax_rate`；
该函数签名（`:126`）**没有 asset_class 参数**，全仓 cost 路径无 asset_class 分支。`asset-classes` spec
要求「attributes SHALL be used when quantizing fills」，而印花税是 A 股特有——crypto/美股无此税。默认
成本模型 enabled（`service.py:132`）、默认印花税 0.05%，默认账户 `asset_classes=NULL`（全允许），
所以 crypto/US 卖出每笔被多收 5bps。纸面盘费率与真实不符，且系统性高估交易成本。

**B. 跨币种买入力按 1:1 比较（未做汇率）**
账户现金单币种（`config.py:43` 默认 `USD`），A 股报价 `CNY`（`astock.py:939`）。`_check_buying_power`
（`service.py:402`）直接 `if account.cash_balance < -cost.cash_delta`——USD 现金与 CNY 成本 1:1 比。
`asset-classes` spec 明确「SHALL NOT apply an unstated FX rate」「SHALL NOT mix cash across asset
classes into a single untyped total」。当前行为既违反该约束，又让买入力判断偏离约一个汇率量级
（误拒或更危险地误放行）。

## What Changes

- **A**：`apply_costs` 增 `asset_class` 参数；印花税仅对 `cn_equity` 收，其余类为 0。所有调用点
  （`service.py`、单标的与权重 backtester）传 `instrument.asset_class`。
- **B**：`_check_buying_power` 增币种一致性——账户现金币种与标的 `quote_currency` 不一致时**明确拒绝**
  （错误码如 `currency_mismatch`，文案指明两者币种），不 1:1 比较、不猜汇率。这与 spec「不用未声明的
  汇率」一致：没有汇率源就不假装能换算。
- 若将来接汇率源，另开 change 做换算；本次只做「不一致即拒」。

## Impact

- `execution/costs.py`（`apply_costs` 签名+印花税分支）、`execution/service.py`（买入力币种校验 + 调用点传
  asset_class）、两个 backtester（传 asset_class）。
- Specs：`trading-costs`（印花税按 asset_class）、`order-execution` 或 `asset-classes`（买入力币种一致性）。
- 测试：卖 crypto 印花税=0、卖 A 股仍>0；USD 账户买 CNY 标的被拒（currency_mismatch）。
- 无 schema 迁移。
- **注意**：`apply_costs` 签名变更需改所有调用点，漏一个就会 TypeError 或静默用默认——逐一核。
