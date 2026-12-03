# web-order-entry Specification (delta)

## ADDED Requirements

### Requirement: 拒绝原因对可见

订单列表 SHALL 对 `status=REJECTED` 的订单显示后端返回的 `reject_reason`（副行或悬浮提示），
使调用方能看到被拒的具体原因（买力不足 / 可卖数量不足 / 币种不符等），MUST NOT 只显示裸的
`REJECTED` 状态而不给原因。

#### Scenario: 被拒订单显示原因

- **WHEN** 一笔因 `insufficient_buying_power` 被拒的订单出现在列表
- **THEN** 该行显示后端 `reject_reason` 的文本

#### Scenario: 正常订单不受影响

- **WHEN** 订单状态为 `FILLED` / `OPEN`
- **THEN** 列表展示与改动前一致
