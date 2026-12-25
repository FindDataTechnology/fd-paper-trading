"""E2E tests for the backtest API: lifecycle, stats, failures, delete guard."""

import asyncio
from datetime import date, datetime, time, timedelta, timezone

import pytest

import fd_paper_trading.api.routes.strategies as strategies_module
from fd_paper_trading.strategy import EvaluationError

DCA_SPEC = {
    "kind": "template",
    "template": "dca",
    "symbol": "AAPL",
    "params": {"interval_bars": 2, "quantity": 1},
}

WINDOW_DAYS = 21


def _window() -> dict:
    end = date.today()
    start = end - timedelta(days=WINDOW_DAYS - 1)
    return {"start": start.isoformat(), "end": end.isoformat(),
            "initial_cash": "100000"}


async def _make_strategy(client, headers, spec=None):
    r = await client.post(
        "/api/v1/strategies",
        json={"name": "bt", "spec": spec or DCA_SPEC},
        headers=headers,
    )
    assert r.status_code == 201, r.json()
    return r.json()["id"]


async def _start_backtest(client, headers, strategy_id, window=None):
    r = await client.post(
        f"/api/v1/strategies/{strategy_id}/backtests",
        json=window or _window(),
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    return r.json()


async def _wait_terminal(client, headers, run_id, tries=200):
    for _ in range(tries):
        r = await client.get(f"/api/v1/strategy-runs/{run_id}", headers=headers)
        assert r.status_code == 200, r.json()
        body = r.json()
        if body["status"] in ("COMPLETED", "FAILED"):
            return body
        await asyncio.sleep(0.02)
    raise AssertionError(f"run {run_id} did not reach a terminal state")


class _NoBarsProvider:
    async def get_bars(self, symbol, timeframe, limit):
        return []


class _BlockingProvider:
    """Holds get_bars until released, so the run stays active."""

    def __init__(self) -> None:
        self.release = asyncio.Event()

    async def get_bars(self, symbol, timeframe, limit):
        await self.release.wait()
        return []


# ---- happy path ----


@pytest.mark.asyncio
async def test_backtest_completes_with_stats_and_equity(client, auth_headers):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    run = await _start_backtest(client, headers, sid)
    assert run["status"] == "QUEUED"
    assert run["mode"] == "BACKTEST"
    assert run["strategy_version"] == 1

    done = await _wait_terminal(client, headers, run["id"])
    assert done["status"] == "COMPLETED"
    stats = done["stats"]
    # The six original stats must all still be present and unchanged (spec
    # "Request without new optional fields is unchanged"); the five extended
    # stats come from the fd-quant compute plane and are additive.
    assert {
        "total_return", "max_drawdown", "sharpe", "win_rate",
        "trade_count", "final_equity",
    } <= set(stats)
    assert {
        "annual_return", "annual_volatility", "sortino", "calmar", "turnover",
    } <= set(stats), f"extended stats missing from {sorted(stats)}"
    assert stats["trade_count"] >= 1  # dca every 2 bars over ~3 weeks
    points = done["equity_points"]
    assert len(points) >= 1
    dates = [p["date"] for p in points]
    assert dates == sorted(dates)
    assert done["started_at"] is not None
    assert done["stopped_at"] is not None


@pytest.mark.asyncio
async def test_run_listing_filters(client, auth_headers):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    run = await _start_backtest(client, headers, sid)
    await _wait_terminal(client, headers, run["id"])

    r = await client.get("/api/v1/strategy-runs", headers=headers)
    assert [x["id"] for x in r.json()] == [run["id"]]
    r = await client.get(
        f"/api/v1/strategy-runs?strategy_id={sid}&mode=BACKTEST&status=COMPLETED",
        headers=headers,
    )
    assert len(r.json()) == 1
    r = await client.get("/api/v1/strategy-runs?status=FAILED", headers=headers)
    assert r.json() == []
    r = await client.get("/api/v1/strategy-runs?mode=WEIRD", headers=headers)
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_run_pinned_to_strategy_version(client, auth_headers):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    run = await _start_backtest(client, headers, sid)
    done = await _wait_terminal(client, headers, run["id"])

    spec = {**DCA_SPEC, "params": {"interval_bars": 3, "quantity": 1}}
    r = await client.patch(
        f"/api/v1/strategies/{sid}", json={"spec": spec}, headers=headers
    )
    assert r.json()["version"] == 2
    assert done["strategy_version"] == 1  # history keeps what it ran


# ---- failure paths ----


@pytest.mark.asyncio
async def test_window_over_group_limit_rejected(client, auth_headers):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    end = date.today()
    window = {"start": (end - timedelta(days=800)).isoformat(),
              "end": end.isoformat(), "initial_cash": "10000"}
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests", json=window, headers=headers
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "window_too_large"
    assert "730" in r.json()["error"]["message"]


@pytest.mark.asyncio
async def test_backtest_fails_without_bar_data(client, auth_headers, app):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    app.state.market_data_provider = _NoBarsProvider()
    run = await _start_backtest(client, headers, sid)
    done = await _wait_terminal(client, headers, run["id"])
    assert done["status"] == "FAILED"
    assert "AAPL" in done["error"]  # names the symbol with no data
    assert done["stats"] is None


@pytest.mark.asyncio
async def test_backtest_fails_on_evaluation_error(
    client, auth_headers, monkeypatch
):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)

    def boom(spec):
        raise EvaluationError("cannot build evaluator: bang")

    monkeypatch.setattr(strategies_module, "build_evaluator", boom)
    run = await _start_backtest(client, headers, sid)
    done = await _wait_terminal(client, headers, run["id"])
    assert done["status"] == "FAILED"
    assert "bang" in done["error"]


