"""Live execution gate: off by default, testnet-first, no secrets echoed."""

from __future__ import annotations

from decimal import Decimal


async def _live(client, headers, aid):
    return await client.get(f"/api/v1/accounts/{aid}/live", headers=headers)


async def _set_live(client, headers, aid, **body):
    return await client.put(f"/api/v1/accounts/{aid}/live", json=body, headers=headers)


async def _make_account(client, create_account, headers) -> str:
    return (await create_account(headers, starting_balance=Decimal("100000"))).json()["id"]


async def test_live_is_off_by_default(client, auth_headers, create_account):
    h = await auth_headers("live1@example.com")
    aid = await _make_account(client, create_account, h)
    r = await _live(client, h, aid)
    assert r.status_code == 200
    assert r.json() == {
        "enabled": False, "venue": "", "environment": "", "credentials_configured": False,
    }


async def test_enable_testnet_and_never_echo_credentials(client, auth_headers, create_account):
    h = await auth_headers("live2@example.com")
    aid = await _make_account(client, create_account, h)
    r = await _set_live(client, h, aid, enabled=True, venue="BINANCE",
                        environment="testnet", credential_ref="k8s:binance-testnet")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["enabled"] is True and body["environment"] == "testnet"
    assert body["credentials_configured"] is True
    assert "credential_ref" not in body and "k8s:binance-testnet" not in r.text


async def test_production_requires_operator_enablement(client, auth_headers, create_account):
    h = await auth_headers("live3@example.com")
    aid = await _make_account(client, create_account, h)
    r = await _set_live(client, h, aid, enabled=True, venue="BINANCE",
                        environment="production", credential_ref="k8s:x")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "production_disabled"


async def test_missing_credential_ref_is_rejected(client, auth_headers, create_account):
    h = await auth_headers("live4@example.com")
    aid = await _make_account(client, create_account, h)
    r = await _set_live(client, h, aid, enabled=True, venue="BINANCE", environment="testnet")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "missing_credentials"


async def test_live_order_rejected_until_runtime_is_installed(client, auth_headers, create_account):
    h = await auth_headers("live5@example.com")
    aid = await _make_account(client, create_account, h)
    payload = {"account_id": aid, "symbol": "AAPL", "side": "BUY",
               "order_type": "MARKET", "quantity": "1", "execution_mode": "live"}

    off = await client.post("/api/v1/orders", json=payload, headers=h)
    assert off.status_code == 400 and off.json()["error"]["code"] == "live_not_enabled"

    await _set_live(client, h, aid, enabled=True, venue="BINANCE",
                    environment="testnet", credential_ref="k8s:y")
    on = await client.post("/api/v1/orders", json=payload, headers=h)
    assert on.status_code == 400
    assert on.json()["error"]["code"] == "live_runtime_unavailable"


async def test_paper_orders_unaffected_and_kill_switch_disables(
    client, auth_headers, create_account, place_order
):
    h = await auth_headers("live6@example.com")
    aid = await _make_account(client, create_account, h)
    await _set_live(client, h, aid, enabled=True, venue="BINANCE",
                    environment="testnet", credential_ref="k8s:z")

    paper = await place_order(h, aid, symbol="AAPL", quantity="1")
    assert paper.status_code == 202 and paper.json()["status"] == "FILLED"

    r = await client.delete(f"/api/v1/accounts/{aid}/live", headers=h)
    assert r.status_code == 200 and r.json()["enabled"] is False
