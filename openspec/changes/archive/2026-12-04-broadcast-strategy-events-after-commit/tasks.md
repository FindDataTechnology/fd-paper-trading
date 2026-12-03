# Tasks

> Code + unit tests green on origin/main @ 3c4b15b.

## 1 · 广播时序

- [x] 1.1 `runner.py::_event` 改为「add_event + 追加到本 tick 广播缓冲」，移除立即 broadcast。 — @3c4b15b
- [x] 1.2 各 tick 方法（`_tick_once` / `_tick_weight` / `_place_signals` 调用处）在**最终 commit 成功后**
      flush 缓冲统一广播。 — @3c4b15b
- [x] 1.3 commit 失败/回滚路径丢弃缓冲（不广播）。 — @3c4b15b

## 2 · Spec

- [x] 2.1 `web-realtime` 增：策略事件 SHALL 在事务提交后广播；事务回滚则 MUST NOT 广播。 — @3c4b15b

## 3 · 测试与验收

- [x] 3.1 注入 tick 末 commit 失败 → 断言无 `strategy_event` 到达 WS 客户端。 — @3c4b15b
- [x] 3.2 正常 tick → 事件在 commit 后到达，且此时 REST 查订单列表含对应 order_id。 — @3c4b15b
- [x] 3.3 事件顺序与改动前一致（缓冲保持 add 序）。 — @3c4b15b
- [x] 3.4 对照 `orders.py`/`stop_sweeper.py` 的「commit 后 broadcast」序，三处一致。 — @3c4b15b