@pytest.mark.asyncio
async def test_runs_are_user_isolated(client, auth_headers):
    h1 = await auth_headers("owner@example.com")
    h2 = await auth_headers("other@example.com")
    sid = await _make_strategy(client, h1)
    run = await _start_backtest(client, h1, sid)
    await _wait_terminal(client, h1, run["id"])

    r = await client.get(f"/api/v1/strategy-runs/{run['id']}", headers=h2)
    assert r.status_code == 404
    r = await client.get("/api/v1/strategy-runs", headers=h2)
    assert r.json() == []


# ---- delete guard ----


@pytest.mark.asyncio
async def test_delete_blocked_while_run_active(client, auth_headers, app):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    provider = _BlockingProvider()
    app.state.market_data_provider = provider
    run = await _start_backtest(client, headers, sid)

    # Wait until the background task owns the run (RUNNING is still active).
    for _ in range(100):
        r = await client.get(f"/api/v1/strategy-runs/{run['id']}", headers=headers)
        if r.json()["status"] == "RUNNING":
            break
        await asyncio.sleep(0.02)

    r = await client.delete(f"/api/v1/strategies/{sid}", headers=headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "strategy_active"

    provider.release.set()
    await _wait_terminal(client, headers, run["id"])
    r = await client.delete(f"/api/v1/strategies/{sid}", headers=headers)
    assert r.status_code == 204

async def _wait_terminal_spaced(client, headers, run_id, *, seconds=20.0,
                                step=0.1):
    """稀疏轮询等终态。

    紧轮询（每 20ms 一次）会与后台回测抢同一个 SQLite 连接，把一条 1 秒能跑完的
    回测拖成永远跑不完——这是测试夹具的假象，不是被测代码的问题。所以这里先
    让出时间片（step），再取一次状态。
    """
    waited = 0.0
    while waited < seconds:
        await asyncio.sleep(step)
        waited += step
        r = await client.get(f"/api/v1/strategy-runs/{run_id}", headers=headers)
        assert r.status_code == 200, r.json()
        body = r.json()
        if body["status"] in ("COMPLETED", "FAILED"):
            return body
    raise AssertionError(f"run {run_id} did not reach a terminal state")

# ---------------------------------------------------------------------------
# 回测输入附带 PriceSeriesRef（change1 task 4.3）
# ---------------------------------------------------------------------------


class _RefProvider:
    """带覆盖能力 + 序列出处的 provider（模拟注册表已接线的 astock 源）。

    ``series_ref`` 刻意由真实的 ``build_series_ref`` 造——测试要证明的是
    "provider 报的 ref 会落到 run.params"，不是"路由能存一个 dict"。
    """

    def __init__(self, *, with_ref: bool = True,
                 unavailable: str | None = None) -> None:
        from fd_paper_trading.marketdata.series_ref import build_series_ref

        self._with_ref = with_ref
        self._unavailable = unavailable
        self._build = build_series_ref

    async def get_bars(self, symbol, timeframe, limit):
        from decimal import Decimal
        from fd_paper_trading.marketdata.provider import Bar

        today = date.today()
        out = []
        for i in range(limit):
            d = today - timedelta(days=limit - 1 - i)
            px = Decimal("100") + Decimal(i)
            # ts 必须是真 epoch 秒：toordinal*86400 会落到窗口外，被下游读成"没数据"
            ts = int(datetime.combine(d, time.min, tzinfo=timezone.utc).timestamp())
            out.append(Bar(ts=ts, open=px, high=px, low=px, close=px,
                           volume=Decimal("1000")))
        return out

    async def get_bars_with_coverage(self, symbol, start, end):
        if not self._with_ref:
            return {"missing": [], "market_closed": [], "fill_failed": False,
                    "fingerprint": "", "adjusted": "forward",
                    "source": "astock_daily",
                    "series_ref_unavailable": self._unavailable}
        ref, _reason = self._build(
            source_id="astock_daily", symbol=symbol, adjusted="forward",
            as_of_max="2026-07-10", window_start=str(start), window_end=str(end),
            row_count=10, adjustment_anchor="2026-07-10",
            db_source="astock_daily",
        )
        return {"missing": [], "market_closed": [], "fill_failed": False,
                "fingerprint": "", "adjusted": "forward",
                "source": "astock_daily", "series_ref": ref}


@pytest.mark.asyncio
async def test_backtest_records_the_price_series_ref(client, auth_headers, app):
    """判据就是这条：`run_backtest` 落库含四个字段。

    删掉 ``_coverage_params`` 里的 ``params.update(_series_ref_params(...))``
    接线，这条会红——那正是"可选参数被重构整段删掉、全绿也拦不住"的形态。
    """
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    app.state.market_data_provider = _RefProvider()

    run = await _start_backtest(client, headers, sid)
    done = await _wait_terminal_spaced(client, headers, run["id"])
    assert done["status"] == "COMPLETED", done.get("error")

    ref = done["params"]["price_series_ref"]
    for key in ("source_id", "adjustment", "as_of_max", "fingerprint"):
        assert ref[key], f"{key} 缺失或为空"
    assert ref["symbol"] == "AAPL"
    assert "price_series_ref_unavailable" not in done["params"]


@pytest.mark.asyncio
async def test_backtest_records_why_there_is_no_ref(client, auth_headers, app):
    """出不来时留原因，不是留空——"问过、没有"要能查到。"""
    headers = await auth_headers()
    sid = await _make_strategy(client, headers)
    app.state.market_data_provider = _RefProvider(with_ref=False,
                                                 unavailable="caliber_unknown")

    run = await _start_backtest(client, headers, sid)
    done = await _wait_terminal_spaced(client, headers, run["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    assert "price_series_ref" not in done["params"]
    assert done["params"]["price_series_ref_unavailable"] == "caliber_unknown"


# ---------------------------------------------------------------------------
# 组合级风控闸的回测调用点（change4 3.1）
#
# 这一组测的是**调用点**，不是门的判据（判据在 fd-quant 有 38 条）。
# 之前 `replay_weights` 有 `risk_thresholds` 形参却没有任何调用方传值，
# 于是"回测里风控从不生效"这件事在全绿下无人发现——这三条就是那个洞的钉子。
# ---------------------------------------------------------------------------

WEIGHT_SPEC_RISK = {
    "kind": "weight",
    "universe": ["AAPL"],
    "rebalance": {"every_n_bars": 1},
    "weights_series": {"2026-01-01": {"AAPL": 1.0}},
}


def _risk_window() -> dict:
    end = date.today()
    start = end - timedelta(days=WINDOW_DAYS - 1)
    return {"start": start.isoformat(), "end": end.isoformat(),
            "initial_cash": "100000"}


@pytest.mark.asyncio
async def test_backtest_request_thresholds_reach_the_gate(client, auth_headers):
    """请求里给阈值 → run.params 出现 risk_events，且判定来自共享实现。"""
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=WEIGHT_SPEC_RISK)
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_risk_window(),
              "risk_thresholds": {"per_symbol_max": 0.5, "industry_max": 0.9,
                                  "drawdown_max": 0.9, "daily_loss_max": 0.9}},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    done = await _wait_terminal_spaced(client, headers, r.json()["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    events = done["params"]["risk_events"]
    assert events, "配了阈值却没判定记录：调用点没把阈值传给门"
    assert events[0]["verdict"]["status"] in ("ok", "breached", "unavailable")


@pytest.mark.asyncio
async def test_backtest_tight_threshold_actually_breaches(client, auth_headers):
    """单票 100% 权重 + 单票上限 20% → 必须触达，且点名 per_symbol。

    只断言"有记录"是不够的：门没真正吃到阈值时也可能记下一条 ok。
    """
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=WEIGHT_SPEC_RISK)
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_risk_window(),
              "risk_thresholds": {"per_symbol_max": 0.2, "industry_max": 0.9,
                                  "drawdown_max": 0.9, "daily_loss_max": 0.9}},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    done = await _wait_terminal_spaced(client, headers, r.json()["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    kinds = {i["kind"] for e in done["params"]["risk_events"]
             for i in e["verdict"]["items"]}
    assert "per_symbol" in kinds, f"阈值没传到判据：{kinds}"


@pytest.mark.asyncio
async def test_no_thresholds_means_no_verdicts_and_same_result(client, auth_headers):
    """不传阈值 → 没有 risk_events 键（"没判过"不等于"判过且通过"）。"""
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=WEIGHT_SPEC_RISK)
    run = await _start_backtest(client, headers, sid, _risk_window())
    done = await _wait_terminal_spaced(client, headers, run["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    assert "risk_events" not in done["params"]


@pytest.mark.asyncio
async def test_partial_thresholds_surface_as_unavailable_not_ok(client, auth_headers):
    """少给一个阈值 → unavailable 并点名缺项；绝不当成"通过"。"""
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=WEIGHT_SPEC_RISK)
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_risk_window(),
              "risk_thresholds": {"per_symbol_max": 0.5}},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    done = await _wait_terminal_spaced(client, headers, r.json()["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    statuses = {e["verdict"]["status"] for e in done["params"]["risk_events"]}
    assert statuses == {"unavailable"}, statuses


@pytest.mark.asyncio
async def test_weight_track_backtest_accepts_and_records_risk_overlay(
    client, auth_headers
):
    """权重轨带止损 → 接受并**真的生效**，来源与触发都落 run.params。

    2026-11-12 之前这里是显式 400（当时 `replay_weights` 没有 overlay pass，
    收下等于静默丢弃）。现在两条轨都支持，所以这条从"拒绝"翻成"接受"：
    必须能看见 `risk_config`，且若真触发过则 `risk_triggers` 在。
    """
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=WEIGHT_SPEC_RISK)
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_risk_window(), "risk": {"stop_loss_pct": "0.99"}},
        headers=headers,
    )
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]

    detail = None
    for _ in range(200):
        rr = await client.get(f"/api/v1/strategy-runs/{run_id}", headers=headers)
        detail = rr.json()
        if detail["status"] in ("COMPLETED", "FAILED"):
            break
        await asyncio.sleep(0.05)
    assert detail["status"] == "COMPLETED", detail.get("error")
    # 0.99 的止损在正常行情里不会触发 —— 验的是"配了就被记住"，不是"必触发"。
    assert detail["params"]["risk_config"]["stop_loss_pct"] == "0.99" or \
        float(detail["params"]["risk_config"]["stop_loss_pct"]) == pytest.approx(0.99)


