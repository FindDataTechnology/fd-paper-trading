"""Backtest tear-sheet: deterministic JSON spec -> single-file offline HTML.

Change: backtest-tearsheet-and-scan. The report shape is inspired by QuantStats /
OpenStatz (headline KPIs, equity vs benchmark, underwater drawdown, monthly
return heat-map, rolling Sharpe, walk-forward table) but **no number is taken
from those libraries**: every figure comes from the same run record the API /
MCP already returns (``stats`` / ``equity_points`` / ``benchmark_results`` /
``walkforward_windows`` / ``cost_summary``), so the report can never disagree
with the numbers a client reads elsewhere.

Determinism contract
--------------------
``build_tearsheet_spec(run)`` contains **no timestamps and no run ids outside
the identity block**, and ``canonical_json`` / ``digest`` are computed over the
sorted-key canonical form. Re-running the tear-sheet for the same run yields a
byte-identical spec, digest and HTML. The one thing allowed to differ between
two runs of the same strategy is the run identity itself — which is why the
digest is the determinism witness (same run -> same digest), not a build clock.

Rendering contract
------------------
The HTML is single-file: inline CSS, inline SVG charts, zero external
references (no script/link/img with http(s) URLs). A tear-sheet that phones
home is not an artifact you can archive or hand to a client.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
from datetime import date
from decimal import Decimal
from typing import Any, Mapping, Optional, Sequence

SCHEMA = "fd-paper-trading.tearsheet.v1"
ROLLING_SHARPE_WINDOW = 20
TRADING_DAYS_PER_YEAR = 252


# ---------------------------------------------------------------------------
# Input normalisation
# ---------------------------------------------------------------------------

def _attr(run: Any, key: str, default: Any = None) -> Any:
    if isinstance(run, Mapping):
        return run.get(key, default)
    return getattr(run, key, default)


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _round(v: Optional[float], nd: int = 6) -> Optional[float]:
    return None if v is None else round(v, nd)


def _date_of(v: Any) -> Optional[date]:
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _normalize_equity(points: Any) -> list[tuple[date, Decimal]]:
    """Accept ORM rows, (date, equity) tuples, or ``{date, equity}`` dicts."""
    out: list[tuple[date, Decimal]] = []
    for p in points or []:
        if isinstance(p, (tuple, list)) and len(p) == 2:
            d, v = _date_of(p[0]), p[1]
        elif isinstance(p, Mapping):
            d, v = _date_of(p.get("date")), p.get("equity")
        else:
            d, v = _date_of(getattr(p, "date", None)), getattr(p, "equity", None)
        if d is None or v is None:
            continue
        try:
            out.append((d, Decimal(str(v))))
        except Exception:
            continue
    out.sort(key=lambda t: t[0])
    return out


# ---------------------------------------------------------------------------
# Derived series (pure arithmetic, hand-checkable)
# ---------------------------------------------------------------------------

def monthly_returns(equity: Sequence[tuple[date, Decimal]]) -> list[dict]:
    """Calendar-month returns from the equity series.

    Each month's return = month-end equity / previous reference − 1, where the
    previous reference is the prior month-end, or — for the first month — the
    first equity point in the series. A month whose end equals its reference
    yields 0.0 (not omitted: a flat month is a measured fact).
    """
    if not equity:
        return []
    month_last: dict[str, tuple[date, Decimal]] = {}
    for d, v in equity:
        month_last[d.strftime("%Y-%m")] = (d, v)
    out: list[dict] = []
    prev = equity[0][1]
    for m in sorted(month_last):
        _, v = month_last[m]
        ret = float(v / prev - 1) if prev > 0 else 0.0
        out.append({"month": m, "return": round(ret, 6)})
        prev = v
    return out


def drawdown_series(equity: Sequence[tuple[date, Decimal]]) -> list[dict]:
    """Underwater curve: (equity / running peak) − 1, always <= 0."""
    out: list[dict] = []
    peak: Optional[Decimal] = None
    for d, v in equity:
        if peak is None or v > peak:
            peak = v
        dd = float(v / peak - 1) if peak and peak > 0 else 0.0
        out.append({"date": d.isoformat(), "drawdown": round(dd, 6)})
    return out


def drawdown_stats(dd_series: Sequence[Mapping[str, Any]], equity: Sequence[tuple[date, Decimal]]) -> dict:
    """Max drawdown + its peak / trough / recovery dates and recovery duration."""
    if not dd_series:
        return {
            "max_drawdown": None, "peak_date": None, "trough_date": None,
            "recovery_date": None, "trough_to_recovery_days": None,
        }
    trough_idx = min(range(len(dd_series)), key=lambda i: dd_series[i]["drawdown"])
    max_dd = dd_series[trough_idx]["drawdown"]
    peak_idx = trough_idx
    while peak_idx > 0 and dd_series[peak_idx]["drawdown"] < 0:
        peak_idx -= 1
    recovery_idx = None
    for i in range(trough_idx + 1, len(dd_series)):
        if dd_series[i]["drawdown"] >= 0:
            recovery_idx = i
            break
    trough_date = _date_of(dd_series[trough_idx]["date"])
    recovery_date = (
        _date_of(dd_series[recovery_idx]["date"]) if recovery_idx is not None else None
    )
    return {
        "max_drawdown": round(max_dd, 6),
        "peak_date": dd_series[peak_idx]["date"],
        "trough_date": dd_series[trough_idx]["date"],
        "recovery_date": recovery_date.isoformat() if recovery_date else None,
        "trough_to_recovery_days": (
            (recovery_date - trough_date).days
            if (recovery_date and trough_date) else None
        ),
    }


def rolling_sharpe(
    equity: Sequence[tuple[date, Decimal]],
    window: int = ROLLING_SHARPE_WINDOW,
    periods: int = TRADING_DAYS_PER_YEAR,
) -> dict:
    """Rolling annualised Sharpe over ``window`` bar returns (sample stdev).

    A zero-variance window yields ``None`` rather than 0 or infinity: "cannot
    be computed" is not "zero Sharpe".
    """
    if len(equity) < window + 1:
        return {"window": window, "points": []}
    rets: list[float] = []
    for i in range(1, len(equity)):
        prev, cur = equity[i - 1][1], equity[i][1]
        # Decimal division first: a constant-return series must come out as
        # *exactly* equal returns (float division gives 0.10000000000000009 vs
        # 0.09999999999999964 and a "zero-variance" window would report a
        # 9e16 Sharpe instead of "cannot be computed").
        rets.append(float(cur / prev - 1) if prev > 0 else 0.0)
    pts: list[dict] = []
    for i in range(window, len(rets) + 1):
        sample = rets[i - window:i]
        mean = sum(sample) / window
        var = sum((x - mean) ** 2 for x in sample) / (window - 1)
        sd = math.sqrt(var)
        value = round(mean / sd * math.sqrt(periods), 4) if sd > 1e-12 else None
        pts.append({"date": equity[i][0].isoformat(), "sharpe": value})
    return {"window": window, "points": pts}


# ---------------------------------------------------------------------------
# Spec
# ---------------------------------------------------------------------------

def build_tearsheet_spec(run: Any) -> dict:
    """Build the deterministic tear-sheet JSON spec from a run record."""
    equity = _normalize_equity(_attr(run, "equity_points"))
    stats_raw = _attr(run, "stats") or {}
    stats = (
        {str(k): _round(_num(v)) if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) else v
         for k, v in stats_raw.items()}
        if isinstance(stats_raw, Mapping) else {}
    )
    params = _attr(run, "params") or {}
    params = params if isinstance(params, Mapping) else {}

    dd = drawdown_series(equity)
    months = monthly_returns(equity)

    benchmarks: list[dict] = []
    for b in (_attr(run, "benchmark_results") or []):
        if not isinstance(b, Mapping):
            continue
        pts = []
        for p in (b.get("points") or []):
            if isinstance(p, (list, tuple)) and len(p) == 2:
                d = _date_of(p[0])
                v = _num(p[1])
                if d and v is not None:
                    pts.append({"date": d.isoformat(), "value": v})
        benchmarks.append({
            "symbol": b.get("symbol"),
            "available": bool(b.get("available")),
            "reason": b.get("reason"),
            "points": pts,
            "stats": b.get("stats"),
            "relative": b.get("relative"),
        })

    windows = []
    for w in (_attr(run, "walkforward_windows") or []):
        if isinstance(w, Mapping):
            windows.append({
                "window": w.get("window"),
                "train_start": w.get("train_start"),
                "train_end": w.get("train_end"),
                "test_start": w.get("test_start"),
                "test_end": w.get("test_end"),
                "stats": w.get("stats") or {},
            })

    rules_skips = params.get("rule_skips") or []
    start = params.get("start")
    end = params.get("end")

    return {
        "schema": SCHEMA,
        "run": {
            "id": str(_attr(run, "id") or ""),
            "mode": _attr(run, "mode"),
            "status": _attr(run, "status"),
            "strategy_version": _attr(run, "strategy_version"),
            "window": {"start": start, "end": end},
            "initial_cash": params.get("initial_cash"),
        },
        "kpis": stats,
        "equity": {
            "points": [{"date": d.isoformat(), "equity": float(v)} for d, v in equity],
        },
        "monthly_returns": months,
        "drawdown": {
            "series": dd,
            **drawdown_stats(dd, equity),
        },
        "rolling_sharpe": rolling_sharpe(equity),
        "benchmarks": benchmarks,
        "walkforward_windows": windows,
        "cost": {
            "config": _attr(run, "cost_config"),
            "summary": _attr(run, "cost_summary"),
        },
        "simulation_profile": params.get("simulation_profile"),
        "rules": {
            "config": params.get("rules_config"),
            "skip_count": len(rules_skips) if isinstance(rules_skips, list) else 0,
        },
    }


def canonical_json(spec: Mapping[str, Any]) -> str:
    """Canonical JSON: sorted keys, no whitespace, no NaN/Infinity."""
    return json.dumps(
        spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    )


def digest(spec: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON — the determinism witness."""
    return hashlib.sha256(canonical_json(spec).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# HTML rendering (inline CSS + inline SVG, no external references)
# ---------------------------------------------------------------------------

_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f5f6f8;color:#1c2430;font:14px/1.5 -apple-system,"PingFang SC","Microsoft YaHei",Arial,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:28px 20px 48px}
h1{font-size:22px;margin:0 0 4px}
h2{font-size:16px;margin:28px 0 10px;padding-left:8px;border-left:3px solid #2f6fed}
.meta{color:#5b6776;font-size:12px;margin-bottom:18px}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.card{background:#fff;border-radius:8px;padding:12px 14px;box-shadow:0 1px 2px rgba(20,30,50,.06)}
.card .k{color:#5b6776;font-size:12px}
.card .v{font-size:20px;font-weight:600;margin-top:2px;font-variant-numeric:tabular-nums}
.pos{color:#c62828}.neg{color:#1b8a3a}
.panel{background:#fff;border-radius:8px;padding:14px 16px;box-shadow:0 1px 2px rgba(20,30,50,.06);margin-top:12px}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{border:1px solid #e3e7ee;padding:4px 8px;text-align:right}
th{background:#f0f3f8;color:#42506a;font-weight:600}
td:first-child,th:first-child{text-align:left}
.heat td{text-align:center;font-size:12px}
.heat td:first-child{text-align:left;background:#f0f3f8;font-weight:600}
.empty{color:#8a95a5;padding:18px 0;text-align:center}
.legend{font-size:12px;color:#5b6776;margin-top:6px}
svg{display:block;max-width:100%}
.muted{color:#8a95a5}
"""


def _fmt_pct(v: Optional[float], digits: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v * 100:.{digits}f}%"


def _fmt_num(v: Optional[float], digits: int = 2) -> str:
    if v is None:
        return "—"
    return f"{v:,.{digits}f}"


def _class_of(v: Optional[float]) -> str:
    if v is None:
        return ""
    return "pos" if v > 0 else ("neg" if v < 0 else "")


def _svg_line_chart(series: list[tuple[str, list[tuple[str, float]]]], *, width=980, height=280, pad=40) -> str:
    """Multi-series normalised-to-100 line chart. series = [(label, [(date, value)])]."""
    usable = [(label, pts) for label, pts in series if len(pts) >= 2]
    if not usable:
        return '<div class="empty">数据不足：需要至少两个净值点才能绘制曲线</div>'
    norm: list[tuple[str, list[tuple[str, float]], str]] = []
    colors = ["#2f6fed", "#e07b39", "#7a52c7", "#2c9c7a"]
    for i, (label, pts) in enumerate(usable):
        base = pts[0][1]
        if base == 0:
            continue
        norm.append((label, [(d, v / base * 100.0) for d, v in pts], colors[i % len(colors)]))
    all_vals = [v for _, pts, _ in norm for _, v in pts]
    lo, hi = min(all_vals), max(all_vals)
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    all_dates = sorted({d for _, pts, _ in norm for d, _ in pts})
    x_index = {d: i for i, d in enumerate(all_dates)}
    n = max(1, len(all_dates) - 1)

    def x_of(d: str) -> float:
        return pad + (width - 2 * pad) * (x_index[d] / n)

    def y_of(v: float) -> float:
        return pad + (height - 2 * pad) * (1 - (v - lo) / (hi - lo))

    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#fff"/>',
    ]
    for k in range(5):
        val = lo + (hi - lo) * k / 4
        y = y_of(val)
        parts.append(f'<line x1="{pad}" y1="{y:.1f}" x2="{width - pad}" y2="{y:.1f}" stroke="#e8ecf3"/>')
        parts.append(f'<text x="{pad - 6}" y="{y + 4:.1f}" font-size="11" fill="#8a95a5" text-anchor="end">{val:.1f}</text>')
    parts.append(f'<line x1="{pad}" y1="{y_of(100):.1f}" x2="{width - pad}" y2="{y_of(100):.1f}" stroke="#b8c1cf" stroke-dasharray="4 3"/>')
    for label, pts, color in norm:
        coords = " ".join(f"{x_of(d):.1f},{y_of(v):.1f}" for d, v in pts)
        parts.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="1.8"/>')
    parts.append(f'<text x="{pad}" y="{height - 10}" font-size="11" fill="#8a95a5">{html.escape(all_dates[0])}</text>')
    parts.append(f'<text x="{width - pad}" y="{height - 10}" font-size="11" fill="#8a95a5" text-anchor="end">{html.escape(all_dates[-1])}</text>')
    parts.append("</svg>")
    legend = "".join(
        f'<span style="display:inline-block;margin-right:14px"><i style="display:inline-block;width:10px;height:3px;background:{color};vertical-align:middle;margin-right:4px"></i>{html.escape(label)}</span>'
        for label, _, color in norm
    )
    return "".join(parts) + f'<div class="legend">{legend}（归一化起点 = 100）</div>'


def _svg_drawdown(series: list[Mapping[str, Any]], *, width=980, height=200, pad=40) -> str:
    if len(series) < 2:
        return '<div class="empty">数据不足：无法绘制回撤曲线</div>'
    vals = [float(s["drawdown"]) for s in series]
    lo = min(vals)
    if lo == 0:
        lo = -0.01
    hi = 0.0
    n = max(1, len(series) - 1)

    def x_of(i: int) -> float:
        return pad + (width - 2 * pad) * (i / n)

    def y_of(v: float) -> float:
        return pad + (height - 2 * pad) * ((hi - v) / (hi - lo))

    pts = " ".join(f"{x_of(i):.1f},{y_of(v):.1f}" for i, v in enumerate(vals))
    area = f"{pad},{y_of(0):.1f} " + pts + f" {x_of(len(vals) - 1):.1f},{y_of(0):.1f}"
    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#fff"/>',
        f'<polygon points="{area}" fill="#e8a5a5" fill-opacity="0.45" stroke="#c62828" stroke-width="1.2"/>',
        f'<line x1="{pad}" y1="{y_of(0):.1f}" x2="{width - pad}" y2="{y_of(0):.1f}" stroke="#b8c1cf"/>',
        f'<text x="{pad - 6}" y="{y_of(0) + 4:.1f}" font-size="11" fill="#8a95a5" text-anchor="end">0%</text>',
        f'<text x="{pad - 6}" y="{y_of(lo) + 4:.1f}" font-size="11" fill="#8a95a5" text-anchor="end">{lo * 100:.1f}%</text>',
        f'<text x="{pad}" y="{height - 10}" font-size="11" fill="#8a95a5">{html.escape(str(series[0]["date"]))}</text>',
        f'<text x="{width - pad}" y="{height - 10}" font-size="11" fill="#8a95a5" text-anchor="end">{html.escape(str(series[-1]["date"]))}</text>',
        "</svg>",
    ]
    return "".join(parts)


def _heat_color(ret: float) -> str:
    """Green for gains, red for losses (A-share colour convention: red up)."""
    mag = min(abs(ret) / 0.10, 1.0)
    alpha = 0.08 + 0.42 * mag
    if ret >= 0:
        return f"rgba(198,40,40,{alpha:.2f})"
    return f"rgba(27,138,58,{alpha:.2f})"


def _monthly_heatmap(months: list[dict]) -> str:
    if not months:
        return '<div class="empty">无月度收益可展示</div>'
    by_year: dict[str, dict[int, float]] = {}
    for m in months:
        y, mo = m["month"].split("-")
        by_year.setdefault(y, {})[int(mo)] = float(m["return"])
    names = ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"]
    head = "<tr><th>年份</th>" + "".join(f"<th>{n}</th>" for n in names) + "<th>全年</th></tr>"
    rows = []
    for y in sorted(by_year, reverse=True):
        cells = [f'<td>{y}</td>']
        year_ret = 1.0
        seen = 0
        for mo in range(1, 13):
            r = by_year[y].get(mo)
            if r is None:
                cells.append("<td></td>")
            else:
                year_ret *= (1 + r)
                seen += 1
                cells.append(
                    f'<td style="background:{_heat_color(r)}">{r * 100:.2f}%</td>'
                )
        cells.append(f"<td>{(year_ret - 1) * 100:.2f}%</td>" if seen else "<td></td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<table class="heat">{head}{"".join(rows)}</table>'


def render_tearsheet_html(spec: Mapping[str, Any]) -> str:
    """Render the spec into a single-file offline HTML tear-sheet."""
    run = spec.get("run") or {}
    kpis = spec.get("kpis") or {}
    window = run.get("window") or {}
    equity = spec.get("equity", {}).get("points") or []
    dd = (spec.get("drawdown") or {}).get("series") or []
    dd_stats = spec.get("drawdown") or {}

    kpi_cards = [
        ("总收益", _fmt_pct(kpis.get("total_return")), _class_of(kpis.get("total_return"))),
        ("年化收益", _fmt_pct(kpis.get("annual_return")), _class_of(kpis.get("annual_return"))),
        ("年化波动", _fmt_pct(kpis.get("annual_volatility")), ""),
        ("Sharpe", _fmt_num(kpis.get("sharpe")), ""),
        ("Sortino", _fmt_num(kpis.get("sortino")), ""),
        ("Calmar", _fmt_num(kpis.get("calmar")), ""),
        ("最大回撤", _fmt_pct(kpis.get("max_drawdown")), "neg"),
        ("换手", _fmt_num(kpis.get("turnover")), ""),
        ("成交笔数", str(kpis.get("trade_count") if kpis.get("trade_count") is not None else "—"), ""),
        ("胜率", _fmt_pct(kpis.get("win_rate")), ""),
        ("期末权益", _fmt_num(kpis.get("final_equity")), ""),
        ("成本合计", _fmt_num(_num((spec.get("cost") or {}).get("summary", {}).get("total")) if isinstance((spec.get("cost") or {}).get("summary"), Mapping) else None), ""),
    ]
    cards = "".join(
        f'<div class="card"><div class="k">{html.escape(name)}</div>'
        f'<div class="v {cls}">{html.escape(value)}</div></div>'
        for name, value, cls in kpi_cards
    )

    # Equity vs benchmarks
    series: list[tuple[str, list[tuple[str, float]]]] = [
        ("策略", [(p["date"], float(p["equity"])) for p in equity])
    ]
    for b in spec.get("benchmarks") or []:
        pts = [(p["date"], float(p["value"])) for p in (b.get("points") or [])]
        if b.get("available") and pts:
            series.append((f"基准 {b.get('symbol')}", pts))
    equity_svg = _svg_line_chart(series)
    bench_notes = "".join(
        f'<div class="legend">基准 {html.escape(str(b.get("symbol")))}：'
        + ("已对齐" if b.get("available") else "不可用（" + html.escape(str(b.get("reason") or "无原因")) + "）")
        + "</div>"
        for b in (spec.get("benchmarks") or [])
    )

    # Rolling sharpe table tail (compact: last 10 points)
    rs = spec.get("rolling_sharpe") or {}
    rs_pts = rs.get("points") or []
    if rs_pts:
        tail = rs_pts[-12:]
        rs_rows = "".join(
            f'<tr><td>{html.escape(str(p["date"]))}</td><td>{_fmt_num(p.get("sharpe"))}</td></tr>'
            for p in tail
        )
        rs_html = (
            f'<div class="legend">窗口 = {int(rs.get("window") or 0)} 根 bar，年化 √252，样本标准差；'
            f"共 {len(rs_pts)} 个点，下表为最近 {len(tail)} 个</div>"
            f"<table><tr><th>日期</th><th>滚动 Sharpe</th></tr>{rs_rows}</table>"
        )
    else:
        rs_html = '<div class="empty">样本不足：滚动 Sharpe 需要窗口 + 1 个净值点</div>'

    # Walk-forward
    wf = spec.get("walkforward_windows") or []
    if wf:
        wf_rows = []
        for w in wf:
            st = w.get("stats") or {}
            wf_rows.append(
                "<tr>"
                f"<td>{html.escape(str(w.get('window')))}</td>"
                f"<td>{html.escape(str(w.get('train_start')))} → {html.escape(str(w.get('train_end')))}</td>"
                f"<td>{html.escape(str(w.get('test_start')))} → {html.escape(str(w.get('test_end')))}</td>"
                f"<td>{_fmt_pct(_num(st.get('total_return')))}</td>"
                f"<td>{_fmt_pct(_num(st.get('max_drawdown')))}</td>"
                f"<td>{_fmt_num(_num(st.get('sharpe')))}</td>"
                f"<td>{html.escape(str(st.get('trade_count') if st.get('trade_count') is not None else '—'))}</td>"
                "</tr>"
            )
        wf_html = (
            "<table><tr><th>窗</th><th>训练段</th><th>测试段</th>"
            "<th>测试段收益</th><th>最大回撤</th><th>Sharpe</th><th>成交笔数</th></tr>"
            + "".join(wf_rows) + "</table>"
        )
    else:
        wf_html = '<div class="empty">本次运行没有 walk-forward 分窗（单段回测）</div>'

    rules = spec.get("rules") or {}
    profile = spec.get("simulation_profile") or {}
    cost_summary = (spec.get("cost") or {}).get("summary")
    note_bits = []
    if isinstance(profile, Mapping) and profile:
        note_bits.append(
            "模拟口径：成本=" + html.escape(str((profile.get("cost") or {}).get("mode")))
            + "，交收=" + html.escape(str(profile.get("settlement")))
            + "，整手=" + html.escape(str(profile.get("lot")))
            + "，A股规则=" + html.escape(str((profile.get("trading_rules") or {}).get("mode", "none")))
        )
    if rules.get("config"):
        note_bits.append(f"A 股规则层已启用，被规则拦截/缩量的信号 {int(rules.get('skip_count') or 0)} 笔")
    if isinstance(cost_summary, Mapping):
        note_bits.append(f"成本合计 {html.escape(str(cost_summary.get('total', '—')))}")
    meta_line = (
        f"运行 {html.escape(str(run.get('id') or '—'))} · 策略版本 v{html.escape(str(run.get('strategy_version')))}"
        f" · 窗口 {html.escape(str(window.get('start')))} → {html.escape(str(window.get('end')))}"
        f" · 初始资金 {html.escape(str(run.get('initial_cash')))}"
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>回测 Tear-sheet · {html.escape(str(run.get('id') or ''))[:8]}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="wrap">
  <h1>回测 Tear-sheet</h1>
  <div class="meta">{meta_line}</div>
  <div class="cards">{cards}</div>
  <div class="panel">{"<br>".join(note_bits) if note_bits else ""}</div>

  <h2>净值曲线（策略 vs 基准）</h2>
  <div class="panel">{equity_svg}{bench_notes}</div>

  <h2>回撤水下图</h2>
  <div class="panel">{_svg_drawdown(dd)}
    <div class="legend">最大回撤 {_fmt_pct(dd_stats.get("max_drawdown"))} · 峰值 {html.escape(str(dd_stats.get("peak_date") or "—"))} · 谷底 {html.escape(str(dd_stats.get("trough_date") or "—"))} · 修复 {html.escape(str(dd_stats.get("recovery_date") or "未修复"))} · 谷底到修复 {html.escape(str(dd_stats.get("trough_to_recovery_days") if dd_stats.get("trough_to_recovery_days") is not None else "—"))} 天</div>
  </div>

  <h2>月度收益热力</h2>
  <div class="panel">{_monthly_heatmap(spec.get("monthly_returns") or [])}</div>

  <h2>滚动 Sharpe（{ROLLING_SHARPE_WINDOW} 根 bar）</h2>
  <div class="panel">{rs_html}</div>

  <h2>Walk-forward 分窗</h2>
  <div class="panel">{wf_html}</div>
</div>
</body>
</html>
"""