# Proposal

## Why

Walk-forward 回测、参数网格扫描、基准对比、跨运行比较**四项能力在 REST 层已完整实现**：
`POST /api/v1/strategies/{id}/backtests` 接受 `walk_forward_enabled` / `train_window` /
`test_window` / `step` / `param_grid` / `sort_by`（`api/routes/strategies.py:790-806`，引擎见
`strategy/walk_forward.py` 与 `strategy/run_comparison.py`），`GET /api/v1/strategy-runs/{a}/comparison/{b}`
返回可比判定与逐字段差值（`routes/strategies.py:892`，spec `run-performance-comparison` 已入库）。
这些能力带 spec、带测试、带成本模型与不可比语义。

但**对话与 Web 两个用户入口都摸不到它们**：

- MCP `run_backtest`（`mcp/server.py:489`）只有 `start/end/initial_cash/risk/cost_model/benchmarks`
  ——`train_window/test_window/step/param_grid/sort_by` 全部缺席，且**没有**任何 `compare_runs` 工具
  （`grep compare mcp/server.py` 为空）。
- Web 回测面板 `BacktestPanel.tsx` 的 submit 只发 `{start,end,initial_cash}`（`web/src/api/types.ts:284`
  的 `BacktestRequest` 只有 3 字段），面板能**展示** walk-forward 结果却**不能发起**。

后果：路线图 P1「从一句话策略到模拟盘，全程不离开对话」落空——用户/AI 在对话里无法做参数扫描、
walk-forward、基准对比，也无法比较两次运行是否同一实验。这正是「模拟交易可比性」的核心动作，
而非锦上添花。是**已建≠可达**的接线缺陷，不是能力缺失。

同根的第二处「能力在、用不到」：spec `strategy-management` 第 51 行明确「catalog SHALL be
queryable via API **so UIs and LLM tools** can render/fill parameters」，且 scenario「Weight track
surface is queryable」。REST 有 `/strategy-catalog`（含三种 spec kind + weight 轨元数据，
`routes/strategies.py:264`），但 MCP `list_strategy_templates`（`mcp/server.py:394`）只调
`/strategy-templates`（只回 5 个模板）。于是 LLM 看不到 weight 轨，曾据此把
`backtest.executable=false` 写进因子选股套件产物（`openspec/changes/archive/.../factor-selection/tasks.md`
5.3：报"模板清单无权重模式"）——这是**违反既有 spec 的真实下游失败**，不是新能力。

## What Changes

- MCP 新增 `get_strategy_catalog` 工具，调 `/strategy-catalog`，返回 `templates` + `spec_kinds` +
  `weight_track` 元数据；`list_strategy_templates` 保留（既有消费者不变），其 docstring 指向 catalog。
- MCP `run_backtest` 增可选参数 `walk_forward: {train_window, test_window, step}`、
  `param_grid: dict`、`sort_by: str`；仅在显式给出时进 payload（与 `cost_model`/`risk` 同样的
  「缺席 ≠ 显式默认」快照规则）。返回契约不变：仍是 QUEUED 的运行，结果经 `get_strategy_run` 读。
- MCP 新增 `compare_runs(run_id, other_run_id)` 工具，转调既有 REST 比较端点，原样返回
  `comparable` / 差异清单 / 统计差值——不本地重算、不吞掉 `comparable: false`。
- `tool-surface.json` 登记 `compare_runs` 的 annotations，`run_backtest` 的 docstring/annotation 随
  参数更新（readOnly=false 不变）。
- Web `BacktestPanel` 增「高级」折叠区：walk-forward 开关 + 三窗字段、参数网格、基准、排序键；
  `BacktestRequest` 类型补齐对应可选字段；新增「比较两次运行」入口（选择两条 run 触发比较并渲染
  可比/不可比结果）。

## Impact

- `src/fd_paper_trading/mcp/server.py`：`run_backtest` 扩参 + 新增 `compare_runs` + 新增
  `get_strategy_catalog`。
- `tool-surface.json`：新工具 annotation + 工具清单。
- `web/src/api/types.ts`、`web/src/components/BacktestPanel.tsx`（及其子组件）、比较入口组件。
- Specs：`mcp-tool-surface`（工具清单增 `compare_runs`，`run_backtest` 能力声明）、`web-charts`
  （面板可发起扫描与比较）。
- 无 schema 变更、无引擎变更——纯接线。MCP 与 Web 复用既有 REST 契约，服务端行为零变化。
- 测试：`tests/`（MCP 工具面：新参数透传、compare_runs 透传不可比）、`web` Vitest（面板提交含新字段、
  比较结果渲染）。
