# Tasks

## 1 · 成交价修复

- [x] 1.1 `execution/fill_engine.py` STOP 分支：卖 STOP 触发后成交价 = `min(stop_price, quote.bid)`，
      买 STOP = `max(stop_price, quote.ask)`（单 quote 下等价于按 bid/ask 成交）。
- [x] 1.2 STOP_LIMIT 触发段保持「先 stop 触发、再按 limit 规则」，但把「触发即市价」的语义写清，
      不改其 limit 成交条件。
- [x] 1.3 删 `fill_engine.evaluate_trigger` 及函数内遮蔽的 `TriggerResult`/`TriggerOutcome` 定义。

## 2 · Spec

- [x] 2.1 `order-execution`「Stateless fill calculator」：把 "fills at the stop_price" 改为
      「触发后按触发时可成交价（卖 bid / 买 ask，即 gap 保守方向）成交」。
- [x] 2.2 `order-execution`「Stop orders rest, trigger...」场景同步：新增/改「跳空穿越按可成交价成交」。

## 3 · 测试与验收

- [x] 3.1 跳空卖 STOP：bid=90、stop=100 → 成交价 90（当前实现会成交在 100，修复后 90）。
- [x] 3.2 跳空买 STOP：ask=110、stop=100 → 成交价 110。
- [x] 3.3 与 overlay 一致：同一天同一个「卖止损」，手工 STOP 成交价 == overlay `_close_price_for_bar(min)`
      （在等价输入下），两路径不再分叉。
- [x] 3.4 非跳空 STOP：bid 略低于 stop（如 stop=100、bid=99）→ 成交 99，非 100。
- [x] 3.5 删死代码后全仓无 `evaluate_trigger` 引用报错；既有 STOP 测试按新语义更新后全绿。
