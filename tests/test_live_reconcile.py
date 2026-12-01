"""Startup reconciliation, held-on-mismatch, and stable live order identity."""

from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from fd_paper_trading.live.gate import LiveGateError, assert_live_allowed, enable
from fd_paper_trading.live.reconcile import (
    apply,
    compare_positions,
    reconcile_account,
)
from fd_paper_trading.live.submit import LiveOrderSubmitter, client_order_id_for


def _account():
    return SimpleNamespace(live_execution={})


def test_positions_compare_in_both_directions():
    ok = compare_positions({"AAPL.US": Decimal("1")}, {"AAPL.US": Decimal("1")})
    assert ok.ok
    missing_venue = compare_positions({"AAPL.US": Decimal("1")}, {})
    missing_local = compare_positions({}, {"BTC.US": Decimal("0.5")})
    assert not missing_venue.ok and "AAPL.US" in missing_venue.mismatches[0]
    assert not missing_local.ok and "BTC.US" in missing_local.mismatches[0]


@pytest.mark.asyncio
async def test_mismatch_holds_live_and_clean_run_clears_it():
    account = _account()
    enable(account, venue="BINANCE", environment="testnet", credential_ref="k8s:x")

    async def venue_snapshot(_account):
        return {"BTC-USD.US": Decimal("0.5")}

    report = await reconcile_account(account, {}, venue_snapshot)
    assert not report.ok
    with pytest.raises(LiveGateError) as exc:
        assert_live_allowed(account)
    assert exc.value.code == "live_held"

    async def matching(_account):
        return {"BTC-USD.US": Decimal("0.5")}

    clean = await reconcile_account(account, {"BTC-USD.US": Decimal("0.5")}, matching)
    assert clean.ok
    assert_live_allowed(account)  # hold cleared by a clean reconciliation


@pytest.mark.asyncio
async def test_unanswered_snapshot_holds_never_matches():
    account = _account()
    enable(account, venue="BINANCE", environment="testnet", credential_ref="k8s:x")

    async def broken(_account):
        raise TimeoutError("venue unreachable")

    report = await reconcile_account(account, {}, broken)
    assert not report.ok
    assert "unavailable" in report.mismatches[0]
    assert account.live_execution["held"] == "reconciliation_mismatch"


def test_clean_report_clears_hold():
    account = _account()
    apply(account, compare_positions({}, {}))
    assert "held" not in account.live_execution


def test_retried_submission_reaches_the_venue_once():
    calls = []
    submitter = LiveOrderSubmitter(
        lambda coid, order, run_id: calls.append((coid, run_id))
    )
    run_id = uuid4()
    order = SimpleNamespace(id=uuid4(), client_order_id=None, strategy_run_id=run_id)

    first = submitter.submit(order)
    retried = submitter.submit(order)

    assert len(calls) == 1
    assert first == retried
    assert first.client_order_id == client_order_id_for(order)
    # Attribution survives the retry: a live fill can be traced to the run.
    assert first.strategy_run_id == str(run_id)


def test_client_identity_is_stable_and_distinct():
    a = SimpleNamespace(id=uuid4(), client_order_id=None)
    b = SimpleNamespace(id=uuid4(), client_order_id="user-supplied")
    assert client_order_id_for(a) == client_order_id_for(a)
    assert client_order_id_for(a) != client_order_id_for(b)
    assert client_order_id_for(b) == "user-supplied"


@pytest.mark.asyncio
async def test_kill_switch_cancels_resting_live_orders_only(
    app, client, auth_headers, create_account
):
    from uuid import UUID

    from sqlalchemy import select
    from fd_paper_trading.persistence.models import Account, Order

    h = await auth_headers("live-kill@example.com")
    aid = (await create_account(h, starting_balance=Decimal("100000"))).json()["id"]
    await client.put(f"/api/v1/accounts/{aid}/live", json={
        "enabled": True, "venue": "BINANCE", "environment": "testnet",
        "credential_ref": "k8s:x",
    }, headers=h)

    async with app.state.db.session_factory() as session:
        account = (await session.execute(
            select(Account).where(Account.id == UUID(aid)))).scalar_one()
        for mode in ("live", "paper"):
            session.add(Order(
                account_id=account.id, user_id=account.user_id,
                instrument_id="BTC-USD.BINANCE", symbol="BTC-USD",
                side="BUY", order_type="LIMIT", quantity=Decimal("0.01"),
                limit_price=Decimal("60000"), status="OPEN",
                execution_mode=mode,
            ))
        await session.commit()

    r = await client.delete(f"/api/v1/accounts/{aid}/live", headers=h)
    assert r.status_code == 200 and r.json()["enabled"] is False

    async with app.state.db.session_factory() as session:
        rows = (await session.execute(
            select(Order).where(Order.account_id == UUID(aid)))).scalars().all()
    by_mode = {o.execution_mode: o.status for o in rows}
    assert by_mode["live"] == "CANCELLED"
    assert by_mode["paper"] == "OPEN"  # paper is unaffected by the kill switch
