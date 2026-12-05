# Proposal

## Why

Weight 轨的 walk-forward 在记录里写着「已启用费用」，实际回放**完全没把费用模型传进去**，收益是零成本的。

事实链：

- 路由确实把费用传给了 walk-forward：`api/routes/strategies.py:546-549` `run_walk_forward_weight(..., costs=cost_model)`。
- `walk_forward.py:302-304` 调 `replay_weights(spec, segment_bars, running_cash)`——**没有 `costs=`**；而 `replay_weights` 本身接受 `costs`（`weight_backtester.py:335`）。
- 路由随后仍记录 `run.cost_config = cost_model.to_dict() if cost_model.enabled else None`（`:553`），并强制 `run.cost_summary = None`（`:554`）——记录说费用开了，数字是零成本。

**失败场景（已用仓内代码实测）**：同一 universe/bars，`CostModel(enabled=True)`：
```
replay_weights no-cost final_equity: 165420.3
replay_weights with cost final_equity: 165274.2906   (total_fees 37.57)
walk-forward no-cost final_equity:   165420.3
walk-forward with cost final_equity: 165420.3   identical stats
```
用户对 WeightSpec 开启费用后拿到的是零成本数字，运行记录却声称 `cost_config.enabled=true`。这是「记录与计算不一致」的产品正确性问题，尤其影响把回测收益当决策依据的投研/策略包。

**测试缺口**：`tests/unit/test_weight_backtester.py:454` 调 `run_walk_forward_weight` 时**不传 `costs`**；现有费用测试只覆盖 `replay_weights` 直调（`test_backtest_v2.py:190-260`）。这条接线从未被行使。

## What Changes

- **把费用模型穿过 weight walk-forward。** `walk_forward.py` 的 `replay_weights(...)` 调用 SHALL 传入 `costs=costs`，与 `replay_weights` 既有参数一致；每个窗口的回放都应用同一费用模型。
- **把费用汇总带回运行记录。** `WalkForwardResult` SHALL 携带各窗/合并的 `cost_summary`（费用总额、明细口径与 `replay_weights` 一致）；`api/routes/strategies.py:554` MUST NOT 再强制 `run.cost_summary = None`，应写入实际汇总。
- **记录与计算一致。** 当 `cost_config.enabled=true` 时，运行的收益/权益必须反映费用；若某窗口因数据/配置无法应用费用，MUST 在 `cost_summary`/运行 detail 里显式说明，不得静默按零成本。
- **补负例自证。** 同一 bars/universe，`CostModel(enabled=True)` 走 `run_walk_forward_weight`：断言 `final_equity` 低于无费用版本、`cost_summary.total_fees > 0`；旧实现两者相同且 `cost_summary=None` ⇒ 必红。再断言 `run.cost_config.enabled=true` 时 `run.cost_summary` 非空。
- **回归：** 无费用模型（`costs=None`/disabled）的 walk-forward 数字逐字节不变；单窗 `replay_weights` 的费用测试不变。

非目标：不改费用模型本身/费率；不改单窗回测；不改图表；不改历史运行记录（只新运行正确）。若 `WalkForwardResult` 加字段，保持向后兼容（旧消费者可忽略）。

## Capabilities

### Modified Capabilities

无 spec 行为变更（`skip_specs: true`）：`strategy-backtest`/`cost-model` 既有契约要求「启用费用则收益扣除费用、记录与计算一致」；本 change 是修接线，不改契约。

## Impact

- `fd-paper-trading/src/fd_paper_trading/strategy/walk_forward.py`：`replay_weights(..., costs=costs)`；`WalkForwardResult` 加 `cost_summary`（或等价字段）。
- `fd-paper-trading/src/fd_paper_trading/api/routes/strategies.py`：写入实际 `cost_summary`，不再强制 None。
- `fd-paper-trading/tests/unit/test_weight_backtester.py`：带费用的 walk-forward 负例；旧实现先红。
- 发版：`fd-paper-trading` 镜像/包；上产后用一次启用费用的 WeightSpec walk-forward 验证 `final_equity` 与 `cost_summary`。
- 不在本 change 内：费用模型、单窗回测、图表、历史运行。
