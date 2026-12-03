# Design

## D1 · 触发后是市价单，不是限价单

STOP 的经济含义：价格触达 stop 后**转为市价单**。所以成交价 = 触发时的可成交价（卖=bid，买=ask），
不是 stop_price。现行 spec 的 "fills at the stop_price" 是错的：它假设 stop 价永远成交得了，
而跳空日的可成交价更差。

- 卖 STOP：触发条件 `bid ≤ stop_price` 已成立，触发后按 `bid` 成交 = `min(stop_price, bid)`。
- 买 STOP：触发条件 `ask ≥ stop_price`，触发后按 `ask` 成交 = `max(stop_price, ask)`。

在**单 quote** 路径下这就是「按 bid/ask 成交」（因触发保证方向）。`min/max` 写法是为了与
overlay 的 **bar-open 回放**语义同形——那里 `bar_open` 可能远低于 `stop_price`（隔夜跳空），
`min(stop, open)` 才是真保守。两条路径共用一句「触发后取更差的可成交价」，语义就统一了。

## D2 · 为什么把行为变更写进 spec 而不是静默修

这是修正错误行为，会改变既有跳空日手工 STOP 的成交价。若静默改代码，spec 仍写 "fills at
stop_price"，实现与规范背离；且任何按旧价断言的测试会无解释地红。正确做法：改 spec 文字 +
场景，测试按新语义更新。`order-execution` 是「Stop orders rest, trigger...」与「Stateless fill
calculator」两个 requirement 一起对齐。

## D3 · 死代码删除与成交修复同 change

`evaluate_trigger` 就在 `fill_engine.py` 内、无人调用、返回 quantity=0 且遮蔽模块类。它与
STOP 成交逻辑同文件同主题，随这次一并删，不留孤儿。

## 非目标

- 不改 `risk_overlay.py`（它已是正确语义）。
- 不新增「T+1 当日买入止损次日 re-arm」——现有 `settlement-and-lots`「止损与平仓在 T+1 下的
  诚实行为」已规定「记录原因、仓位不变」的诚实行为，当前 REJECTED 终态合规；次日自动重挂是新能力，
  不在本修错 change 内。
- 不动 live-execution runtime。

## 风险

- 既有按 `stop_price` 断言成交价的测试会红——这是预期的，按新语义改，不是回归。
- 单 quote 下卖 STOP 成交价从 stop_price 变成 bid，而触发保证 bid≤stop，故成交价只会**更低或相等**
  （更真实，不虚高）。回测/纸面权益在跳空日会相应下修。
