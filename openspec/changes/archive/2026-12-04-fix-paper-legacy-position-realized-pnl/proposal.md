# Proposal

## Why

对**没有 lot 记录的存量持仓**卖出时，已实现盈亏被写成 0：`realized` 初始化为 `Decimal(0)`，只有「SELL 且有 lots」分支才计算；`_update_position` 的均价回退公式只在 `realized is None` 时执行，于是实盘算出的 `(price-avg)×qty` 被 0 顶掉。现金正确，但 Fill/Position 的 `realized_pnl` 少记、策略复盘与收益曲线失真。

事实链（`fd-paper-trading/src/fd_paper_trading/execution/service.py`）：

- `:761` `realized = Decimal(0)`。
- `:762-778` 仅 `side == SELL and lots` 时用 FIFO 计算（`consume_fifo`）。
- `:789-798` 传 `realized` 给 `_update_position`。
- `:876-884` `_update_position`：`if realized is None: realized = (price - old_avg) * closing * ...`；传 0 时整段跳过，`position.realized_pnl += 0`。
- 存量持仓（无 lots）在 `:735` 处走「全可卖」分支（设计 D5 明确迁移兼容），即真实会进入此路径。

**失败场景**：迁移前账户持 100 股 @10（无 lot 行）。现价 12 卖出 100：现金 +1200 正确；`realized_pnl` 应为 200，实际记 0。日报/收益曲线少 200；随后若再做绩效归因，会把这段利润归到别处或丢失。

**测试绿在错误调用**：`tests/unit/test_position_math.py` 直接以 `realized=None` 调 `_update_position`，验证的是回退公式本身；真实调用方 `_apply_fill` 永远传 0，二者从未对上。

## What Changes

- **无 lot 时走均价回退。** SELL 且无 lots 时，`realized` SHALL 为 `None`（交给 `_update_position` 的均价公式）或显式按 `(effective_price - avg_price) × qty` 计算（含/不含费用口径须与有 lot 路径一致并写清）。
- **Fill 与 Position 同源。** 落库的 `Fill.realized_pnl` 与 `Position.realized_pnl` 增量 MUST 一致，且对有/无 lot 两种路径同一口径。
- **补负例自证（旧实现必红）：**
  1. 100 股 @10、无 lot，@12 全卖 ⇒ `realized_pnl == 200`（减费用若有）；旧实现 0 ⇒ 红。
  2. 部分卖出 50 ⇒ 100；Position 与 Fill 数值一致。
  3. 有 lots 的卖出路径数值不变（正例）。
  4. 买入路径 `realized_pnl == 0` 不变（正例）。
- **不改**：FIFO 消耗、lot 成本包含买方佣金的口径、现金/持仓数量。

非目标：不补历史已写错的 Fill（可另做数据修复）；不改 T+1。

## Capabilities

### Modified Capabilities

无 spec 行为变更（`skip_specs: true`）：`paper-pnl` 已要求「已实现盈亏按成交口径可核对」；本 change 修存量持仓这一条路径。

## Impact

- `execution/service.py` `_apply_fill`：无 lot 卖出时的 `realized` 取值。
- 测试：`tests/unit/test_position_math.py` 增加从 `_apply_fill` 走的用例；旧实现先红。
- 不在本 change 内：历史 Fill 修正、市价重估。

## 证据

- `sed -n '755,800p;870,890p' src/fd_paper_trading/execution/service.py`
- `sed -n '725,742p' src/fd_paper_trading/execution/service.py`（无 lot 全可卖分支）
