"""API-level multi-asset behaviour (change `multi-asset-trading`, tasks 4.5/4.7)."""

from decimal import Decimal


async def test_account_declares_asset_classes(client, auth_headers, place_order):
    h = await auth_headers("multi@example.com")
    r = await client.post(
        "/api/v1/accounts",
        json={"name": "cn-only", "starting_balance": "100000", "asset_classes": ["cn_equity"]},
        headers=h,
    )
    assert r.status_code == 201
    acct = r.json()
    assert acct["asset_classes"] == ["cn_equity"]

    # AAPL resolves on the SIM venue as us_equity -> not in the declared set.
    order = await place_order(h, acct["id"], symbol="AAPL", quantity="10")
    assert order.status_code == 400
    assert order.json()["error"]["code"] == "asset_class_not_allowed"


async def test_fractional_equity_quantity_rejected(client, auth_headers, create_account, place_order):
    h = await auth_headers("frac@example.com")
    acct = (await create_account(h, starting_balance=Decimal("100000"))).json()
    order = await place_order(h, acct["id"], symbol="AAPL", quantity="10.5")
    assert order.status_code == 400
    assert order.json()["error"]["code"] == "invalid_quantity"


async def test_account_summary_reports_currency_buckets(client, auth_headers, create_account):
    h = await auth_headers("buckets@example.com")
    acct = (await create_account(h, starting_balance=Decimal("100000"))).json()
    r = await client.get(f"/api/v1/accounts/{acct['id']}", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["equity_by_currency"] == {"USD": "100000.0000"}
    assert body["multi_currency"] is False
