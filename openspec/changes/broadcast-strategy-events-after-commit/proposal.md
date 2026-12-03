# Proposal

## Why

策略运行器 `_event`（`runner.py:1943-1950`）的写法是「先 `add_event`（仅 flush）→ 立即
`broadcast_to_user`」，而 runner 的外层 `session.commit()` 在**整条 tick 之后**才执行
（`runner.py:961/967`）。`service.place_order` 只 flush 不 commit（`execution/service.py:140`）。

于是 `_place_signals` 里「placed BUY 100 X」这类 `strategy_event`（`runner.py:1044-1049`）在
commit 之前就推给了客户端。若该 tick 的事务在 commit 时失败/回滚，或客户端收到事件后**立即**用新
session 查 REST——它会看到「已下单」事件但订单列表没有那笔单。WS 与 REST 不一致。

同仓其他实时路径都是**先 commit 再 broadcast**：`orders.py` 路由（:91,104 commit 后
`_broadcast_order`）、`stop_sweeper.py`（:127 commit 后 :144 broadcast）。只有 runner 的 `_event`
反过来——不一致且会产生「推了没落库」的事件，误导用户「单已下」而去查一个不存在的单。

## What Changes

- runner 的策略事件广播 SHALL 移到最后一次成功 `commit()` 之后，而非 add_event 后立即推。
- 实现倾向：`_event` 只 `add_event` + 把待广播事件**收集**到本次 tick 的缓冲；tick 末尾 commit
  成功后统一 broadcast；commit 失败/回滚则不广播（事件随事务一起丢弃）。
- 覆盖 `_place_signals`、`_tick_once`、`_tick_weight` 及 runner 内所有 `_event` 调用点的广播时机。

## Impact

- `strategy/runner.py`（`_event` + 各 tick 方法的 commit/broadcast 时序）。
- Specs：`web-realtime`（策略事件 SHALL 在事务提交后广播；回滚则不广播）。
- 测试：注入 tick 末 commit 失败 → 断言无 `strategy_event` 广播；正常 tick → 事件在 commit 后推、
  REST 查得到对应单。
- 无 schema 迁移；纯广播时序调整，不改事件内容。
- **不撞在途**：`runner.py` 与其他在改文件（fill_engine/service/costs/valuation/store/mcp-server）均不同。
