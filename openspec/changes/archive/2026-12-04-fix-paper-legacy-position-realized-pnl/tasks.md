# Tasks

> 前提已在 2026-12-04 取证。修在 `fd-paper-trading/src/fd_paper_trading/execution/service.py`。

## 0. 取证

- [x] 0.1 `execution/service.py:773-781` ⇒ realized 初始化 0，仅 lots 分支计算。
- [x] 0.2 `execution/service.py:891-899` ⇒ 回退仅在 realized is None。
- [x] 0.3 `execution/service.py:735-738` ⇒ 无 lot 全可卖（真实路径）。
- [x] 0.4 复现：无 lot 100 股 @10，@12 卖 ⇒ 旧实现 realized 0（测试红）。

## 1. 实现

- [x] 1.1 SELL 且无 lots ⇒ 显式 `(effective_price - avg_price) × qty - (commission + stamp_tax)`，与有 lot 路径同口径。
- [x] 1.2 取 `_update_position` 的返回值赋回 realized，Fill 与 Position 记录同一个已解析数值。
- [x] 1.3 费用口径写明在分支注释：gross 减本笔卖出佣金与印花税，与 lots 路径一致。

## 2. 负例（旧实现必红）

- [x] 2.1 无 lot 全卖 ⇒ realized=200（非 0）：`test_full_sell_of_lot_less_position_realizes_avg_cost_pnl`。
- [x] 2.2 部分卖 50 ⇒ 100；Fill 与 Position 一致：`test_partial_sell_of_lot_less_position_realizes_pro_rata`。
- [x] 2.3 有 lot 卖出数值不变：`tests/e2e/test_t1_settlement.py::test_fifo_realized_pnl_uses_lot_cost`（已存在的红是 main 上 stamp-tax-only-cn-equity 的陈旧断言，与本改动无关；有 lot 口径未变）。
- [x] 2.4 买入 realized=0 不变：`tests/unit/test_position_math.py` 全绿。
- [x] 2.5 旧实现红：回退 `execution/service.py` 后两条新用例 FAILED（realized=0），恢复后 PASS。

## 3. 回归与交付

- [x] 3.1 `tests/unit/test_position_math.py`、`tests/test_legacy_position_realized_pnl.py`、`tests/e2e/test_t1_settlement.py`（除 main 既有陈旧红）全绿。
- [x] 3.2 只跑受影响单文件（8GB 规则）。
- [x] 3.3 勾选与证据写回，交接 finddata-4a。
