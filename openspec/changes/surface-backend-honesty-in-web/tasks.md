# Tasks

## 1 · Dashboard 分币种权益

- [ ] 1.1 `web/src/api/types.ts::AccountSummary` 补 `equity_by_currency: Record<string,string>` 与
      `multi_currency: boolean`。
- [ ] 1.2 `Dashboard.tsx`：移除 `cash + Σ qty*mark` 单一总额；`multi_currency=true` 时按
      `equity_by_currency` 分桶渲染（每桶标币种），`false` 时保留单币种 indicative 展示。
- [ ] 1.3 确认不再出现任何跨币种的单一权益数字。

## 2 · 拒绝原因

- [ ] 2.1 `OrdersList.tsx`：对 `status=REJECTED` 行显示 `reject_reason`（副行或 title）。

## 3 · Spec

- [ ] 3.1 `web-accounts` 增：多币种账户按币种分桶展示权益，MUST NOT 合成为单一总额。
- [ ] 3.2 `web-order-entry` 增：`REJECTED` 订单 SHALL 显示后端返回的 `reject_reason`。

## 4 · 测试与验收

- [ ] 4.1 USD 账户持 CNY 标的 → Dashboard 显示 USD 与 CNY 两桶权益、无单一相加值。
- [ ] 4.2 单币种账户 Dashboard 展示不变（回归）。
- [ ] 4.3 一笔被拒订单 → 列表显示其 reject_reason 文本。
