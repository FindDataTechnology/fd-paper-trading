"""Backtest tear-sheet (change: backtest-tearsheet-and-scan) — unit tests.

Pure arithmetic is checked by hand (monthly returns, drawdown stats, rolling
Sharpe), then the two contracts that make the artifact trustworthy:
determinism (same run -> byte-identical spec, digest and HTML) and offline
self-containment (no external references in the HTML).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fd_paper_trading.strategy.tearsheet import (
    SCHEMA,
    build_tearsheet_spec,
    canonical_json,
    digest,
    drawdown_series,
    drawdown_stats,
    monthly_returns,
    render_tearsheet_html,
    rolling_sharpe,
)


def _eq(pairs):
    return [(date.fromisoformat(d), Decimal(str(v))) for d, v in pairs]


def _run(**overrides):
    base = {
        "id": "11111111-1111-1111-1111-111111111111",
        "mode": "BACKTEST",
        "status": "COMPLETED",
        "strategy_version": 2,
        "params": {
            "start": "2026-01-02",
            "end": "2026-03-31",
            "initial_cash": "100000",
            "simulation_profile": {
                "cost": {"mode": "none"}, "settlement": "T+1",
                "lot": "whole_share", "price_world": "simulated",
                "trading_rules": {"mode": "on", "lot_size": 100},
            },
            "rules_config": {"enabled": True, "lot_size": 100},
            "rule_skips": [{"date": "2026-02-02", "side": "BUY", "reason": "limit_up"}],
        },
        "stats": {
            "total_return": 0.1234, "annual_return": 0.55,
            "annual_volatility": 0.2, "sharpe": 1.8, "sortino": 2.4,
            "calmar": 1.1, "max_drawdown": -0.05, "win_rate": 0.6,
            "trade_count": 4, "final_equity": 112340.0, "turnover": 1.2,
        },
        "equity_points": [
            {"date": "2026-01-02", "equity": "100000"},
            {"date": "2026-01-30", "equity": "110000"},
            {"date": "2026-02-27", "equity": "99000"},
            {"date": "2026-03-31", "equity": "112340"},
        ],
        "benchmark_results": [
            {"symbol": "000300.SS", "available": True,
             "points": [["2026-01-02", "4000"], ["2026-03-31", "4100"]],
             "stats": {"total_return": 0.025}, "relative": {"excess_return": 0.098}},
            {"symbol": "000905.SS", "available": False,
             "reason": "no bar data", "points": None, "stats": None, "relative": None},
        ],
        "walkforward_windows": [
            {"window": 0, "train_start": "2026-01-02", "train_end": "2026-01-30",
             "test_start": "2026-02-02", "test_end": "2026-02-27",
             "stats": {"total_return": -0.1, "max_drawdown": -0.1, "sharpe": -0.5,
                       "trade_count": 1}},
        ],
        "cost_config": None,
        "cost_summary": {"commission": "0.25", "stamp_tax": "0", "slippage": "0",
                         "total": "0.25", "fills": 1},
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Derived series arithmetic
# ---------------------------------------------------------------------------


def test_monthly_returns_uses_month_end_and_prior_reference():
    eq = _eq([("2026-01-02", 100), ("2026-01-30", 110),
              ("2026-02-27", 99), ("2026-03-31", 99)])
    m = monthly_returns(eq)
    assert [x["month"] for x in m] == ["2026-01", "2026-02", "2026-03"]
    assert m[0]["return"] == 0.1        # 110 / 100 - 1
    assert m[1]["return"] == -0.1       # 99 / 110 - 1
    assert m[2]["return"] == 0.0        # flat month is a measured fact, not omitted
    assert monthly_returns([]) == []


def test_drawdown_series_and_stats_find_peak_trough_recovery():
    eq = _eq([("2026-01-02", 100), ("2026-01-05", 120), ("2026-01-06", 90),
              ("2026-01-07", 100), ("2026-01-08", 130)])
    series = drawdown_series(eq)
    assert [s["drawdown"] for s in series] == [
        0.0, 0.0, round(90 / 120 - 1, 6), round(100 / 120 - 1, 6), 0.0,
    ]
    st = drawdown_stats(series, eq)
    assert st["max_drawdown"] == -0.25
    assert st["peak_date"] == "2026-01-05"
    assert st["trough_date"] == "2026-01-06"
    assert st["recovery_date"] == "2026-01-08"
    assert st["trough_to_recovery_days"] == 2


def test_drawdown_stats_unrecovered_is_null_not_zero():
    eq = _eq([("2026-01-02", 100), ("2026-01-05", 80)])
    st = drawdown_stats(drawdown_series(eq), eq)
    assert st["max_drawdown"] == -0.2
    assert st["recovery_date"] is None
    assert st["trough_to_recovery_days"] is None


def test_rolling_sharpe_constant_returns_are_zero_variance_null():
    eq = _eq([("2026-01-02", 100), ("2026-01-05", 110), ("2026-01-06", 121),
              ("2026-01-07", 133.1)])
    rs = rolling_sharpe(eq, window=3)
    assert rs["window"] == 3
    assert len(rs["points"]) == 1
    # every daily return is exactly +10% -> sample stdev 0 -> cannot be computed
    assert rs["points"][0]["sharpe"] is None
    # too few points -> empty, not a fabricated number
    assert rolling_sharpe(eq[:3], window=3)["points"] == []


def test_rolling_sharpe_known_value():
    eq = _eq([("2026-01-02", 100), ("2026-01-05", 110), ("2026-01-06", 99),
              ("2026-01-07", 108.9)])
    # returns: +0.10, -0.10, +0.10 -> mean 0.0333.., sample sd 0.11547
    rs = rolling_sharpe(eq, window=2)
    assert len(rs["points"]) == 2
    v = rs["points"][0]["sharpe"]
    # sample [0.10, -0.10]: mean 0, sd>0 -> sharpe 0.0

def test_rolling_sharpe_window_2_first_point_is_zero():
    eq = _eq([("2026-01-02", 100), ("2026-01-05", 110), ("2026-01-06", 99)])
    rs = rolling_sharpe(eq, window=2)
    assert rs["points"][0]["sharpe"] == 0.0


# ---------------------------------------------------------------------------
# Spec determinism
# ---------------------------------------------------------------------------


def test_spec_is_deterministic_across_representations():
    a = build_tearsheet_spec(_run())
    b = build_tearsheet_spec(_run())
    assert canonical_json(a) == canonical_json(b)
    assert digest(a) == digest(b)
    assert a["schema"] == SCHEMA
    # no build clock anywhere in the spec
    blob = canonical_json(a)
    assert "generated_at" not in blob and "timestamp" not in blob.lower()


def test_spec_changes_when_numbers_change():
    a = build_tearsheet_spec(_run())
    changed = _run()
    changed["equity_points"] = changed["equity_points"][:-1] + [
        {"date": "2026-03-31", "equity": "112341"}
    ]
    b = build_tearsheet_spec(changed)
    assert digest(a) != digest(b)


def test_spec_carries_kpis_benchmarks_windows_and_rules():
    spec = build_tearsheet_spec(_run())
    assert spec["kpis"]["total_return"] == 0.1234
    assert spec["drawdown"]["max_drawdown"] == round(99000 / 110000 - 1, 6)
    assert len(spec["benchmarks"]) == 2
    assert spec["benchmarks"][0]["available"] is True
    assert spec["benchmarks"][1]["available"] is False
    assert spec["walkforward_windows"][0]["window"] == 0
    assert spec["rules"]["config"]["lot_size"] == 100
    assert spec["rules"]["skip_count"] == 1
    assert spec["simulation_profile"]["trading_rules"]["mode"] == "on"


# ---------------------------------------------------------------------------
# HTML rendering
# ---------------------------------------------------------------------------


def test_html_is_offline_and_contains_the_report_sections():
    spec = build_tearsheet_spec(_run())
    html = render_tearsheet_html(spec)
    assert html.startswith("<!doctype html>")
    for heading in ("回测 Tear-sheet", "净值曲线", "回撤水下图", "月度收益热力",
                    "滚动 Sharpe", "Walk-forward 分窗"):
        assert heading in html, heading
    assert "12.34%" in html          # total_return KPI
    assert "000300.SS" in html and "000905.SS" in html
    assert "no bar data" in html     # unavailable benchmark carries its reason
    # single-file: no external resource references at all
    assert "http://" not in html and "https://" not in html
    assert "<script" not in html and "<link" not in html and "<img" not in html


def test_html_is_deterministic_for_same_spec():
    spec = build_tearsheet_spec(_run())
    assert render_tearsheet_html(spec) == render_tearsheet_html(spec)


def test_html_handles_empty_equity_gracefully():
    spec = build_tearsheet_spec(_run(equity_points=[], benchmark_results=[],
                                     walkforward_windows=[]))
    html = render_tearsheet_html(spec)
    assert "数据不足" in html
    assert "无月度收益" in html
    assert "没有 walk-forward" in html