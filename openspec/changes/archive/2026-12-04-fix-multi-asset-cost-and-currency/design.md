# Design

## D1 · 印花税是 A 股特有的税，不能全局收

印花税（stamp duty）是中国大陆证券交易特有的，美股、加密无此税。`apply_costs` 当前把它当全局费种。
修法：`asset_class` 进签名，`stamp = notional * rate if asset_class == "cn_equity" else 0`。佣金与滑点
各市场都有，不受影响（佣金率按市场不同可后续配置，但那是"率不同"不是"有没有"，不在本 change）。

## D2 · 跨币种：无汇率源时拒绝，不 1:1、不猜

`sandbox spec asset-classes` 已规定不得使用未声明的汇率、不得把跨资产类现金混成单一无类型总额。
买入力是「账户现金够不够买这笔」，本质要求同币种比较。没有汇率源时唯一诚实的做法是**拒绝币种不一致的
下单**并说清两者的币种与原因，让调用方用对币种的账户或显式提供汇率（将来 change）。MUST NOT 1:1。

## D3 · 为什么两项同 change

都在「cost/buying-power 不感知 asset_class/currency」这一根上，改动点高度重叠（都要把 instrument 的
属性传进这些函数），合起来改一次调用点比拆两次更少 churn，且能一次把两个市场的口径都验对。

## D4 · 签名变更的连锁

`apply_costs` 加参数影响所有调用方。必须逐一核对：service 下单成交、service 买入力、单标的 backtester、
权重 backtester、sweep 触发路径。建议用关键字参数并给 `asset_class` 无默认值（强制调用方显式传），
让漏改立刻 TypeError 而不是静默按某个默认收错税。

## 风险

- 无 asset_class 的旧调用路径（若有）会因必填参数暴露——这是想要的（强制修全）。
- 币种不一致拒绝会让"USD 账户买 A 股"从「能下单但算错」变成「明确拒绝」——行为更严，但正确。
- 若账户其实支持多币种现金（按币种分桶记账），B 需按桶判断而非拒绝——实现前先确认账户模型是否单币种
  （当前看是 `account.currency` 单值）。若实为单币种，拒绝正确。
