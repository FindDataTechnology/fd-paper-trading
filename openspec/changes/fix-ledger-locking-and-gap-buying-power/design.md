# Design

## D1 · A 的症状是「陈旧 ORM 对象整列回写」，不是缺锁本身

`expire_on_commit=False` 让 commit 后对象仍持有旧值。下单路径 commit 后复用该 `account` 做止损评估，
任何后续 `account.cash_balance += …` 都基于陈旧基数整列 UPDATE，覆盖并发提交。修法对齐 sweep：
评估前 `session.get(Account, id, with_for_update=True)` 重取（重新读库 + 加锁）。这才是"读到最新 + 锁住"。
不采用「把评估移进 commit 之前」是因为设计有意让止损 fill 在**独立事务**提交（见 orders.py 现有注释），
改变事务边界会牵动 broadcast 时机——重锁是更小、更局部的改动。

## D2 · B 必须与 gap-aware 成交价同源

买入力检查的本质是「预留 ≥ 最坏成交额」。stop 触发后成交价是 `max(stop, ask)`，所以预留也必须按
`max(stop, ask)` 算，否则跳空上行的买 STOP 一定透支。此条与 `fix-stop-fill-gap-awareness` 是同一
枚硬币的两面：那边定成交价、这边定预留，二者必须同批或先后紧邻落地。若只改成交价不改预留，会**新增**
负现金路径——所以本 change 明确列为 stop-fill 的依赖项。

**同一 `ask` 字段**：预留（`_check_buying_power`）与成交（fill_engine STOP 分支）必须读**同一个 quote
字段**——买用 `quote.ask`、卖用 `quote.bid`——否则又回到"同一语义两套价"。若 stop-fill 实现时换了
报价源/字段名，本 change 的 ref_price 要跟着用同一个，不允许各取一套。这是上一轮 `fix-stop-fill`
所修缺陷（手工 vs overlay 两套价）的同一形态，不得重蹈。

## D3 · C 的并发终态靠行锁收敛

cancel 与 sweep 触发都读-改同一 Order 行。给两条路径的 Order 读取加 `with_for_update`，让它们串行：
先拿锁者定终态，后到者看到 CANCELLED 或 FILLED 后按现有状态机不再动作。不需要新状态，只补锁。

## 风险

- 加锁会改变并发时序，可能让某些路径等待更久；纸面量级下可接受。
- B 的 `max(stop, ask)` 在 ask 远高于 stop 时会显著提高买 STOP 的现金门槛——这是**正确**的（钱不够就不该
  挂得起那笔单），但既有"以为能挂"的用例会变。
- 本机无 Postgres 并发测试环境，并发验收可能需 CI 或明确标注单 session 交错模拟。
