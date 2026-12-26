"""solution-ops/v1 读面测试（securities-trading / 模拟盘）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from fd_paper_trading.api.app import create_app
from fd_paper_trading.marketdata.provider import AssetClass
from fd_paper_trading.persistence.base import init_db


class FakeProvider:
    supported_timeframes = ("1d",)

    def __init__(self, watermark: dict | None = None):
        self._watermark = watermark

    def classes(self):
        return (
            AssetClass.CN_EQUITY,
            AssetClass.US_EQUITY,
            AssetClass.CRYPTO_SPOT,
        )

    async def source_watermark(self):
        return self._watermark


async def _client(provider: FakeProvider, db_url: str = "sqlite+aiosqlite://"):
    application = create_app(
        database_url=db_url,
        market_data_provider=provider,
        web_dist_dir=Path("/nonexistent-web-dist"),
    )
    await init_db(application.state.db)
    transport = ASGITransport(app=application)
    return application, AsyncClient(transport=transport, base_url="http://test")


async def test_solution_ops_pass_with_account_and_watermark():
    provider = FakeProvider(
        {"source_id": "astock_daily", "as_of": "2026-12-26", "status": "ok"}
    )
    application, client = await _client(provider)
    try:
        async with client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "ops@example.com", "password": "password123"},
            )
            assert reg.status_code in (200, 201), reg.text
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "ops@example.com", "password": "password123"},
            )
            token = login.json()["access_token"]
            account = await client.post(
                "/api/v1/accounts",
                json={"name": "default"},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert account.status_code == 201, account.text

            resp = await client.get("/api/solution/securities-trading/ops")
            assert resp.status_code == 200
            body = resp.json()
            assert body["schema"] == "solution-ops/v1"
            assert body["domain"] == "securities-trading"
            checks = {c["id"]: c for c in body["evaluation"]["checks"]}
            assert checks["service_health"]["ok"] is True
            assert checks["paper_accounts"]["ok"] is True
            assert checks["order_fill_ledger"]["ok"] is True
            assert checks["strategy_runs_health"]["ok"] is True
            assert checks["market_data_cn"]["ok"] is True
            assert checks["market_data_routing"]["ok"] is True
            assert body["evaluation"]["status"] == "pass"
            assert body["monitoring"]["status"] == "pass"
            signals = {s["id"]: s for s in body["monitoring"]["signals"]}
            assert signals["market:cn_watermark"]["ok"] is True
    finally:
        await application.state.db.engine.dispose()


async def test_solution_ops_reports_cn_watermark_gap():
    provider = FakeProvider(
        {"source_id": "astock_daily", "as_of": None, "status": "no_data"}
    )
    application, client = await _client(provider)
    try:
        async with client:
            resp = await client.get("/api/solution/securities-trading/ops")
            assert resp.status_code == 200
            body = resp.json()
            checks = {c["id"]: c for c in body["evaluation"]["checks"]}
            assert checks["market_data_routing"]["ok"] is True
            assert checks["market_data_cn"]["ok"] is False
            assert checks["market_data_cn"]["status"] == "fail"
            assert body["evaluation"]["status"] == "fail"
            assert body["monitoring"]["status"] == "fail"
            text = resp.text
            assert "no_data" in text
            assert "svc.cluster.local" not in text
            assert "postgres" not in text.lower()
    finally:
        await application.state.db.engine.dispose()


async def test_solution_ops_reports_db_failure(tmp_path):
    provider = FakeProvider(
        {"source_id": "astock_daily", "as_of": "2026-12-26", "status": "ok"}
    )
    bad_url = f"sqlite+aiosqlite:///{tmp_path / 'missing' / 'paper.db'}"
    application = create_app(
        database_url=bad_url,
        market_data_provider=provider,
        web_dist_dir=Path("/nonexistent-web-dist"),
    )
    transport = ASGITransport(app=application)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/solution/securities-trading/ops")
            assert resp.status_code == 200
            body = resp.json()
            checks = {c["id"]: c for c in body["evaluation"]["checks"]}
            assert checks["service_health"]["ok"] is False
            assert checks["service_health"]["status"] == "fail"
            assert body["evaluation"]["status"] == "fail"
            assert "missing" not in resp.text
    finally:
        await application.state.db.engine.dispose()