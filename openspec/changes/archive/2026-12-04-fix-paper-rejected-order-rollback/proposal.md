# Proposal

## Why

策略 runner 对**被拒绝的订单仍留下 `PENDING` 行**：`place_order` 先 `add + flush` 订单（`status=PENDING`），再算/应用成交；`_apply_fill` 因 T+1/超卖抛 `OrderRejected` 时没有回滚，runner 捕获后只记拒绝事件并 `continue`，最后统一 commit，把这行从未成交的 PENDING 订单永久落库。它占着 `max_open_orders` 和当日单数上限。

事实链（`fd-paper-trading/src/fd_paper_trading/`）：

- `execution/service.py:246-247`：`Order(status=PENDING)` → `session.add(order)` → `await session.flush()`。
- `:254-258` 调 `_apply_fill`；`:733-741` 抛 `OrderRejected("insufficient_position")`（同日买卖 T+1、超卖）。
- `place_order` 无 savepoint/回滚；异常原样上抛。
- `strategy/runner.py:1020-1039`（权重路径 `:1612-1624` 同型）捕获 `OrderRejected`、记事件、`continue`；外层 `_commit_and_broadcast`（`:974`/`:1211`）提交整个会话。
- `persistence/models.py:64-68` `ACTIVE_ORDER_STATUSES` 含 `PENDING` ⇒ `list_active_for_account` 与其上的开单上限把它算作活跃。

**失败场景**：某日 on_bar 同时出 BUY 10 与 SELL 10。BUY 成交后 lot `opened_on=当日`；SELL 的 `_apply_fill` 算出 `sellable=0`（`lots.py:51-65`）并抛拒绝（`service.py:736`）。runner 记一条 rejection，随后提交 —— 但 SELL 订单行已在 flush 时入库且仍是 `PENDING`。`GET /orders` 出现一笔永不成交的卖单；它永久占用一个开单名额，达到 `max_open_orders` 后后续真实信号被判「达到上限」，每日单数上限同理。

**测试缺口**：`tests/e2e/test_strategy_paper_runs.py:265` 只覆盖「日上限拒绝」——那条在 `place_order` 之前拦截，本就没有行；`tests/unit/test_weight_runner.py:13` 注释写明意图但没驱动「flush 之后被拒」的路径。

## What Changes

- **拒绝即无行。** `place_order` 中订单行与成交应用 SHALL 处于同一原子边界（savepoint/嵌套事务）；`_apply_fill` 抛 `OrderRejected` 时 MUST 回滚该订单行及其部分成交/持仓/现金改动，最终 MUST NOT 留下任何该订单的行。
- **runner 语义一致。** 拒绝事件与 `order_intents(outcome=rejected, order_id=None)` 照旧记录；被拒信号 MUST NOT 计入开单数/日单数。
- **补负例自证（旧实现必红）：**
  1. 同日 BUY 10 成交后 SELL 10 被 T+1 拒 ⇒ 订单表无该 SELL 行、无部分成交、无持仓/现金变动；旧实现留 PENDING ⇒ 红。
  2. 超卖被拒 ⇒ 同样无行。
  3. `max_open_orders=1` 时先一笔被拒、再一笔正常信号 ⇒ 第二笔成功（名额未被幽灵单占用）。
  4. 正常成交路径行/成交/持仓不变（正例）。
- **不改**：T+1/可卖逻辑、撮合价格、拒绝原因文案、事件记录格式。

非目标：不改订单状态机；不清理历史幽灵单（可留后续 data fix）。

## Capabilities

### Modified Capabilities

无 spec 行为变更（`skip_specs: true`）：`paper-order-lifecycle` 已要求「未接受的订单不得进入活跃订单集」；本 change 让拒绝路径满足它。

## Impact

- `execution/service.py`：`place_order` 的原子边界与回滚。
- `strategy/runner.py`：确认拒绝后无残留（通常无需改，若 commit 方式影响则调整）。
- 测试：新增「flush 后拒绝无行」负例；旧实现先红。
- 不在本 change 内：历史数据清理、开单上限口径。

## 证据

- `sed -n '240,262p;725,742p' src/fd_paper_trading/execution/service.py`
- `sed -n '1018,1042p' src/fd_paper_trading/strategy/runner.py`
- `sed -n '60,70p' src/fd_paper_trading/persistence/models.py`
- `sed -n '260,270p' tests/e2e/test_strategy_paper_runs.py`
