# Proposal

## Why

模拟盘的**入金/出金/重置读账户不加行锁**：`_get_owned_account` 用 `get_for_user(...)` 默认 `for_update=False`，随后在 Python 里读-改-写余额并提交。所有成交路径都锁账户（`orders.py:51-53`、`strategy/runner.py:826-828`、`execution/stop_sweeper.py:122`），唯独这三处不锁；Postgres READ COMMITTED 下与成交并发即丢更新，余额与流水对不上。

事实链（`fd-paper-trading/src/fd_paper_trading/`）：

- `api/routes/accounts.py:33-40` `_get_owned_account`：`get_for_user(account_id, user_id)`，未传 `for_update`。
- `:89-94` deposit、`:106-108` reset：读账户 → `AccountService(...).deposit/reset` → `session.commit()`。
- `accounts/service.py:67-82` deposit：`new_balance = account.cash_balance + amount; account.cash_balance = new_balance`（纯内存读改写）。
- `accounts/service.py:106-149` reset：先按成本价把持仓折回现金、清 lot，再 `account.cash_balance = target`。
- `persistence/repositories.py:98-110`：`for_update` 参数存在且注释明说用于「no lost cash/position updates」，调用方没用。
- 成交路径确有锁：`api/routes/orders.py:51-53` 等。

**失败场景**（Postgres）：现金 10000。
1. BUY 成交 8002.50，持 `FOR UPDATE`，提交 `cash=1997.50`，写 `BalanceTransaction -8002.50`。
2. 并发的 deposit +5000 在步骤 1 提交前普通 SELECT 读到 10000，算 15000，后提交。
3. 最终 `cash_balance=15000`（应为 6997.50），8002.50 扣款被覆盖；两条流水 `-8002.50` 与 `+5000` 之和 ≠ 账户余额。

reset 同型，且会更糟：它把持仓按成本折回现金并清零，若与成交交错，可把刚成交的现金/持仓一起抹掉。

**测试绿在 SQLite**：`tests/test_accounts.py:44`、`tests/unit/test_account_service.py:54` 只断言顺序入金算术；SQLite 的 `FOR UPDATE` 是 no-op，并发路径从未被真实拨动。`tests/test_ledger_locking_and_gap_buying_power.py` 只断言订单/撮合锁，不含 deposit/reset。

## What Changes

- **写余额即锁行。** deposit / withdrawal / reset SHALL 以 `for_update=True` 读取账户（或等价行锁），并在同一事务内完成读改写；MUST NOT 在未加锁的账户对象上提交余额。
- **不变量。** 每次余额变更后 SHALL 保持 `Σ BalanceTransaction.amount == cash_balance`（初始/重置基准纳入），并补一条断言或可查询的校验。
- **并发自证。**
  1. 在 Postgres（或可模拟行锁的会话）上并发「成交扣款 + 入金」⇒ 最终余额等于两者顺序执行的正确值（10000-8002.50+5000=6997.50），流水之和与余额一致；旧实现丢扣款 ⇒ 红。
  2. 并发「成交 + reset」⇒ reset 之后余额=目标值，且提交顺序决定的结果自洽，无中间态残留。
  3. 顺序 deposit/withdraw 算术不变（正例）。
  4. 仓库层断言：deposit/reset 调用 `get_for_user(..., for_update=True)`（SQLite 下也能断言）。
- **不改**：成交撮合、T+1、手续费；reset 按成本价平仓的既有口径（另议市价平仓）。

非目标：不引入分布式锁；不改账户 schema。

## Capabilities

### Modified Capabilities

无 spec 行为变更（`skip_specs: true`）：`paper-account` 已要求「余额变更串行、流水可对账」；本 change 补上三处漏锁。

## Impact

- `api/routes/accounts.py`：deposit/reset 的账户读取加 `for_update=True`。
- `accounts/service.py`：确认写路径在锁内；补不变量断言（可选）。
- 测试：新增并发/锁断言；顺序用例保持。
- 不在本 change 内：成交路径（已锁）、平仓价格口径。

## 证据

- `sed -n '33,108p' src/fd_paper_trading/api/routes/accounts.py`
- `sed -n '60,150p' src/fd_paper_trading/accounts/service.py`
- `sed -n '98,112p' src/fd_paper_trading/persistence/repositories.py`
- `sed -n '48,56p' src/fd_paper_trading/api/routes/orders.py`
