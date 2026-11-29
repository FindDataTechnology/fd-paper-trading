"""Seed parsing for the rotation universe check.

The check itself needs a live DAAS MCP and the trading provider; the part that
can silently mis-read the source of truth is the seed parser, so that is what
this pins.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "check_rotation_universe", REPO / "scripts" / "check_rotation_universe.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_parses_code_and_group_and_skips_comments(tmp_path):
    seed = tmp_path / "seed.txt"
    seed.write_text(
        "# header\n"
        "\n"
        "600519 801120 食品饮料 贵州茅台\n"
        "002384 801080 电子 东山精密\n",
        encoding="utf-8",
    )
    assert mod.parse_seed(str(seed)) == [
        ("600519", "食品饮料"),
        ("002384", "电子"),
    ]


def test_ignores_malformed_lines(tmp_path):
    seed = tmp_path / "seed.txt"
    seed.write_text("600519\n601398 801780 银行 工商银行\n", encoding="utf-8")
    assert mod.parse_seed(str(seed)) == [("601398", "银行")]
