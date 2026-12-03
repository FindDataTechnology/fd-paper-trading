# Design

## D1 · 只接线，不新建能力（reuse REST）

MCP 与 Web 都转调既有 REST 端点，不在各自层重算或缓存。`run_backtest` 把新字段原样放进
`POST /backtests` 的 payload；`compare_runs` 直接 `GET /strategy-runs/{a}/comparison/{b}` 并原样返回。
理由：比较语义（`comparable: false` + 逐维度差异 + 不返回统计差值）与 walk-forward 切窗纪律都已在
服务端与 spec `run-performance-comparison` / `strategy-walkforward` 中实现并测试；客户端复制一份
就会漂移，且违反「服务端是唯一裁决者」。

## D2 · 缺席 ≠ 显式默认（沿用 cost_model/risk 快照规则）

`run_backtest` 对 `walk_forward`/`param_grid`/`sort_by` 采「仅在显式给出时塞进 payload」，
与既有 `cost_model`/`risk` 一致（`routes/strategies.py` 注释：路由层把「没有这个字段」与
「显式 enabled」当两个不同事实）。这样既有调用方行为逐字节不变（向后兼容 spec scenario 已覆盖）。

## D3 · compare_runs 是可判失败的显式工具，不返回空表

`comparable: false` 是一等答案，不是错误。工具 MUST 原样透传 `comparable` 与差异清单，
MUST NOT 把不可比转成异常或空统计——那会被读成「比较过且一致」（spec `run-performance-comparison`
「没有统计的运行不可比」场景明确禁止）。只有当 REST 返回 404（run 不存在）或 400（不同策略）时，
工具才抛 ToolError。

## D4 · Web 高级区默认折叠

walk-forward/参数网格对多数用户是新概念。放进默认折叠的「高级」区，标量回测（start/end/cash）
的默认路径一字不变；参数网格数量上限（`DEFAULT_PARAM_GRID_LIMIT`）仍由服务端在请求时拒绝，
面板只做本地提示不重复实现闸。

## 风险

- 参数网格组合爆炸由服务端 `grid_size > limit` 拒绝（400），面板捕获该错误文案展示即可，不在前端
  重算上限。
- walk-forward 三窗必须是严格有序且能切出窗口，服务端已拒绝非法窗口（`strategy-walkforward`
  「窗口不可切出时拒绝」），面板透传错误。
