# Proposal

## Why

三处并发/定价缺陷会让纸面账本**丢钱或现金转负**——纸面账本"绝不进入负现金/不丢更新"是
`order-execution`「Buying-power check」与 D7 的硬承诺，以下每一处都破坏它。

**A. 下单路径 commit 后用陈旧 account 评估止损（丢更新）**
`api/routes/orders.py:95-101`：先 `session.commit()`（释放 account 行锁），再用**同一个** `account`
对象调 `exec_service.evaluate_open_stops`；而 `persistence/base.py:58` 是
`expire_on_commit=False`，所以该对象保留 commit-1 时刻的 `cash_balance`。`_apply_fill`
（`service.py:765`）`account.cash_balance += fill_cost.cash_delta` 后整列 flush 写回。若在
commit-1 与 commit-2 之间另一请求（不同 session）对同账户成交并提交，本次会用陈旧值整列覆盖 → 丢钱。
对照：sweep 路径**正确**（`stop_sweeper.py:122` 用 `session.get(Account, with_for_update=True)` 重锁）。

**B. STOP 买入按 `stop_price` 预留现金，但成交按 gap-aware `max(stop, ask)`（透支）**
`service.py:388-390`：stop 买入 `ref_price = stop_price` 做买入力检查。而 stop-fill 修复后成交价是
`max(stop_price, ask)`——跳空上行时 `ask > stop`，成交额 > 预留 → `_apply_fill` 不复查现金下限，
`cash_balance` 转负。**这是与 `fix-stop-fill-gap-awareness` 直接耦合的洞：修好成交价反而放大透支面**，
必须同批修。

**C. 撤单/改单不对目标 Order 行加锁（状态二义）**
`service.py` cancel（`get_for_user`，:599）/ `replace_order`（:613）都不 `with_for_update`；并发
cancel + stop sweep 触发同一 stop 时，可能落成「已撤又成交」或反向。下单路径靠 account 锁间接收敛，
但 cancel 路径没有。

## What Changes

- **A**：`orders.py` POST 路径在 commit-1 后评估止损前，重新 `get(Account, with_for_update=True)` 取
  一个新鲜并加锁的 account 传入 `evaluate_open_stops`；或把评估移到 commit 之前用同一事务持锁完成。
  取与 sweep 同构的写法。
- **B**：`_check_buying_power` 的 stop 买入分支 `ref_price` 改为 gap-aware 上界 `max(stop_price, quote.ask)`
  （与成交价同源），使预留 ≥ 实际成交额。
- **C**：`cancel` / `replace_order` 对目标 `Order` 行加 `with_for_update`，两路径与 sweep 触发收敛到
  唯一终态。

## Impact

- `api/routes/orders.py`（A 的重锁/事务边界）、`execution/service.py`（B 的 ref_price、C 的 cancel/replace 锁）。
- Specs：`order-execution`「Per-account execution isolation」增并发不丢更新要求；「Buying-power check」
  增 stop 买入按 gap-aware 上界预留；「Order cancellation」增并发终态唯一。
- 测试：并发交错（两 session）后 cash == 两笔 delta 之和；stop 买跳空上行不产生负现金；并发 cancel+触发
  终态唯一。
- 无 schema 迁移（仅查询加锁与定价式）。
- **依赖**：B 需与 `fix-stop-fill-gap-awareness`（成交价改 gap-aware）同批或之后落地，否则二者不一致。
