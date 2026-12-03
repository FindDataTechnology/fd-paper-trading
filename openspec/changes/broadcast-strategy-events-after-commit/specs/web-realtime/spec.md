# web-realtime Specification (delta)

## ADDED Requirements

### Requirement: 策略事件在事务提交后广播

策略运行器产生的实时事件（`strategy_event`，如「已下单」「信号被拒」）SHALL 在其所属数据库事务
**成功提交之后**才广播给客户端 API，MUST NOT 在提交前推送。事务失败或回滚时 MUST NOT 广播该事务内的
事件——否则客户端会看到「已下单」而随后的 REST 查询里没有这笔单。这与订单路由与止损扫描的
commit-then-broadcast 一致。

#### Scenario: 回滚的事件不广播

- **WHEN** 一个 tick 在订单落库后、事务提交时失败回滚
- **THEN** 该 tick 内产生的 `strategy_event` MUST NOT 到达 WS 客户端

#### Scenario: 提交后广播且 REST 可见

- **WHEN** 一个 tick 成功提交（含新订单）
- **THEN** 对应的「已下单」事件在提交后到达客户端，且此时经 REST 能查到该订单

#### Scenario: 顺序不变

- **WHEN** 一个 tick 产生多条事件
- **THEN** 广播顺序与事件产生顺序一致
