"""规则层开/关对照报告（scripts/rules_onoff_compare.py）的不变量。

验收第 4 条要求「同一策略开/关规则层，把成交笔数与净值差写进对照报告」。
这份测试守的是：报告里的数字不是手写的，而是脚本真跑出来的——脚本改坏、
规则层行为漂移、或报告被手改，这里立刻红。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "rules_onoff_compare.py"
REPORT = ROOT / "reports" / "rules-onoff-2026-12-25.md"


def _run(*args: str) -> str:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT, capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return proc.stdout


def test_report_numbers_match_the_rules_layer():
    text = _run("--stdout")
    # 成交笔数：规则关 8 笔（每 bar 买 150），规则开 4 笔（4 天被拦）
    assert "| 成交笔数 trade_count | 8 | 4 | -4 |" in text
    assert "| 期末净值 final_equity | 100709.92 | 100267.78 | -442.13 |" in text
    # 被拦原因：涨停 ×2、停牌 ×1、参与率上限 ×1
    assert text.count("| limit_up |") == 2
    assert text.count("| suspended |") == 1
    assert text.count("| max_participation |") == 1
    # 最低佣金：4 笔 × ¥5 = ¥20（每笔 100 股 × ~10~12 元，佣金费率算出来 < 5）
    assert "| 佣金合计（元） | 3.36 | 20.00 | +16.64 |" in text


def test_report_is_reproducible_and_matches_checked_in_file():
    a = _run("--stdout")
    b = _run("--stdout")
    assert a == b, "报告重跑不逐字节一致（日期取 today 或数字漂移）"
    assert REPORT.read_text(encoding="utf-8") == a, (
        "reports/rules-onoff-2026-12-25.md 与脚本当前输出不一致——重跑 "
        "`uv run --no-sync python scripts/rules_onoff_compare.py` 覆盖"
    )