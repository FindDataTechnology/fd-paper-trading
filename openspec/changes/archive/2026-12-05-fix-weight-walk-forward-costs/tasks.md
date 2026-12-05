# Tasks

> 前提已在 2026-12-04 用仓内代码实测。修在 `fd-paper-trading`。

## 0. 取证

- [x] 0.1 `sed -n '540,558p' …strategies.py` ⇒ 传 `costs` 但 `cost_summary=None`。 — 取证于旧实现（commit 8374c1e 前）。
- [x] 0.2 `sed -n '295,310p' …walk_forward.py` ⇒ `replay_weights` 未传 `costs`。 — 旧实现 `grep costs=costs` = 0。
- [x] 0.3 `replay_weights` 接受 `costs`（未变）。
- [x] 0.4 旧用例不含 `costs`；现 `test_walk_forward_weight_costs_reduce_equity_and_summarised` 已带 `CostModel(enabled=True)`。
- [x] 0.5 实测：旧实现 walk-forward 有/无费用 final_equity 相同；新实现有费用更低且 `cost_summary.total_fees>0`。

## 1. 接线

- [x] 1.1 `walk_forward.py:333` `replay_weights(…, costs=costs, …)`，每窗同一模型（commit f0f50e4）。
- [x] 1.2 `WalkForwardResult.cost_summary`（`walk_forward.py:69`）；各窗 `total_fees` 累加同源。
- [x] 1.3 `strategies.py:571` `run.cost_summary = wf_result.cost_summary`。
- [x] 1.4 费用模型在窗级统一透传；无费用/disabled 时 `cost_summary=None`（记录形状与升级前一致，不冒充「已启用」）。
- [x] 1.5 同上；用例断言无费用路径 `cost_summary is None`。

## 2. 负例（旧实现必红）

- [x] 2.1 用例 `test_walk_forward_weight_costs_reduce_equity_and_summarised`：新实现绿（final_equity 更低、total_fees>0、无费用 None）。
- [x] 2.2 路由写入 `wf_result.cost_summary`（`strategies.py:571`），与 walk-forward 汇总同一对象。
- [x] 2.3 全套 `tests/unit/test_weight_backtester.py` 21 passed（`FD_QUANT_REPO=~/finddata/fd-quant`）；无费用路径与单窗用例不变。
- [x] 2.4 红绿对照：把 `walk_forward.py` 换回 8374c1e 版本 → `test_walk_forward_weight_costs_reduce_equity_and_summarised` **FAILED**；换回新实现 → 21 passed。

## 3. 发版与自证

- [x] 3.1 已跑受影响单文件（21 passed），全量交 CI。
- [x] 3.2 镜像 `sha-85d573b`（ci 出片，`src/strategy/walk_forward.py` 与修复提交 f0f50e4 逐字节同）；ccr skopeo 实证 digest 存在，bump 后 pod 就绪（`fd-infra-deploy` 5e50b94a 之后 5227652b）。
- [x] 3.3 产线 pod 内实测（镜像 sha-85d573b）：无费用 final_equity=101122.2357，有费用=101115.6867（更低），cost_summary.total_fees=60.405199125；无费用路径 cost_summary=None。
- [x] 3.4 已在镜像注释与发布记录写明；历史运行不重算（本 change 只新运行正确）。

## 4. 交付

- [x] 4.1 本文件即证据回写。
- [x] 4.2 全链路已由本会话完成并上产；无需再交接。
