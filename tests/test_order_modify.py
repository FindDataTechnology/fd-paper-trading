"""Order amend (PATCH) and account bulk-cancel (DELETE)."""

from decimal import Decimal


def _dec(v) -> Decimal:
    return Decimal(str(v))


async def _resting_limit(client, auth_headers, create_account, place_order, price="1.00", qty="10"):
    h = await auth_headers("alice@example.com")
    acct = (await create_account(h, starting_balance=Decimal("100000"))).json()
    aid = acct["id"]
    r = await place_order(
        h, aid, symbol="AAPL", side="BUY", order_type="LIMIT", quantity=qty, limit_price=price
    )
    assert r.status_code == 202, r.text
    order = r.json()
    assert order["status"] == "OPEN"
    return h, aid, order


async def test_amend_price_keeps_quantity(client, auth_headers, create_account, place_order):
    h, aid, order = await _resting_limit(client, auth_headers, create_account, place_order)
    oid = order["id"]

    r = await client.patch(
        f"/api/v1/orders/{oid}", json={"limit_price": "2.00"}, headers=h
    )
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["status"] == "OPEN"
    assert _dec(new["limit_price"]) == Decimal("2.00")
    assert _dec(new["quantity"]) == Decimal("10")  # carried over
    assert new["replaces_order_id"] == oid

    # Original is now CANCELLED, and the book holds only the replacement.
    old = (await client.get(f"/api/v1/orders/{oid}", headers=h)).json()
    assert old["status"] == "CANCELLED"
    book = (await client.get(f"/api/v1/accounts/{aid}/orders?status=OPEN", headers=h)).json()
    assert [o["id"] for o in book] == [new["id"]]


async def test_amend_quantity_keeps_price(client, auth_headers, create_account, place_order):
    h, aid, order = await _resting_limit(client, auth_headers, create_account, place_order)
    r = await client.patch(f"/api/v1/orders/{order['id']}", json={"quantity": "5"}, headers=h)
    assert r.status_code == 200, r.text
    new = r.json()
    assert _dec(new["quantity"]) == Decimal("5")
    assert _dec(new["limit_price"]) == Decimal("1.00")


async def test_amend_refused_for_non_resting_order(client, auth_headers, create_account, place_order):
    h = await auth_headers("alice@example.com")
    acct = (await create_account(h, starting_balance=Decimal("100000"))).json()
    aid = acct["id"]
    filled = (
        await place_order(h, aid, symbol="AAPL", side="BUY", order_type="MARKET", quantity="10")
    ).json()
    assert filled["status"] == "FILLED"

    r = await client.patch(
        f"/api/v1/orders/{filled['id']}", json={"quantity": "5"}, headers=h
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "not_modifiable"


async def test_amend_rolls_back_when_replacement_rejected(
    client, auth_headers, create_account, place_order
):
    h, aid, order = await _resting_limit(client, auth_headers, create_account, place_order)
    oid = order["id"]

    # Amend to a size the cash cannot cover -> replacement rejected; the original
    # must remain OPEN (the cancel rolled back with the transaction).
    r = await client.patch(
        f"/api/v1/orders/{oid}", json={"quantity": "10000000"}, headers=h
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "insufficient_buying_power"

    old = (await client.get(f"/api/v1/orders/{oid}", headers=h)).json()
    assert old["status"] == "OPEN"
    book = (await client.get(f"/api/v1/accounts/{aid}/orders?status=OPEN", headers=h)).json()
    assert [o["id"] for o in book] == [oid]


async def test_modify_requires_a_field(client, auth_headers, create_account, place_order):
    h, aid, order = await _resting_limit(client, auth_headers, create_account, place_order)
    r = await client.patch(f"/api/v1/orders/{order['id']}", json={}, headers=h)
    assert r.status_code == 422  # pydantic validation: nothing to change


async def test_bulk_cancel_cancels_all_and_is_idempotent(
    client, auth_headers, create_account, place_order
):
    h = await auth_headers("alice@example.com")
    acct = (await create_account(h, starting_balance=Decimal("100000"))).json()
    aid = acct["id"]
    ids = []
    for _ in range(3):
        r = await place_order(
            h, aid, symbol="AAPL", side="BUY", order_type="LIMIT", quantity="1", limit_price="1.00"
        )
        ids.append(r.json()["id"])

    r = await client.delete(f"/api/v1/accounts/{aid}/orders", headers=h)
    assert r.status_code == 200, r.text
    got = {o["id"] for o in r.json()}
    assert got == set(ids)
    assert all(o["status"] == "CANCELLED" for o in r.json())

    # Idempotent: nothing active remains.
    again = await client.delete(f"/api/v1/accounts/{aid}/orders", headers=h)
    assert again.status_code == 200
    assert again.json() == []


async def test_bulk_cancel_foreign_account_is_empty(
    client, auth_headers, create_account, place_order
):
    alice = await auth_headers("alice@example.com")
    acct = (await create_account(alice, starting_balance=Decimal("100000"))).json()
    await place_order(
        alice, acct["id"], symbol="AAPL", side="BUY", order_type="LIMIT", quantity="1", limit_price="1.00"
    )

    bob = await auth_headers("bob@example.com")
    r = await client.delete(f"/api/v1/accounts/{acct['id']}/orders", headers=bob)
    assert r.status_code == 200
    assert r.json() == []

    # Alice's order is untouched.
    book = (
        await client.get(f"/api/v1/accounts/{acct['id']}/orders?status=OPEN", headers=alice)
    ).json()
    assert len(book) == 1
