# Tasks

> 前提已在 2026-12-04 取证。修在 `fd-paper-trading/src/fd_paper_trading/`。

## 0. 取证

- [x] 0.1 `execution/service.py:246-247` ⇒ flush PENDING 后才算成交（现包进 savepoint）。
- [x] 0.2 `execution/service.py:733-741` ⇒ T+1 拒绝抛 `OrderRejected`。
- [x] 0.3 `strategy/runner.py:1018-1042,1612-1624` ⇒ 捕获后 continue、外层 commit。
- [x] 0.4 `persistence/models.py:64-68` ⇒ ACTIVE_ORDER_STATUSES 含 PENDING。
- [x] 0.5 复现：`tests/test_rejected_order_rollback.py` 同日 BUY 成交后 SELL，旧实现提交后残留 PENDING 行（红）。

## 1. 实现

- [x] 1.1 `place_order` 以 `session.begin_nested()`（savepoint）包住「插订单 + 应用成交」。
- [x] 1.2 `OrderRejected` 时 savepoint 回滚订单行/部分成交/持仓/现金，再上抛；`session.refresh(account)` 恢复被回滚 expire 的账户对象。
- [x] 1.3 runner 的拒绝事件与 `order_intents(outcome=rejected, order_id=None)` 未改。
- [x] 1.4 被拒信号不占开单数：回滚后 `list_active_for_account == []`（测试断言）。

## 2. 负例（旧实现必红）

- [x] 2.1 同日 BUY 成交后 SELL 被 T+1 拒 ⇒ 无该订单行、无持仓/现金变化：`test_same_day_sell_rejection_leaves_no_order_row`。
- [x] 2.2 超卖被拒 ⇒ 同样无行：`test_oversell_rejection_leaves_no_order_row`。
- [~] 2.3 `max_open_orders=1` 先拒后正常：未单独造 runner 配额用例；2.1/2.2 已断言活跃订单集为空（幽灵单正是占额度的机制）。
- [x] 2.4 正常成交路径不变：`tests/e2e/test_strategy_paper_runs.py` 35 passed、`tests/unit/test_weight_runner.py` 全绿。
- [x] 2.5 旧实现红：回退 `execution/service.py` 后 2.1 与 2.2 FAILED（残留 PENDING 行），恢复后 PASS。

## 3. 回归与交付

- [x] 3.1 `tests/e2e/test_strategy_paper_runs.py`、`tests/unit/test_weight_runner.py` 全绿。
- [x] 3.2 只跑受影响单文件（8GB 规则）。
- [x] 3.3 勾选与证据写回，交接 finddata-4a。
