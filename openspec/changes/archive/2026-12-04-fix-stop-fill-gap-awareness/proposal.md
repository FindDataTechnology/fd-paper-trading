# Proposal

## Why

手工 STOP 单触发后按 `stop_price` 成交（`execution/fill_engine.py:167-170`），但同一
「保护性止损」概念在策略风控 overlay 里用的是 **gap-aware 保守价** `min(stop_level, bar_open)`
（卖，`strategy/risk_overlay.py:137-148`），其注释写死了理由：「按 stop 价成交会把回测风险指标
粉饰」。

两者描述的是同一件事——跳空穿越止损位时该怎么成交——却给出两个不同的价：
- 挂成**手工 STOP 单**：跳空时仍按 `stop_price` 成交 → 成交价高于市场可成交价 → 权益系统性**虚高**；
- 挂成**策略 overlay 止损**：按 `min(stop, open)` → 与真实市场一致、保守。

于是同一账户、同样止损意图，走哪条路径决定权益曲线是否被粉饰。这不是两条路径各自自洽的差异，
是同一语义被实现了两遍且其中一遍算错。`order-execution` spec 现行文字（"fills at the
`stop_price`"）把这个错误**写进了规范**——跳空时 STOP 触发后是市价单，可成交价是当时的 bid/ask，
不是那个永远成交不了的 stop 价。

附带一处同文件死代码：`evaluate_trigger`（`fill_engine.py:186-249`）全仓无调用、返回 quantity=0、
函数内重新定义 `TriggerResult`/`TriggerOutcome` 遮蔽模块类——腐烂信号，顺便删掉。

## What Changes

- **手工 STOP（及 STOP_LIMIT 触发段）成交价改为 gap-aware 市价**：卖 STOP 触发后按 `min(stop_price,
  quote.bid)`（若 bid 已跌破则用 bid）；买 STOP 按 `max(stop_price, quote.ask)`。与 `risk_overlay`
  的判定同一份语义，两处不再分叉。
- 修改 `order-execution` spec「Stateless fill calculator」的 stop 成交语义文字与场景：STOP 触发
  是市价成交、跳空时取可成交价，不按 stop_price 成交。
- 删除 `fill_engine.evaluate_trigger` 及其内部遮蔽的 `TriggerResult`/`TriggerOutcome`（死代码）。

## Impact

- `execution/fill_engine.py`：STOP/STOP_LIMIT 成交价分支 + 删死方法。
- `strategy/risk_overlay.py`：不改（已是正确语义），本 change 让手工路径向它看齐。
- Specs：`order-execution`（stop 成交价语义与场景）。
- 测试：`tests/`（跳空 STOP 成交价、gap-aware 与 overlay 一致、覆盖率）。
- **行为变更**：已有手工 STOP 在跳空日的成交价会变低（更真实）。这是修错，不是兼容破坏；但
  需要更新任何按旧 `stop_price` 断言成交价的既有测试——按 spec 变更而非静默改。
- 不改 live-execution runtime、不改 overlay、零 schema/迁移。
