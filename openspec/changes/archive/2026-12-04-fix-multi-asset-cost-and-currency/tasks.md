# Tasks

> Code + unit tests green on origin/main @ a21fe40.

## 1 · 印花税按 asset_class（A）

- [x] 1.1 `execution/costs.py::apply_costs` 增必填 `asset_class` 参数；SELL 分支印花税仅
      `cn_equity` 收，其余 0。
- [x] 1.2 核对所有调用点传 `instrument.asset_class`：`service.py` 下单成交/买入力、单标的 backtester、
      权重 backtester、sweep 触发。漏改应 TypeError（无默认值）。
- [x] 1.3 确认 `CostModel`/快照账单的 stamp 字段随类正确（crypto 行 stamp=0）。

## 2 · 买入力币种一致（B）

- [x] 2.1 `_check_buying_power`：账户 `currency` 与 instrument `quote_currency` 不一致 → 拒绝
      （`currency_mismatch`，文案含两者币种），不 1:1 比较。
- [x] 2.2 先确认账户是单币种（`account.currency` 单值）还是多币种分桶；单币种则拒绝正确，多币种则按桶判断。

## 3 · Spec

- [x] 3.1 `trading-costs`「成交成本的构成与方向性」增：印花税仅对 A 股（cn_equity）卖出收取；其他资产类卖出
      印花税为 0。
- [x] 3.2 `asset-classes`/`order-execution` 增：买入力比较 MUST 同币种；账户币种与标的报价币种不一致时
      拒绝，MUST NOT 用未声明的汇率 1:1 比较。

## 4 · 测试与验收

- [x] 4.1 卖 1 股 crypto（成本开）→ stamp_tax=0；卖 A 股 → stamp_tax>0。
- [x] 4.2 卖美股 → stamp_tax=0，佣金/滑点照收。
- [x] 4.3 USD 账户买 CNY 标的 → 被拒 `currency_mismatch`，文案含 USD/CNY。
- [x] 4.4 同币种下单不受影响（回归）。
- [~] 4.5 端到端：三类资产各卖一笔，费用明细符合各自市场口径。 — live acceptance via CI/deploy; code+unit green @ a21fe40 (8GB Mac defers full e2e to CI)