@pytest.mark.asyncio
async def test_weight_backtest_attaches_requested_benchmark(client, auth_headers):
    """权重轨也要把基准附上结果，而不是只在参数里记一笔。

    2026-11-30 实测：MCP 透传 `benchmarks` 之后，权重轨 run 的
    `benchmark_config` 仍为 null——因为 `_attach_benchmarks` 只在单标的/走查路径被调用。
    这条用例判的是"结果里有基准记录"，不是"参数里有请求"。
    """
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=WEIGHT_SPEC_RISK)
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_risk_window(), "benchmarks": ["AAPL"]},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    done = await _wait_terminal_spaced(client, headers, r.json()["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    assert done["benchmark_config"] == ["AAPL"]
    results = done["benchmark_results"]
    assert results and results[0]["symbol"] == "AAPL"
    # 两种都算通过：可用则带相对指标；不可用则必须给出原因——静默省略才是失败。
    assert results[0]["available"] is True or results[0]["reason"]


# ---------------------------------------------------------------------------
# A-share trading rules layer (change: backtest-ashare-rules)
# ---------------------------------------------------------------------------


class _LimitPathProvider:
    """Deterministic close path anchored to today, for limit-up rule checks."""

    def __init__(self, closes, volumes=None):
        self._closes = closes
        self._volumes = volumes

    async def get_bars(self, symbol, timeframe, limit):
        from decimal import Decimal
        from fd_paper_trading.marketdata.provider import Bar

        today = date.today()
        n = len(self._closes)
        out = []
        for i, c in enumerate(self._closes):
            d = today - timedelta(days=n - 1 - i)
            px = Decimal(str(c))
            vol = Decimal(str(self._volumes[i])) if self._volumes else Decimal("10000")
            ts = int(datetime.combine(d, time.min, tzinfo=timezone.utc).timestamp())
            out.append(Bar(ts=ts, open=px, high=px, low=px, close=px, volume=vol))
        return out


_RULES_DCA_SPEC = {
    "kind": "template",
    "template": "dca",
    "symbol": "600519.SH",
    "params": {"interval_bars": 1, "quantity": 150},
}


@pytest.mark.asyncio
async def test_backtest_records_trading_rules_and_rule_skips(client, auth_headers, app):
    """规则层经 API 真的生效：params 里有 rules_config + 被拦那笔的 rule_skips。

    path: day2 close 11.00 vs day1 10.00 = 主板涨停 → 第二根 bar 的 DCA 买单被拦；
    同时 150 股按整手向下取整为 100。两条规则都有可查的记录。
    """
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=_RULES_DCA_SPEC)
    app.state.market_data_provider = _LimitPathProvider([10.00, 11.00, 11.00])

    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_window(), "trading_rules": {"enabled": True, "lot_size": 100}},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    started = r.json()
    assert started["params"]["trading_rules"]["enabled"] is True
    assert started["params"]["simulation_profile"]["trading_rules"]["mode"] == "on"

    done = await _wait_terminal_spaced(client, headers, started["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    params = done["params"]
    assert params["rules_config"]["enabled"] is True
    assert params["rules_config"]["lot_size"] == 100
    skips = params.get("rule_skips") or []
    assert any(s["reason"] == "limit_up" and s["side"] == "BUY" for s in skips), skips
    # day1 buy: 150 requested -> 100 filled (board lot); day2 blocked; day3 fills 100.
    assert done["stats"]["trade_count"] == 2


@pytest.mark.asyncio
async def test_backtest_without_trading_rules_is_unchanged(client, auth_headers, app):
    """不传 trading_rules：快照键不出现、profile 记 none、涨停日照样成交（逐位旧行为）。"""
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=_RULES_DCA_SPEC)
    app.state.market_data_provider = _LimitPathProvider([10.00, 11.00, 11.00])

    run = await _start_backtest(client, headers, sid)
    assert run["params"]["simulation_profile"]["trading_rules"] == {"mode": "none"}
    done = await _wait_terminal_spaced(client, headers, run["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    assert "rules_config" not in done["params"]
    assert "rule_skips" not in done["params"]
    assert "trading_rules" not in done["params"]
    assert done["stats"]["trade_count"] == 3  # every bar buys, limit-up included


@pytest.mark.asyncio
async def test_backtest_rejects_out_of_range_trading_rules(client, auth_headers):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=_RULES_DCA_SPEC)
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_window(), "trading_rules": {"enabled": True, "lot_size": 0}},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_window(), "trading_rules": {"enabled": True, "max_participation": 1.5}},
        headers=headers,
    )
    assert r.status_code == 422, r.text


