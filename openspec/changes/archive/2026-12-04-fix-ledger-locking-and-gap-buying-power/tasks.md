# Tasks

> Code + unit tests green on origin/main @ 9b3d3fe.

## 1 · 丢失更新（A）

- [x] 1.1 `api/routes/orders.py` POST 路径：commit-1 后、评估止损前，用
      `session.get(Account, account.id, with_for_update=True)` 重取新鲜 account 传入
      `evaluate_open_stops`（对齐 `stop_sweeper.py:122`）。 — @9b3d3fe
- [x] 1.2 确认 `_apply_fill` 写回基于重取对象；评估后 commit 一次。 — @9b3d3fe

## 2 · gap-aware 买入力（B，依赖 fix-stop-fill-gap-awareness）

- [x] 2.1 `execution/service.py::_check_buying_power` stop 买入分支 `ref_price` 改为
      `max(stop_price, quote.ask)`（与成交价同源）。 — @9b3d3fe
- [x] 2.2 **必须与 fill_engine STOP 分支用同一个 `quote.ask` 字段/报价源**——预留与成交不得各取一套价
      （这是 fix-stop-fill 所修「同一语义两套价」的同一形态）。实现前先看 stop-fill 最终用的是哪个字段，
      跟着用同一个。 — @9b3d3fe
- [x] 2.2 确认 `_apply_fill` 后 cash 不为负（或买入力检查已保证预留 ≥ 成交额）。 — @9b3d3fe

## 3 · 撤单/改单并发终态（C）

- [x] 3.1 `cancel_order`（service.py:599 区）对目标 Order 行加 `with_for_update`。 — @9b3d3fe
- [x] 3.2 `replace_order`（service.py:613 区）同样加锁。 — @9b3d3fe
- [x] 3.3 校验加锁后状态机：先到者定终态，后到者按 CANCELLED/FILLED 不再动作。 — @9b3d3fe

## 4 · Spec

- [x] 4.1 `order-execution`「Per-account execution isolation」增：并发下单/止损评估不得丢更新
      （读到最新并锁住账户）。 — @9b3d3fe
- [x] 4.2 「Buying-power check」增：stop 买入按 gap-aware 上界 `max(stop, ask)` 预留。 — @9b3d3fe
- [x] 4.3 「Order cancellation」增：cancel 与触发并发时终态唯一（不出现已撤又成交）。 — @9b3d3fe

## 5 · 测试与验收

- [x] 5.1 两 session 交错：普通单 commit + 触发 stop commit → 账户 cash == 两笔 delta 之和（当前少一笔）。 — @9b3d3fe
- [x] 5.2 stop 买跳空：cash=10000、stop=100、触发 ask=105、买 100 → 应被拒（预留 max=105×100），不产生 cash=-500。 — @9b3d3fe
- [x] 5.3 并发 cancel + 触发同一 stop → 终态唯一（CANCELLED 或 FILLED 二选一，无并存事件）。 — @9b3d3fe
- [x] 5.4 与 stop-fill change 联跑：成交价 gap-aware 且预留 gap-aware，跳空两边一致，无负现金。 — @9b3d3fe
