"""FACET solution-ops/v1 读面（securities-trading / 模拟盘）。

匿名、只读、脱敏：聚合模拟盘账本（账户/订单/成交/策略运行）并探测
A 股行情源水位与资产类别路由。不返回用户信息、余额、内部主机/DSN/凭据；
行情源不可达或水位缺失时如实报 fail，不做派生兜底。
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import text

router = APIRouter()

SCHEMA = "solution-ops/v1"
DOMAIN = "securities-trading"
SOLUTION = "paper-trading"
TITLE = "模拟盘 · FACET solution ops"
WATERMARK_TIMEOUT_SECONDS = 6.0
_CST = timezone(timedelta(hours=8))


def _now_cst() -> str:
    return datetime.now(_CST).isoformat(timespec="seconds")


def _check(check_id: str, label: str, ok: bool, detail: str) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "ok": ok,
        "status": "pass" if ok else "fail",
        "detail": detail,
    }


def _signal(signal_id: str, label: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"id": signal_id, "label": label, "ok": ok, "detail": detail}


def _metric(
    metric_id: str,
    label: str,
    value: Any,
    status: str,
    threshold: str,
    source: str = "fd-paper-trading:solution-ops",
) -> dict[str, Any]:
    return {
        "id": metric_id,
        "label": label,
        "value": value,
        "status": status,
        "threshold": threshold,
        "source": source,
    }


async def _db_snapshot(app: Any) -> dict[str, Any]:
    """只读聚合；失败直接抛出，由调用方转成真实 fail。"""
    started = time.perf_counter()
    async with app.state.db.session_factory() as session:
        await session.execute(text("SELECT 1"))

        async def one(sql: str) -> int:
            value = (await session.execute(text(sql))).scalar_one()
            return int(value or 0)

        accounts = await one("SELECT count(*) FROM accounts")
        negative_cash = await one(
            "SELECT count(*) FROM accounts WHERE cash_balance < 0"
        )
        orders = await one("SELECT count(*) FROM orders")
        fills = await one("SELECT count(*) FROM fills")
        open_orders = await one(
            "SELECT count(*) FROM orders WHERE status IN "
            "('PENDING', 'SUBMITTED', 'OPEN', 'PARTIALLY_FILLED')"
        )
        strategies = await one("SELECT count(*) FROM strategies")
        runs = await one("SELECT count(*) FROM strategy_runs")
        error_runs = await one(
            "SELECT count(*) FROM strategy_runs "
            "WHERE status IN ('ERROR', 'FAILED')"
        )
    return {
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "accounts": accounts,
        "negative_cash_accounts": negative_cash,
        "orders": orders,
        "fills": fills,
        "open_orders": open_orders,
        "strategies": strategies,
        "strategy_runs": runs,
        "error_runs": error_runs,
    }


async def _market_snapshot(provider: Any) -> dict[str, Any]:
    """探测行情路由类别与 A 股源水位；只输出脱敏读数。"""
    classes: list[str] = []
    classes_error = ""
    classes_fn = getattr(provider, "classes", None)
    if callable(classes_fn):
        try:
            for item in classes_fn():
                classes.append(getattr(item, "value", str(item)))
        except Exception as exc:  # noqa: BLE001
            classes_error = type(exc).__name__
    else:
        classes_error = "未暴露资产类别"

    wm: dict[str, Any] | None = None
    wm_error = ""
    wm_fn = getattr(provider, "source_watermark", None)
    if callable(wm_fn):
        try:
            wm = await asyncio.wait_for(
                wm_fn(), timeout=WATERMARK_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            wm_error = f"探测超时（>{WATERMARK_TIMEOUT_SECONDS:.0f}s）"
        except Exception as exc:  # noqa: BLE001
            wm_error = f"探测异常（{type(exc).__name__}）"
    else:
        wm_error = "当前行情提供方未暴露水位"

    return {
        "classes": classes,
        "classes_error": classes_error,
        "watermark": wm if isinstance(wm, dict) else None,
        "watermark_error": wm_error,
    }


def _watermark_view(wm: dict[str, Any] | None, error: str) -> tuple[bool, str, dict[str, Any]]:
    """把水位归一成可公开的读数和 detail，绝不透传原始 URL/DSN。"""
    if wm is None:
        detail = error or "行情源未返回水位"
        return False, detail, {"status": "unavailable", "as_of": None}

    status = str(wm.get("status") or "unknown")
    as_of = wm.get("as_of")
    source_id = str(wm.get("source_id") or "cn_equity")
    method = wm.get("method")
    method_note = f"，method={method}" if isinstance(method, str) and method else ""
    ok = status == "ok" and bool(as_of)
    if ok:
        detail = (
            f"A 股日线源水位 {source_id}：{as_of}"
            f"（status=ok{method_note}）"
        )
    else:
        detail = (
            f"A 股日线源水位不可用：{source_id}，status={status}，"
            f"as_of={as_of or '无'}"
        )
    public: dict[str, Any] = {
        "status": status, "as_of": as_of, "source_id": source_id
    }
    if isinstance(method, str) and method:
        public["method"] = method
    return ok, detail, public


def _routing_view(market: dict[str, Any]) -> tuple[bool, str]:
    classes = list(market.get("classes") or [])
    if market.get("classes_error"):
        return False, f"行情路由不可读：{market['classes_error']}"
    ok = "cn_equity" in classes
    shown = " / ".join(classes) if classes else "无"
    return ok, f"行情路由 {len(classes)} 类：{shown}"


def build_snapshot(
    *,
    db: dict[str, Any] | None,
    db_error: str,
    market: dict[str, Any],
) -> dict[str, Any]:
    generated_at = _now_cst()
    db_ok = db is not None
    m = db or {
        "latency_ms": 0,
        "accounts": 0,
        "negative_cash_accounts": 0,
        "orders": 0,
        "fills": 0,
        "open_orders": 0,
        "strategies": 0,
        "strategy_runs": 0,
        "error_runs": 0,
    }

    wm_ok, wm_detail, wm_public = _watermark_view(
        market.get("watermark"), market.get("watermark_error", "")
    )
    routing_ok, routing_detail = _routing_view(market)

    if db_ok:
        service_detail = f"API 可达；数据库可读（{m['latency_ms']}ms）"
        accounts_ok = m["accounts"] >= 1 and m["negative_cash_accounts"] == 0
        accounts_detail = (
            f"模拟账户 {m['accounts']} 个；负现金账户 "
            f"{m['negative_cash_accounts']} 个"
        )
        ledger_detail = (
            f"订单 {m['orders']} 笔（未结 {m['open_orders']} 笔）、"
            f"成交 {m['fills']} 笔"
        )
        runs_ok = m["error_runs"] == 0
        runs_detail = (
            f"策略 {m['strategies']} 个、运行 {m['strategy_runs']} 次、"
            f"异常运行 {m['error_runs']} 次"
        )
    else:
        service_detail = f"API 可达；数据库不可读（{db_error}）"
        accounts_ok = False
        accounts_detail = "数据库不可读，无法核验模拟账户"
        ledger_detail = "数据库不可读，无法读取订单/成交"
        runs_ok = False
        runs_detail = "数据库不可读，无法核验策略运行"

    # 路由检查与数据库无关；水位检查独立失败。
    checks = [
        _check("service_health", "核心服务与数据库探针", db_ok, service_detail),
        _check(
            "paper_accounts",
            "模拟账户与现金完整性",
            db_ok and accounts_ok,
            accounts_detail,
        ),
        _check(
            "order_fill_ledger",
            "订单/成交流水可读",
            db_ok,
            ledger_detail,
        ),
        _check(
            "strategy_runs_health",
            "策略运行健康度",
            db_ok and runs_ok,
            runs_detail,
        ),
        _check("market_data_cn", "A 股行情源水位", wm_ok, wm_detail),
        _check(
            "market_data_routing",
            "行情资产类别路由",
            routing_ok,
            routing_detail,
        ),
    ]
    counts = {"pass": 0, "warn": 0, "fail": 0, "blocked": 0}
    for c in checks:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    eval_status = "pass" if counts["fail"] == 0 else "fail"
    summary = (
        f"{len(checks)} 项模拟盘验证检查：pass {counts['pass']}、"
        f"warn {counts['warn']}、fail {counts['fail']}、blocked {counts['blocked']}"
        "（pass 仅表示该项实测通过）"
    )

    if db_ok:
        db_signal_detail = (
            f"可读 · {m['latency_ms']}ms · 账户 {m['accounts']} / "
            f"订单 {m['orders']} / 成交 {m['fills']} / "
            f"策略 {m['strategies']} / 运行 {m['strategy_runs']}"
        )
    else:
        db_signal_detail = f"数据库不可读（{db_error}）"

    cash_ok = db_ok and accounts_ok
    cash_detail = (
        f"负现金账户 {m['negative_cash_accounts']} 个 · "
        f"账户 {m['accounts']} 个"
        if db_ok
        else "数据库不可读，现金读数缺失"
    )
    signals = [
        _signal("service:paper-trading", "模拟盘 API", True, "API 可达"),
        _signal("db:paper_trading", "模拟盘数据库", db_ok, db_signal_detail),
        _signal("ledger:cash_integrity", "账户现金完整性", cash_ok, cash_detail),
        _signal("market:cn_watermark", "A 股行情源水位", wm_ok, wm_detail),
        _signal("market:routing", "行情类别路由", routing_ok, routing_detail),
        _signal(
            "runs:error_runs",
            "策略异常运行",
            db_ok and runs_ok,
            f"异常运行 {m['error_runs']} 次" if db_ok else "数据库不可读",
        ),
    ]
    mon_status = "pass" if all(s["ok"] for s in signals) else "fail"

    metrics: list[dict[str, Any]] = [
        _metric(
            "service_db",
            "核心服务 + 数据库",
            "1/1" if db_ok else "0/1",
            "pass" if db_ok else "fail",
            "API 可达且数据库可读",
        ),
        _metric(
            "accounts",
            "模拟账户",
            m["accounts"] if db_ok else "unavailable",
            "pass" if (db_ok and m["accounts"] >= 1) else "fail",
            "≥ 1 个模拟账户",
            "fd-paper-trading:accounts",
        ),
        _metric(
            "negative_cash_accounts",
            "负现金账户",
            m["negative_cash_accounts"] if db_ok else "unavailable",
            "pass" if (db_ok and m["negative_cash_accounts"] == 0) else "fail",
            "= 0",
            "fd-paper-trading:accounts",
        ),
        _metric(
            "orders",
            "订单数",
            m["orders"] if db_ok else "unavailable",
            "info",
            "只读计数",
            "fd-paper-trading:orders",
        ),
        _metric(
            "fills",
            "成交数",
            m["fills"] if db_ok else "unavailable",
            "info",
            "只读计数",
            "fd-paper-trading:fills",
        ),
        _metric(
            "open_orders",
            "未结订单",
            m["open_orders"] if db_ok else "unavailable",
            "info",
            "只读计数",
            "fd-paper-trading:orders",
        ),
        _metric(
            "strategies",
            "策略数",
            m["strategies"] if db_ok else "unavailable",
            "info",
            "只读计数",
            "fd-paper-trading:strategies",
        ),
        _metric(
            "strategy_runs",
            "策略运行数",
            m["strategy_runs"] if db_ok else "unavailable",
            "info",
            "只读计数",
            "fd-paper-trading:strategy_runs",
        ),
        _metric(
            "error_runs",
            "异常策略运行",
            m["error_runs"] if db_ok else "unavailable",
            "pass" if (db_ok and m["error_runs"] == 0) else "fail",
            "= 0",
            "fd-paper-trading:strategy_runs",
        ),
        _metric(
            "cn_watermark",
            "A 股行情源水位",
            wm_public.get("as_of") or wm_public.get("status"),
            "pass" if wm_ok else "fail",
            "status=ok 且 as_of 非空",
            "fd-paper-trading:astock_daily",
        ),
        _metric(
            "market_classes",
            "行情类别路由",
            len(market.get("classes") or []),
            "pass" if routing_ok else "fail",
            "包含 cn_equity 且至少 1 类",
            "fd-paper-trading:marketdata",
        ),
    ]

    return {
        "schema": SCHEMA,
        "domain": DOMAIN,
        "solution": SOLUTION,
        "title": TITLE,
        "generated_at": generated_at,
        "available": True,
        "evaluation": {
            "available": True,
            "status": eval_status,
            "summary": summary,
            "counts": counts,
            "checks": checks,
        },
        "monitoring": {
            "available": True,
            "status": mon_status,
            "source": "fd-paper-trading:solution-ops",
            "generated_at": generated_at,
            "signals": signals,
        },
        "metrics": metrics,
        "honesty": [
            "读数由模拟盘账本只读聚合与行情源水位探测组成；不含用户信息、余额、内部主机、数据库连接或凭据",
            "pass 仅表示该项实测通过；零订单/零策略运行是当前真实样本，不据此判失败也不虚增样本",
            "行情源分片不可达时，仅水位可由 DAAS 日线镜像自证（响应显式标注 method），不伪造或替代行情价格",
        ],
    }


@router.get("/api/solution/securities-trading/ops")
async def solution_ops(request: Request) -> dict[str, Any]:
    """匿名只读 FACET solution-ops/v1 快照。"""
    db: dict[str, Any] | None = None
    db_error = ""
    try:
        db = await _db_snapshot(request.app)
    except Exception as exc:  # 不把连接串/异常文本写进响应
        db_error = type(exc).__name__

    provider = getattr(request.app.state, "market_data_provider", None)
    if provider is None:
        market = {
            "classes": [],
            "classes_error": "未配置行情提供方",
            "watermark": None,
            "watermark_error": "未配置行情提供方",
        }
    else:
        market = await _market_snapshot(provider)

    return build_snapshot(db=db, db_error=db_error, market=market)