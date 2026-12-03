# Tasks

## 1 · MCP 工具面

- [x] 1.1 `mcp/server.py::run_backtest` 增可选参数 `walk_forward: dict | None`（含
      `train_window/test_window/step`）、`param_grid: dict | None`、`sort_by: str | None`；
      仅在非 None 时写入 payload（对照既有 `cost_model`/`risk` 的缺席语义）。
- [x] 1.2 更新 `run_backtest` docstring，说明三窗/网格/排序与服务端同语义、向后兼容。
- [x] 1.3 新增 `compare_runs(run_id, other_run_id)` 工具，`GET /strategy-runs/{a}/comparison/{b}`，
      原样返回；404/400 转 ToolError，`comparable: false` 原样透传不转异常。
- [x] 1.4 `tool-surface.json` 登记 `compare_runs` annotations（readOnly=true/ idempotent=true），
      更新工具清单与 `run_backtest` 注解。
- [x] 1.5 新增 `get_strategy_catalog()` 工具，调 `/strategy-catalog`，返回 `templates` /
      `spec_kinds` / `weight_track`；`list_strategy_templates` docstring 指向它。登记 annotation
      （readOnly=true）。

## 2 · Web 面板

- [x] 2.1 `web/src/api/types.ts::BacktestRequest` 补 `walk_forward?`/`param_grid?`/`sort_by?`。
- [x] 2.2 `BacktestPanel.tsx` 增默认折叠「高级」区：walk-forward 开关 + 三窗、参数网格、基准、
      排序键；仅填写时提交。
- [x] 2.3 新增「比较两次运行」入口：选两条 run → 调比较 → 渲染 `comparable` / 差异清单 /
      统计差值；不可比时只显示原因，不显示并排统计。

## 3 · 测试与验收

- [x] 3.1 MCP：`run_backtest` 传 `walk_forward`/`param_grid` 后服务端 run 的
      `walkforward_windows` / `param_grid` 非空；不传时 payload 不含这些键（断言向后兼容）。
- [x] 3.2 MCP：`compare_runs` 对成本不同的两次运行返回 `comparable: false` 且差异含 `cost_model`、
      无统计差值字段；对 run 不存在返回 ToolError。
- [x] 3.3 Web：面板提交含 walk-forward/网格字段；比较入口渲染可比与不可比两态。
- [x] 3.4 MCP：`get_strategy_catalog` 返回含 `spec_kinds` 三项（含 `weight`）与 `weight_track`
      元数据；一个 LLM/调用方据它可构造 weight spec（断言 catalog 不缺 weight 轨——即 spec
      `strategy-management`「Weight track surface is queryable」在 MCP 面的落地）。
- [~] 3.4 端到端（真身份，遵 CLAUDE.md）：对话经 MCP 发起一次 walk-forward 回测 + 比较两条运行，
      `mcp__` 实调可见；Web 面板发起一次参数网格回测并看到矩阵。
      —— 待出片后 ego 测 — 需 `fd-build-channel` 判路并发布镜像，属上线动作，需用户批准。
      代码与单测均已完成（`a790183`：4 个新 MCP 往返、13 注解臂、`selfcheck_surface.py` PASS 22、web `tsc` rc=0）。
