# Design

## D1 · 广播是「副作用」，必须在事务终态确定后发生

WS 广播不能回滚；DB 事务能。把不可回滚的副作用（推给客户端）放在可回滚的事务提交**之后**，是
at-least-once 广播的正确序：要么事件落库且被推送，要么都不发生——不会出现「推了但没落库」。
同仓 `orders.py`/`stop_sweeper.py` 已是此序，本 change 让 runner 与之一致。

## D2 · tick 内缓冲 + commit 后统一广播

`_event` 改为两段：`add_event(session)`（留下 DB 行）+ 把 payload 追加到一个 tick 级缓冲列表。
tick 末尾 `await session.commit()` 成功后，遍历缓冲 `broadcast_to_user`。commit 抛异常 → tick 进
ERROR 路径、缓冲直接丢弃，天然不广播。缓冲生命周期 = 一次 tick，不跨 tick、不全局。

## D3 · 多个 commit 点的处理

runner 内不只有一处 commit（`_tick_once` 961/967、`_tick_weight` 等）。缓冲应在**每个 tick 方法的
最后一次 commit** 后 flush。若某 tick 中途已有 commit（如 `_place_signals` 前），那些 commit 之前的
事件仍应在其后广播——实现上以「本 tick 结束」为界：收集后在该 tick 最终 commit 成功后一次广播。
实现者需确认各 tick 方法的 commit 结构，避免漏广播或重复广播。

## 风险

- 事件顺序：缓冲保持 add 顺序广播，与现状一致。
- 若某事件在 tick 中途 commit 后、最终 commit 前产生且最终回滚——该事件也不该广播，符合预期。
- 断线重连补发不在本 change（现状无补发机制）；本 change 只修「广播早于 commit」。