# ---------------------------------------------------------------------------
# Backtest tear-sheet (change: backtest-tearsheet-and-scan)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tearsheet_html_is_deterministic_and_offline(client, auth_headers, app):
    """同一 run 重跑 tear-sheet：摘要一致、HTML 一致、无外链；JSON 形态是同一份数字。"""
    from fd_paper_trading.strategy.tearsheet import digest

    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=_RULES_DCA_SPEC)
    app.state.market_data_provider = _LimitPathProvider([10.00, 11.00, 10.50, 10.80])
    run = await _start_backtest(client, headers, sid)
    done = await _wait_terminal_spaced(client, headers, run["id"])
    assert done["status"] == "COMPLETED", done.get("error")

    r1 = await client.get(
        f"/api/v1/strategy-runs/{run['id']}/tearsheet", headers=headers
    )
    assert r1.status_code == 200, r1.text
    assert r1.headers["content-type"].startswith("text/html")
    assert "回测 Tear-sheet" in r1.text
    assert "http://" not in r1.text and "https://" not in r1.text
    assert "净值曲线" in r1.text and "月度收益热力" in r1.text
    d1 = r1.headers["x-tearsheet-digest"]

    r2 = await client.get(
        f"/api/v1/strategy-runs/{run['id']}/tearsheet", headers=headers
    )
    assert r2.headers["x-tearsheet-digest"] == d1
    assert r2.text == r1.text

    rj = await client.get(
        f"/api/v1/strategy-runs/{run['id']}/tearsheet?format=json", headers=headers
    )
    assert rj.status_code == 200, rj.text
    spec = rj.json()
    assert spec["schema"] == "fd-paper-trading.tearsheet.v1"
    assert rj.headers["x-tearsheet-digest"] == digest(spec) == d1
    assert len(spec["equity"]["points"]) == len(done["equity_points"])
    assert spec["kpis"]["trade_count"] == done["stats"]["trade_count"]
    assert spec["run"]["window"]["start"] == done["params"]["start"]

    bad = await client.get(
        f"/api/v1/strategy-runs/{run['id']}/tearsheet?format=pdf", headers=headers
    )
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_tearsheet_requires_run_ownership(client, auth_headers):
    headers = await auth_headers()
    sid = await _make_strategy(client, headers, spec=_RULES_DCA_SPEC)
    run = await _start_backtest(client, headers, sid)
    await _wait_terminal_spaced(client, headers, run["id"])

    other = await auth_headers(email="other@example.com")
    r = await client.get(
        f"/api/v1/strategy-runs/{run['id']}/tearsheet", headers=other
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Vectorised parameter scan with top-K event-driven verification
# (change: backtest-tearsheet-and-scan)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_param_scan_uses_vectorized_kernel_and_verifies_top_k(
    client, auth_headers, app
):
    """零成本 + 无规则 + sma_cross：走批量内核，Top-K 回代事件驱动复核且 parity 为真。"""
    headers = await auth_headers()
    spec = {
        "kind": "template", "template": "sma_cross", "symbol": "600519.SH",
        "params": {"fast": 2, "slow": 6, "quantity": 100},
    }
    sid = await _make_strategy(client, headers, spec=spec)
    closes = [10, 11, 12, 11, 10, 9, 10, 11, 12, 13, 12, 11,
              10, 9, 10, 11, 12, 13, 14, 13, 12]
    app.state.market_data_provider = _LimitPathProvider(closes)

    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_window(), "param_grid": {"fast": [2, 3], "slow": [6, 8, 10]},
              "sort_by": "sharpe"},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    done = await _wait_terminal_spaced(client, headers, r.json()["id"])
    assert done["status"] == "COMPLETED", done.get("error")

    engine = done["params"]["scan_engine"]
    assert engine["engine"] == "vectorized"
    assert engine["parity_ok"] is True, engine["parity_mismatches"]
    assert engine["verified_top_k"] == 5  # 6 combos, top-5 re-run event-driven
    assert engine["max_final_equity_rel_diff"] <= 1e-9

    rows = done["scan_results"]
    assert len(rows) == 6
    assert sum(1 for row in rows if row.get("verified")) == 5
    assert all("stats" in row and "params" in row for row in rows)
    # sorted by sharpe descending, None last
    sharpes = [(row.get("stats") or {}).get("sharpe") for row in rows]
    non_null = [s for s in sharpes if s is not None]
    assert non_null == sorted(non_null, reverse=True)
    assert sharpes == sorted(sharpes, key=lambda s: (s is None, -(s or 0)))


