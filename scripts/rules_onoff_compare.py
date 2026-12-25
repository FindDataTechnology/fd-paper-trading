#!/usr/bin/env python3
"""规则层开/关对照报告（change ``backtest-ashare-rules`` 验收第 4 条）。

「同一策略开/关规则层，把成交笔数与净值差写进对照报告」——本脚本就是
那份对照报告的生成器：同一条确定性合成日线、同一 DCA 策略、同一成本模型，
只把 ``trading_rules`` 开关从关拨到开，把成交笔数 / 期末净值 / 费用 / 被拦信号
逐项对出来，写到 ``reports/rules-onoff-YYYY-MM-DD.md``。

为什么用合成日线而不是真实行情：这里要验的是**规则层本身**的边界行为
（涨停 / 停牌 / 整手 / 最低佣金 / 参与率上限），合成路径里每个规则都恰好
被踩到一次；真实行情里这些边界是偶发的，不能当判据。合成路径不联网、确定性，
脚本重跑逐字节一致（日期是写死的，不取 today）。

用法::

    uv run --no-sync python scripts/rules_onoff_compare.py            # 写默认报告
    uv run --no-sync python scripts/rules_onoff_compare.py --stdout   # 只打印
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path

from fd_paper_trading.marketdata.provider import Bar
from fd_paper_trading.strategy import (
    CostModel,
    TradingRules,
    build_evaluator,
    replay,
    validate_spec,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "reports" / "rules-onoff-2026-12-25.md"

SYMBOL = "600519.SH"  # 主板：默认涨跌幅 ±10%
INITIAL_CASH = Decimal("100000")
SPEC = {
    "kind": "template",
    "template": "dca",
    "symbol": SYMBOL,
    "params": {"interval_bars": 1, "quantity": 150},
}

#: (日期, 收盘, 成交量, 这根 bar 在规则开时的命中点)
#: 日期写死（非 today）：报告可复现，重跑逐字节一致。
PATH: list[tuple[str, str, int, str]] = [
    ("2026-12-01", "10.00", 10000, "基准日：150 股 → 整手取整 100 股；佣金 0.25 元 → 补到 5 元"),
    ("2026-12-02", "11.00", 10000, "昨收 10.00 → 涨停（+10.00%）→ 拦截 limit_up"),
    ("2026-12-03", "11.00", 300, "成交量 300 × 10% = 30 股 < 1 手 → 拦截 max_participation"),
    ("2026-12-04", "11.20", 0, "成交量 0 → 停牌 → 拦截 suspended"),
    ("2026-12-07", "11.50", 10000, "正常日：买 100 股"),
    ("2026-12-08", "11.00", 10000, "正常回落日（-4.35%，未触跌停）：买 100 股"),
    ("2026-12-09", "12.10", 10000, "昨收 11.00 → 涨停（+10.00%）→ 拦截 limit_up"),
    ("2026-12-10", "11.80", 20000, "正常日：买 100 股"),
]

RULES_ON = {
    "enabled": True,
    "lot_size": 100,
    "min_commission": "5",
    "max_participation": "0.1",
}
COST = {"enabled": True}

REASON_ZH = {
    "limit_up": "涨停（买单不成交）",
    "limit_down": "跌停（卖单不成交）",
    "suspended": "停牌（成交量 0）",
    "max_participation": "成交量参与率上限",
    "below_lot": "不足 1 手",
}


def build_bars() -> list[Bar]:
    out: list[Bar] = []
    for day, close, volume, _note in PATH:
        px = Decimal(close)
        d = date.fromisoformat(day)
        ts = int(datetime.combine(d, time.min, tzinfo=timezone.utc).timestamp())
        out.append(Bar(ts=ts, open=px, high=px, low=px, close=px, volume=Decimal(volume)))
    return out


async def run_once(rules: TradingRules | None):
    spec = validate_spec(SPEC)
    evaluator = build_evaluator(spec)
    costs = CostModel.from_mapping(COST)
    return await replay(
        build_bars(), evaluator, INITIAL_CASH, costs,
        rules=rules, symbol=SYMBOL,
    )


def _dec(v) -> Decimal:
    try:
        return Decimal(str(v))
    except Exception:
        return Decimal("0")


def _fmt(v) -> str:
    return f"{v:.2f}" if isinstance(v, Decimal) else str(v)


def _diff(on: Decimal, off: Decimal) -> str:
    d = on - off
    return f"{'+' if d > 0 else ''}{d:.2f}"


def render(off, on) -> str:
    lines: list[str] = []
    a = lines.append
    a("# 规则层开/关对照报告（change: backtest-ashare-rules）")
    a("")
    a("> **本文件由脚本生成，请勿手改** — 重跑 "
      "`uv run --no-sync python scripts/rules_onoff_compare.py` 覆盖。")
    a("")
    a("**问题**：同一条日线、同一策略、同一成本模型，只把 `trading_rules` 从关拨到开，成交笔数与净值差多少？")
    a("")
    a("**口径**：")
    a("")
    a(f"- 策略：DCA 模板，`symbol={SYMBOL}`，每 bar 买 150 股，初始资金 {INITIAL_CASH}")
    a("- 成本模型：启用（佣金 0.025% 双边、印花税 0.05% 仅卖出、滑点 5bps）")
    a(f"- 规则层（开）：`{RULES_ON}`；涨跌幅按代码板块推（600519 主板 ±10%）")
    a("- 行情：8 根确定性合成日线，只压规则边界**不代表真实行情**；规则关时全部关闭（旧行为）")
    a("")
    a("## 1. 行情路径与规则开时的命中点")
    a("")
    a("| 日期 | 收盘 | 昨收→涨跌幅 | 成交量 | 规则开时会发生什么 |")
    a("|---|---|---|---|---|")
    prev: Decimal | None = None
    for day, close, volume, note in PATH:
        px = Decimal(close)
        chg = f"{(px / prev - 1) * 100:+.2f}%" if prev else "—"
        a(f"| {day} | {close} | {chg} | {volume} | {note} |")
        prev = px
    a("")
    a("## 2. 对照结果")
    a("")
    so, sf = off.stats, on.stats

    def _num(v) -> Decimal:
        return _dec(v) if v is not None else Decimal("0")

    def _pct(v: Decimal) -> str:
        return f"{v * 100:.4f}%"

    def _pct_diff(f: Decimal, o: Decimal) -> str:
        d = (f - o) * 100
        return f"{'+' if d > 0 else ''}{d:.4f}pp"

    a("| 指标 | 规则关 | 规则开 | 差（开−关） |")
    a("|---|---|---|---|")
    for label, key in (("成交笔数 trade_count", "trade_count"),
                       ("期末净值 final_equity", "final_equity")):
        o, f = _num(so.get(key)), _num(sf.get(key))
        if key == "trade_count":
            a(f"| {label} | {int(o)} | {int(f)} | {int(f - o):+d} |")
        else:
            a(f"| {label} | {o:.2f} | {f:.2f} | {_diff(f, o)} |")
    for label, key in (("总收益 total_return", "total_return"),
                       ("最大回撤 max_drawdown", "max_drawdown")):
        o, f = _num(so.get(key)), _num(sf.get(key))
        a(f"| {label} | {_pct(o)} | {_pct(f)} | {_pct_diff(f, o)} |")
    ac, bc = off.cost_summary or {}, on.cost_summary or {}
    for key, label in (("commission", "佣金合计（元）"),
                       ("stamp_tax", "印花税合计（元）"),
                       ("total", "费用合计：佣金+印花税（元）")):
        if key in ac or key in bc:
            o, f = _num(ac.get(key)), _num(bc.get(key))
            a(f"| {label} | {o:.2f} | {f:.2f} | {_diff(f, o)} |")
    a("")
    a("## 3. 规则开：被拦下的信号（`rule_skips`）")
    a("")
    skips = on.rule_skips or []
    if skips:
        a("| 日期 | 方向 | 原因 | 中文 | 数量 |")
        a("|---|---|---|---|---|")
        for s in skips:
            a(f"| {s['date']} | {s['side']} | {s['reason']} | {REASON_ZH.get(s['reason'], '')} | {s['quantity']} |")
    else:
        a("（无）")
    a("")
    a("注：`quantity` 是规则处理后的数量（`size_order` 的返回值）。`max_participation` 那天："
      "150 股 → 上限 300×10% = 30 股 → 整手向下取整 = 0，故记 0 并标 `reason`；其余拦截记录原信号数量。")
    a("")
    a("费用与成交明细：规则关下 `cost_summary` 的 `fills` 与 `trade_count` 一致；"
      "规则开下少掉的成交 = 上表被拦的信号数。")
    a("")
    a("## 4. 结论")
    a("")
    d_trades = int(_dec(sf.get("trade_count")) - _dec(so.get("trade_count")))
    d_eq = _dec(sf.get("final_equity")) - _dec(so.get("final_equity"))
    a(f"- 规则层打开后成交笔数 {int(_dec(so.get('trade_count')))} → "
      f"{int(_dec(sf.get('trade_count')))}（{d_trades:+d}）；"
      f"期末净值差 **{d_eq:+.2f}** 元。")
    a(f"- 差异来源可逐笔归因：规则开共拦下 {len(skips)} 笔信号（涨停 / 停牌 / 参与率上限各见上表），"
      "整手与最低佣金不拦单、但改变每笔成交股数与费用。")
    a("- 规则关时以上全部不生效 —— 旧行为逐位不变（见 `tests/e2e/test_strategy_backtests.py::test_backtest_without_trading_rules_is_unchanged`）。")
    a("")
    return "\n".join(lines)


async def main_async() -> tuple[str, object, object]:
    off = await run_once(None)
    on = await run_once(TradingRules.from_mapping(RULES_ON))
    return render(off, on), off, on


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--stdout", action="store_true")
    args = parser.parse_args(argv)
    text, off, on = asyncio.run(main_async())
    if args.stdout:
        sys.stdout.write(text)
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    print(f"rules off: trades={off.stats.get('trade_count')} final_equity={off.stats.get('final_equity')}")
    print(f"rules on : trades={on.stats.get('trade_count')} final_equity={on.stats.get('final_equity')} skips={len(on.rule_skips or [])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())