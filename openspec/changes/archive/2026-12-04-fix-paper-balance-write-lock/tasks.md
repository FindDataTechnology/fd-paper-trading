# Tasks

> 前提已在 2026-12-04 取证。修在 `fd-paper-trading/src/fd_paper_trading/`。

## 0. 取证

- [x] 0.1 `api/routes/accounts.py:33-44` ⇒ `_get_owned_account` 原未传 for_update（已加 `for_update` 参数）。
- [x] 0.2 `api/routes/accounts.py:94-118` ⇒ deposit/reset 读-改-commit；现以 `for_update=True` 读。
- [x] 0.3 `accounts/service.py:67-82,106-149` ⇒ 纯内存读改写，现全部发生在行锁内。
- [x] 0.4 `persistence/repositories.py:98-116` ⇒ `for_update` 语义与注释（已有能力，调用方缺）。
- [x] 0.5 `api/routes/orders.py:50-56` ⇒ 成交路径已锁（对照）。

## 1. 实现

- [x] 1.1 deposit/withdrawal/reset 读账户用 `for_update=True`。
- [x] 1.2 写路径与 `session.commit()` 在同一会话、同一事务；锁外不改余额。
- [x] 1.3 不变量 `Σ BalanceTransaction.amount == cash_balance` 由 `tests/test_accounts.py::test_ledger_sum_equals_cash_after_money_writes` 断言。
- [x] 1.4 shortcut 注释已写在 `_get_owned_account`：SQLite 的 FOR UPDATE 是 no-op，锁语义只在 Postgres 生效。

## 2. 负例 / 正例

- [~] 2.1 并发成交+入金：本地无 Postgres harness（`tests/conftest.py` 全 SQLite），未跑真实双会话；以 2.3 的调用签名断言覆盖契约，真并发待 PG 环境复验。
- [~] 2.2 并发成交+reset：同上（同一条锁契约）。
- [x] 2.3 `test_deposit_and_reset_lock_the_account_row`：断言两次写路径都以 `for_update=True` 取账户（SQLite 可跑）。
- [x] 2.4 顺序 deposit/withdraw/reset 算术不变：`test_deposit_and_withdrawal`、`test_account_reset`、`test_ledger_sum_equals_cash_after_money_writes` 全绿。
- [x] 2.5 旧实现红：回退 `accounts.py` 后 `test_deposit_and_reset_lock_the_account_row` FAILED（`seen == [False, False]`），恢复后 PASS。

## 3. 回归与交付

- [x] 3.1 `tests/test_accounts.py` 12 passed。
- [x] 3.2 只跑受影响单文件（8GB 规则）。
- [x] 3.3 勾选与证据写回，交接 finddata-4a。