@pytest.mark.asyncio
async def test_param_scan_falls_back_to_event_driven_with_rules(
    client, auth_headers, app
):
    """启用 A 股规则层时内核不适用（它不模拟规则），必须回到事件驱动且标注 engine。"""
    headers = await auth_headers()
    spec = {
        "kind": "template", "template": "sma_cross", "symbol": "600519.SH",
        "params": {"fast": 2, "slow": 6, "quantity": 100},
    }
    sid = await _make_strategy(client, headers, spec=spec)
    closes = [10, 11, 12, 11, 10, 9, 10, 11, 12, 13, 12, 11,
              10, 9, 10, 11, 12, 13, 14, 13, 12]
    app.state.market_data_provider = _LimitPathProvider(closes)

    r = await client.post(
        f"/api/v1/strategies/{sid}/backtests",
        json={**_window(), "param_grid": {"fast": [2, 3], "slow": [6, 8]},
              "trading_rules": {"enabled": True, "lot_size": 100}},
        headers=headers,
    )
    assert r.status_code == 202, r.json()
    done = await _wait_terminal_spaced(client, headers, r.json()["id"])
    assert done["status"] == "COMPLETED", done.get("error")
    assert done["params"]["scan_engine"]["engine"] == "event_driven"
    rows = done["scan_results"]
    assert len(rows) == 4
    assert all(row.get("verified") is None for row in rows)
