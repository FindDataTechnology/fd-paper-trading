# Design

## D1 · 后端已经诚实，前端不要自作聪明合成

`accounts/service.summary()` 已经返回 `equity`（仅账户币种桶）、`equity_by_currency`、`multi_currency`
三个字段，且 `valuation.py` 明确禁止隐含汇率。前端 Dashboard 自己另算一个 `cash + Σ qty*mark` 是
**重复实现了后端故意不做的换算**。修法不是「前端也算汇率」（那还是编造），而是消费后端给的分桶真相：
`multi_currency=true` 时按桶展示，`false` 时才用单桶的 indicative 数。

## D2 · 类型契约补齐是修的根

`AccountSummary` 类型缺 `equity_by_currency`/`multi_currency` 是前端看不到真相的根因——先补类型，
再改渲染。否则类型系统会诱导后续维护者继续自算。

## D3 · 拒绝原因是后端已有的事实，不是新增能力

`OrderOut.reject_reason` 已在 api 里，只是没显示。把已有事实呈现出来是正确性修复，不是新功能——
一行副文本或 title 即可。

## 风险

- 分币种展示需要 UI 布局调整（多桶列表 vs 单数字），改动比"加一行"大，但比"编造汇率"正确得多。
- 单币种账户的展示路径必须保持现状，不能因修多币种而回归。
