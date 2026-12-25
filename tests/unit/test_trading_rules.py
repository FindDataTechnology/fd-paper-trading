"""A-share trading rules layer (change: backtest-ashare-rules) — pure + replay tests.

Three layers asserted separately so a failure names the layer that broke:

1. pure rule arithmetic (``trading_rules``): board price-limit inference, band
   rounding, suspension / limit blocks, board-lot sizing, participation cap,
   minimum commission;
2. replay integration on both tracks: default-off is bit-identical, and each
   rule visibly blocks / resizes a signal *and* leaves a ``rule_skips`` record
   (never a silent disappearance);
3. provenance: simulation profile + run comparison treat "rules on with
   different parameters" as non-comparable, while an old profile (no
   ``trading_rules`` key) lines up with ``mode: none``.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from fd_paper_trading.execution.costs import CostModel
from fd_paper_trading.marketdata.provider import Bar
from fd_paper_trading.strategy import StrategyContext, replay, validate_spec
from fd_paper_trading.strategy.simulation_profile import build_profile
from fd_paper_trading.strategy.trading_rules import (
    TradingRules,
    TradingRulesError,
    default_price_limit_pct,
    entry_block_reason,
    price_limit_band,
    size_order,
    with_min_commission,
)
from fd_paper_trading.strategy.weight_backtester import replay_weights


def _bar(day: int, close: str, volume: str = "10000") -> Bar:
    ts = int(datetime(2026, 1, day, tzinfo=timezone.utc).timestamp())
    px = Decimal(close)
    return Bar(ts=ts, open=px, high=px, low=px, close=px, volume=Decimal(volume))


def _bars(closes, volumes=None) -> list[Bar]:
    return [
        _bar(i + 1, str(c), volumes[i] if volumes else "10000")
        for i, c in enumerate(closes)
    ]


class _Lambda:
    def __init__(self, fn):
        self._fn = fn

    async def evaluate(self, ctx: StrategyContext) -> None:
        self._fn(ctx)


async def _replay(closes, fn, *, volumes=None, cash="100000", costs=None,
                  rules=None, symbol="600519.SH"):
    return await replay(
        _bars(closes, volumes),
        _Lambda(fn),
        Decimal(cash),
        costs=costs,
        rules=rules,
        symbol=symbol,
    )


# ---------------------------------------------------------------------------
# 1. Pure rules
# ---------------------------------------------------------------------------


def test_board_inference_for_price_limit():
    assert default_price_limit_pct("600519.SH") == Decimal("0.10")
    assert default_price_limit_pct("000001.SZ") == Decimal("0.10")
    assert default_price_limit_pct("300750.SZ") == Decimal("0.20")
    assert default_price_limit_pct("301001.SZ") == Decimal("0.20")
    assert default_price_limit_pct("688981.SH") == Decimal("0.20")
    assert default_price_limit_pct("689009.SH") == Decimal("0.20")
    assert default_price_limit_pct("830799.BJ") == Decimal("0.30")
    assert default_price_limit_pct("920001.BJ") == Decimal("0.30")


def test_price_limit_band_rounds_half_up_to_cent():
    assert price_limit_band(Decimal("10.00"), Decimal("0.10")) == (
        Decimal("9.00"), Decimal("11.00"))
    # 3.33 * 1.1 = 3.663 -> 3.66 ; 3.33 * 0.9 = 2.997 -> 3.00
    assert price_limit_band(Decimal("3.33"), Decimal("0.10")) == (
        Decimal("3.00"), Decimal("3.66"))


def test_entry_blocks_on_suspension_and_limit_prices():
    rules = TradingRules(enabled=True)
    prev = Decimal("10.00")
    assert entry_block_reason(
        rules, side="BUY", bar=_bar(2, "10.00", volume="0"), prev_close=prev,
        symbol="600519.SH") == "suspended"
    assert entry_block_reason(
        rules, side="BUY", bar=_bar(2, "11.00"), prev_close=prev,
        symbol="600519.SH") == "limit_up"
    assert entry_block_reason(
        rules, side="SELL", bar=_bar(2, "9.00"), prev_close=prev,
        symbol="600519.SH") == "limit_down"
    # the other side of the limit is not blocked: you can sell into a limit-up
    # and buy into a limit-down (there is a counterparty at the band).
    assert entry_block_reason(
        rules, side="SELL", bar=_bar(2, "11.00"), prev_close=prev,
        symbol="600519.SH") is None
    assert entry_block_reason(
        rules, side="BUY", bar=_bar(2, "9.00"), prev_close=prev,
        symbol="600519.SH") is None
    # no previous close -> no band -> never block on "unknown"
    assert entry_block_reason(
        rules, side="BUY", bar=_bar(1, "11.00"), prev_close=None,
        symbol="600519.SH") is None


def test_explicit_price_limit_pct_overrides_board_inference_for_st():
    rules = TradingRules(enabled=True, price_limit_pct=Decimal("0.05"))
    prev = Decimal("10.00")
    assert entry_block_reason(
        rules, side="BUY", bar=_bar(2, "10.50"), prev_close=prev,
        symbol="600519.SH") == "limit_up"
    assert entry_block_reason(
        rules, side="SELL", bar=_bar(2, "9.50"), prev_close=prev,
        symbol="600519.SH") == "limit_down"


def test_size_order_board_lot_and_odd_lot_sell():
    rules = TradingRules(enabled=True)
    bar = _bar(1, "10.00")
    # BUY floors to a board lot; a sub-lot buy is skipped with a named reason.
    assert size_order(rules, side="BUY", quantity=Decimal(150), held=Decimal(0), bar=bar) == (
        Decimal(100), None)
    assert size_order(rules, side="BUY", quantity=Decimal(50), held=Decimal(0), bar=bar) == (
        Decimal(0), "below_lot")
    # SELL of an odd-lot position is allowed only when it clears the position.
    assert size_order(rules, side="SELL", quantity=Decimal(150), held=Decimal(150), bar=bar) == (
        Decimal(150), None)
    # A partial sell floors to a board lot; a sub-lot partial sell is skipped.
    assert size_order(rules, side="SELL", quantity=Decimal(150), held=Decimal(500), bar=bar) == (
        Decimal(100), None)
    assert size_order(rules, side="SELL", quantity=Decimal(50), held=Decimal(500), bar=bar) == (
        Decimal(0), "below_lot")


def test_size_order_participation_cap():
    rules = TradingRules(enabled=True, max_participation=Decimal("0.05"))
    bar = _bar(1, "10.00", volume="5000")  # cap = 250 shares
    qty, reason = size_order(rules, side="BUY", quantity=Decimal(1000),
                             held=Decimal(0), bar=bar)
    assert (qty, reason) == (Decimal(200), None)  # 250 floored to a lot
    # cap below one lot -> blocked, with the participation reason (not below_lot)
    thin = _bar(1, "10.00", volume="100")  # cap = 5
    assert size_order(rules, side="BUY", quantity=Decimal(1000),
                      held=Decimal(0), bar=thin) == (Decimal(0), "max_participation")


def test_with_min_commission_tops_up_commission_and_cash():
    from fd_paper_trading.execution.costs import FillCost

    fill = FillCost(
        effective_price=Decimal("10.00"), notional=Decimal("1000"),
        commission=Decimal("0.25"), stamp_tax=Decimal(0),
        slippage_cost=Decimal(0), cash_delta=Decimal("-1000.25"),
    )
    topped = with_min_commission(fill, Decimal("5"))
    assert topped.commission == Decimal("5")
    assert topped.cash_delta == Decimal("-1005.00")
    # already at / above the floor: returned unchanged
    big = FillCost(
        effective_price=Decimal("100.00"), notional=Decimal("100000"),
        commission=Decimal("25"), stamp_tax=Decimal(0),
        slippage_cost=Decimal(0), cash_delta=Decimal("-100025"),
    )
    assert with_min_commission(big, Decimal("5")) is big


def test_from_mapping_rejects_unknown_and_out_of_range():
    with pytest.raises(TradingRulesError):
        TradingRules.from_mapping({"enabled": True, "bogus": 1})
    with pytest.raises(TradingRulesError):
        TradingRules.from_mapping({"enabled": True, "lot_size": 0})
    with pytest.raises(TradingRulesError):
        TradingRules.from_mapping({"enabled": True, "max_participation": "1.5"})
    with pytest.raises(TradingRulesError):
        TradingRules.from_mapping({"enabled": True, "price_limit_pct": "0"})
    # round-trip through to_dict
    r = TradingRules(enabled=True, lot_size=200, min_commission=Decimal("1"),
                     max_participation=Decimal("0.1"),
                     price_limit_pct=Decimal("0.05"))
    assert TradingRules.from_mapping(r.to_dict()) == r


# ---------------------------------------------------------------------------
# 2. Single-symbol replay integration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_disabled_rules_are_bit_identical_to_absent():
    ev = lambda ctx: ctx.buy(150) if len(ctx.closes()) == 2 else None
    base = await _replay([10, 10.2, 10.5], ev)
    off = await _replay([10, 10.2, 10.5], ev, rules=TradingRules(enabled=False))
    assert off.equity_points == base.equity_points
    assert off.stats == base.stats
    assert off.rules_config is None
    assert off.rule_skips is None


@pytest.mark.asyncio
async def test_limit_up_blocks_buy_and_records_skip():
    ev = lambda ctx: ctx.buy(100) if len(ctx.closes()) == 2 else None
    r = await _replay([10.00, 11.00, 11.00], ev, rules=TradingRules(enabled=True))
    assert r.stats["trade_count"] == 0
    assert r.rule_skips and r.rule_skips[0]["reason"] == "limit_up"
    assert r.rule_skips[0]["side"] == "BUY"
    assert r.rule_skips[0]["date"] == "2026-01-02"
    assert r.rules_config["enabled"] is True


@pytest.mark.asyncio
async def test_chinext_20pct_is_not_blocked_at_10pct():
    ev = lambda ctx: ctx.buy(100) if len(ctx.closes()) == 2 else None
    bars = [10.00, 11.00, 11.00]  # +10%: main-board limit, not ChiNext limit
    blocked = await _replay(bars, ev, rules=TradingRules(enabled=True),
                            symbol="600519.SH")
    assert blocked.stats["trade_count"] == 0
    allowed = await _replay(bars, ev, rules=TradingRules(enabled=True),
                            symbol="300750.SZ")
    assert allowed.stats["trade_count"] == 1
    assert allowed.rule_skips is None
    star = await _replay(bars, ev, rules=TradingRules(enabled=True),
                         symbol="688981.SH")
    assert star.stats["trade_count"] == 1


@pytest.mark.asyncio
async def test_st_5pct_override_blocks_at_ten_and_half():
    ev = lambda ctx: ctx.buy(100) if len(ctx.closes()) == 2 else None
    r = await _replay(
        [10.00, 10.50, 10.50], ev,
        rules=TradingRules(enabled=True, price_limit_pct=Decimal("0.05")),
    )
    assert r.stats["trade_count"] == 0
    assert r.rule_skips[0]["reason"] == "limit_up"


@pytest.mark.asyncio
async def test_limit_down_blocks_sell():
    def ev(ctx):
        if len(ctx.closes()) == 1:
            ctx.buy(100)
        elif len(ctx.closes()) == 2:
            ctx.sell(100)

    r = await _replay([10.00, 9.00, 9.00], ev, rules=TradingRules(enabled=True))
    assert r.stats["trade_count"] == 1  # the buy filled, the sell did not
    sell_skips = [s for s in r.rule_skips if s["side"] == "SELL"]
    assert len(sell_skips) == 1
    assert sell_skips[0]["reason"] == "limit_down"


@pytest.mark.asyncio
async def test_suspended_bar_blocks_buy():
    ev = lambda ctx: ctx.buy(100) if len(ctx.closes()) == 2 else None
    r = await _replay([10.00, 10.00, 10.00], ev, volumes=[10000, 0, 10000],
                      rules=TradingRules(enabled=True))
    assert r.stats["trade_count"] == 0
    assert r.rule_skips[0]["reason"] == "suspended"


@pytest.mark.asyncio
async def test_buy_quantity_floors_to_board_lot():
    ev = lambda ctx: ctx.buy(150) if len(ctx.closes()) == 2 else None
    closes = [10.00, 10.20, 11.00]
    off = await _replay(closes, ev)
    on = await _replay(closes, ev, rules=TradingRules(enabled=True))
    # off: 150 shares @10.20 -> cash 100000-1530=98470, final = 98470+150*11 = 100120
    assert off.equity_points[-1][1] == Decimal("100120.00")
    # on: 100 shares @10.20 -> cash 100000-1020=98980, final = 98980+100*11 = 100080
    assert on.equity_points[-1][1] == Decimal("100080.00")


@pytest.mark.asyncio
async def test_sub_lot_buy_is_skipped_not_rounded_up():
    ev = lambda ctx: ctx.buy(50) if len(ctx.closes()) == 2 else None
    r = await _replay([10.00, 10.20, 11.00], ev, rules=TradingRules(enabled=True))
    assert r.stats["trade_count"] == 0
    assert r.rule_skips[0]["reason"] == "below_lot"


@pytest.mark.asyncio
async def test_min_commission_applies_only_with_cost_model():
    ev = lambda ctx: ctx.buy(100) if len(ctx.closes()) == 2 else None
    costs = CostModel(enabled=True, commission_rate=Decimal("0.00025"),
                      stamp_tax_rate=Decimal("0.0005"), slippage_bps=Decimal("0"))
    # without rules: commission 1000*0.00025 = 0.25 -> cash 100000-1000.25
    bare = await _replay([10.00, 10.00, 10.00], ev, costs=costs)
    assert bare.equity_points[-1][1] == Decimal("99999.75")
    # with rules: commission topped up to 5 -> cash 100000-1005
    ruled = await _replay([10.00, 10.00, 10.00], ev, costs=costs,
                          rules=TradingRules(enabled=True))
    assert ruled.equity_points[-1][1] == Decimal("99995.00")
    assert ruled.cost_summary["commission"] == "5"
    # zero-cost model + rules: no fees at all (commission stays zero)
    no_cost = await _replay([10.00, 10.00, 10.00], ev,
                            rules=TradingRules(enabled=True))
    assert no_cost.equity_points[-1][1] == Decimal("100000.00")
    assert no_cost.cost_summary is None


@pytest.mark.asyncio
async def test_participation_cap_resizes_then_floors_to_lot():
    ev = lambda ctx: ctx.buy(1000) if len(ctx.closes()) == 2 else None
    # volume 5000 on day 2 * 5% = 250 -> floored to 200 shares
    r = await _replay([10.00, 10.20, 11.00], ev, volumes=[10000, 5000, 10000],
                      rules=TradingRules(enabled=True,
                                         max_participation=Decimal("0.05")))
    assert r.stats["trade_count"] == 1
    assert r.equity_points[-1][1] == Decimal("100160.00")
    # volume 100 * 5% = 5 -> below a lot -> blocked with participation reason
    thin = await _replay([10.00, 10.20, 11.00], ev, volumes=[10000, 100, 10000],
                         rules=TradingRules(enabled=True,
                                            max_participation=Decimal("0.05")))
    assert thin.stats["trade_count"] == 0
    assert thin.rule_skips[0]["reason"] == "max_participation"


# ---------------------------------------------------------------------------
# 3. Weight track integration
# ---------------------------------------------------------------------------


def _wspec(universe, weights_series):
    return validate_spec({
        "kind": "weight",
        "universe": universe,
        "rebalance": {"every_n_bars": 1},
        "weights_series": weights_series,
    })


def _wbar(day: int, close: str, volume: str = "10000") -> Bar:
    return _bar(day, close, volume)


def test_weight_track_lot_rounding():
    spec = _wspec(["A"], {"2026-01-01": {"A": 0.5}})
    bars = {"A": [_wbar(1, "30.0"), _wbar(2, "30.0")]}
    off = replay_weights(spec, bars, Decimal(10000))
    assert off.snapshots[0].instructions[0].quantity == Decimal(166)
    on = replay_weights(spec, bars, Decimal(10000),
                        rules=TradingRules(enabled=True))
    first = [i for i in on.snapshots[0].instructions if not i.skipped][0]
    assert first.quantity == Decimal(100)
    assert on.rules_config["enabled"] is True


def test_weight_track_limit_up_blocks_buy_and_records_skip():
    spec = _wspec(["A"], {"2026-01-01": {"A": 0.2}, "2026-01-02": {"A": 0.8}})
    bars = {"A": [_wbar(1, "10.00"), _wbar(2, "11.00"), _wbar(3, "11.00")]}
    res = replay_weights(spec, bars, Decimal(10000),
                         rules=TradingRules(enabled=True))
    day2 = [i for i in res.snapshots[1].instructions if i.side == "BUY"][0]
    assert day2.skipped is True
    assert day2.skip_reason == "trading rule: limit_up"
    assert any(s["date"] == "2026-01-02" and s["reason"] == "limit_up"
               for s in res.rule_skips)


def test_weight_track_participation_cap_blocks_sub_lot_buy():
    spec = _wspec(["A"], {"2026-01-01": {"A": 0.5}})
    bars = {"A": [_wbar(1, "10.00", volume="50"), _wbar(2, "10.00")]}
    res = replay_weights(
        spec, bars, Decimal(10000),
        rules=TradingRules(enabled=True, max_participation=Decimal("0.5")),
    )
    ins = res.snapshots[0].instructions[0]
    assert ins.skipped is True
    assert ins.skip_reason == "trading rule: max_participation"
    assert res.rule_skips[0]["reason"] == "max_participation"


def test_weight_track_min_commission():
    spec = _wspec(["A"], {"2026-01-01": {"A": 0.1}})
    bars = {"A": [_wbar(1, "10.00"), _wbar(2, "10.00")]}
    costs = CostModel(enabled=True, commission_rate=Decimal("0.00025"),
                      stamp_tax_rate=Decimal("0.0005"), slippage_bps=Decimal("0"))
    bare = replay_weights(spec, bars, Decimal(10000), costs=costs)
    assert Decimal(bare.cost_summary["total_fees"]) == Decimal("0.25")
    ruled = replay_weights(spec, bars, Decimal(10000), costs=costs,
                           rules=TradingRules(enabled=True))
    assert Decimal(ruled.cost_summary["total_fees"]) == Decimal("5")


# ---------------------------------------------------------------------------
# 4. Profile + comparison provenance
# ---------------------------------------------------------------------------


def test_profile_records_rules_mode_and_parameters():
    assert build_profile(cost_model=None)["trading_rules"] == {"mode": "none"}
    off = build_profile(cost_model=None, trading_rules=TradingRules(enabled=False))
    assert off["trading_rules"] == {"mode": "none"}
    on = build_profile(
        cost_model=None,
        trading_rules=TradingRules(enabled=True, lot_size=200,
                                   price_limit_pct=Decimal("0.05")),
    )
    assert on["trading_rules"]["mode"] == "on"
    assert on["trading_rules"]["lot_size"] == 200
    assert on["trading_rules"]["price_limit_pct"] == "0.05"


class _Run:
    def __init__(self, profile, *, rid="r1"):
        self.strategy_id = "s1"
        self.strategy_version = 1
        self.mode = "BACKTEST"
        self.id = rid
        self.params = {
            "start": "2026-01-01", "end": "2026-03-01",
            "initial_cash": "100000", "simulation_profile": profile,
        }
        self.stats = {"total_return": 0.1, "sharpe": 1.0, "trade_count": 1}


def _compare(a, b):
    from fd_paper_trading.strategy.run_comparison import compare_runs

    window = (date(2026, 1, 1), date(2026, 3, 1))
    return compare_runs(run=a, other=b, run_window_=window, other_window=window,
                        run_stats=a.stats, other_stats=b.stats)


def test_compare_refuses_runs_that_differ_only_in_trading_rules():
    on = build_profile(cost_model=None, trading_rules=TradingRules(enabled=True))
    off = build_profile(cost_model=None)
    res = _compare(_Run(off), _Run(on))
    assert res["comparable"] is False
    dims = [r["dimension"] for r in res["reasons"]]
    assert "simulation_profile.trading_rules" in dims
    assert res["stats"] is None


def test_compare_refuses_rules_enabled_with_different_parameters():
    a = build_profile(cost_model=None,
                      trading_rules=TradingRules(enabled=True, lot_size=100))
    b = build_profile(cost_model=None,
                      trading_rules=TradingRules(enabled=True, lot_size=200))
    res = _compare(_Run(a), _Run(b))
    assert res["comparable"] is False
    assert any(r["dimension"] == "simulation_profile.trading_rules"
               for r in res["reasons"])


def test_compare_treats_pre_rules_profile_as_mode_none():
    legacy = {k: v for k, v in build_profile(cost_model=None).items()
              if k != "trading_rules"}
    fresh = build_profile(cost_model=None)
    res = _compare(_Run(legacy), _Run(fresh))
    assert res["comparable"] is True
    assert res["reasons"] == []