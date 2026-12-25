"""A 股交易规则层（change: backtest-ashare-rules）。

回测器的"日线收盘成交 + 成本三件套 + T+1"回答了"成交之后怎么记账"，但没有
回答"A 股的这笔成交在现实中是否可能发生"。本模块是一组**无状态纯函数**，
在成交判定前问一次，规则被打断的每一笔都记进 ``skip`` 记录（不静默丢弃）：

- **涨跌停**：收盘封在涨停价时买单不成交（封板无卖盘），封在跌停价时卖单
  不成交。涨跌幅按代码所属板块推：主板 10%、创业板/科创板 20%、北交所 30%；
  ST 股 5% 由调用方用 ``price_limit_pct`` 显式覆盖（代码里看不出 ST，不猜）。
- **停牌**：当日成交量 ≤ 0 视为停牌，不成交。
- **整手**：买入数量向下取整到一手（默认 100 股）；卖出仅在清仓时允许零股，
  部分卖出一律取整到整手。
- **成交量参与上限**：单 bar 成交股数不超过当日成交量的 ``max_participation``。
- **最低佣金**：单笔佣金不低于 ``min_commission``（默认 5 元，仅当成本模型
  启用时生效——成本模型关着时"费用恒为零"）。

## 缺省零变化

``TradingRules(enabled=False)``（缺省）时所有规则是恒等函数：既有回测结果
逐位不变，与 ``CostModel`` 的 ``enabled`` 同一约定——**显式启用才生效**。

## 为什么涨跌停用"收盘封板"

回测的成交价是当日收盘价（fill-at-close）。收盘价等于涨停价时，收盘那一刻
涨停封板、卖盘为零，以收盘价成交的买单排不到；跌停封板时卖单同理。这是日线
粒度能做到的最保守建模：盘中触板后开板的情形日线分辨不出，故不建。没有前收
（窗口首根、或首日上市）时无法算涨跌停价，不做拦截——不知道就不假装知道。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any, Mapping, Optional

from ..marketdata.provider import Bar

DEFAULT_LOT_SIZE = 100
DEFAULT_MIN_COMMISSION = Decimal("5")

_CENT = Decimal("0.01")
_UNKNOWN_FIELDS_MESSAGE = "trading_rules has unknown field(s): {fields}"


class TradingRulesError(ValueError):
    """Raised when a trading_rules mapping is structurally invalid."""


@dataclass(frozen=True)
class TradingRules:
    """Per-run A 股交易规则（缺省 enabled=False → 与接入前逐位一致）。"""

    enabled: bool = False
    #: 一手股数（A 股 100）。买入向下取整到整手。
    lot_size: int = DEFAULT_LOT_SIZE
    #: 单笔佣金下限（元）。仅当成本模型启用时生效。
    min_commission: Decimal = DEFAULT_MIN_COMMISSION
    #: 单 bar 成交股数 ≤ 成交量 × 该比例；None = 不设上限。
    max_participation: Optional[Decimal] = None
    #: 涨跌幅覆盖（如 ST 用 0.05）；None = 按代码所属板块推。
    price_limit_pct: Optional[Decimal] = None

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "lot_size": self.lot_size,
            "min_commission": str(self.min_commission),
            "max_participation": (
                str(self.max_participation)
                if self.max_participation is not None
                else None
            ),
            "price_limit_pct": (
                str(self.price_limit_pct)
                if self.price_limit_pct is not None
                else None
            ),
        }

    @classmethod
    def from_mapping(cls, raw: Optional[Mapping[str, Any]]) -> "TradingRules":
        """从请求/运行参数的 trading_rules 构造；非法值明确报错，不静默钳制。"""
        if not raw:
            return cls()
        if not isinstance(raw, Mapping):
            raise TradingRulesError("trading_rules must be an object")
        unknown = set(raw) - {
            "enabled", "lot_size", "min_commission",
            "max_participation", "price_limit_pct",
        }
        if unknown:
            raise TradingRulesError(
                _UNKNOWN_FIELDS_MESSAGE.format(fields=sorted(unknown))
            )
        enabled = raw.get("enabled", False)
        if not isinstance(enabled, bool):
            raise TradingRulesError(
                f"trading_rules.enabled must be a boolean, got {enabled!r}"
            )

        def _dec(key: str, default: Optional[Decimal]) -> Optional[Decimal]:
            if key not in raw or raw[key] is None:
                return default
            try:
                v = Decimal(str(raw[key]))
            except Exception:
                raise TradingRulesError(
                    f"trading_rules.{key} must be a number, got {raw[key]!r}"
                ) from None
            return v

        lot = raw.get("lot_size", DEFAULT_LOT_SIZE)
        if isinstance(lot, bool) or not isinstance(lot, int):
            raise TradingRulesError(
                f"trading_rules.lot_size must be an integer, got {lot!r}"
            )
        if lot < 1:
            raise TradingRulesError(
                f"trading_rules.lot_size must be >= 1, got {lot}"
            )
        min_commission = _dec("min_commission", DEFAULT_MIN_COMMISSION)
        if min_commission < 0:
            raise TradingRulesError(
                "trading_rules.min_commission must be non-negative, "
                f"got {min_commission}"
            )
        max_participation = _dec("max_participation", None)
        if max_participation is not None and not (
            Decimal(0) < max_participation <= Decimal(1)
        ):
            raise TradingRulesError(
                "trading_rules.max_participation must be in (0, 1], "
                f"got {max_participation}"
            )
        price_limit_pct = _dec("price_limit_pct", None)
        if price_limit_pct is not None and not (
            Decimal(0) < price_limit_pct < Decimal(1)
        ):
            raise TradingRulesError(
                "trading_rules.price_limit_pct must be in (0, 1), "
                f"got {price_limit_pct}"
            )
        return cls(
            enabled=enabled,
            lot_size=lot,
            min_commission=min_commission,
            max_participation=max_participation,
            price_limit_pct=price_limit_pct,
        )


def normalize_code(symbol: str) -> str:
    """'600519.SH' / '600519' -> '600519'."""
    return (symbol or "").strip().upper().split(".")[0]


def default_price_limit_pct(symbol: str) -> Decimal:
    """按板块推涨跌幅：主板 10% / 创业板·科创板 20% / 北交所 30%。

    ST 的 5% 不在此推——代码里看不出 ST，要由调用方 ``price_limit_pct`` 显式给。
    """
    code = normalize_code(symbol)
    if code.startswith(("688", "689")):
        return Decimal("0.20")          # 科创板
    if code.startswith(("300", "301")):
        return Decimal("0.20")          # 创业板
    if code.startswith(("4", "8", "92")):
        return Decimal("0.30")          # 北交所（43/83/87/88/920）
    return Decimal("0.10")              # 主板


def price_limit_band(prev_close: Decimal, pct: Decimal) -> tuple[Decimal, Decimal]:
    """(跌停价, 涨停价)：前收 ×(1±pct)，四舍五入到分。"""
    upper = (prev_close * (Decimal(1) + pct)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    lower = (prev_close * (Decimal(1) - pct)).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    return lower, upper


def _floor_lot(quantity: Decimal, lot_size: int) -> Decimal:
    if quantity <= 0:
        return Decimal(0)
    lot = Decimal(lot_size)
    return (quantity / lot).to_integral_value(rounding=ROUND_FLOOR) * lot


def entry_block_reason(
    rules: TradingRules,
    *,
    side: str,
    bar: Bar,
    prev_close: Optional[Decimal],
    symbol: str = "",
) -> Optional[str]:
    """成交前的硬拦截：suspended / limit_up / limit_down / None。"""
    if bar.volume <= 0:
        return "suspended"
    if prev_close is None or prev_close <= 0:
        return None
    pct = rules.price_limit_pct
    if pct is None:
        pct = default_price_limit_pct(symbol)
    lower, upper = price_limit_band(prev_close, pct)
    close = bar.close.quantize(_CENT, rounding=ROUND_HALF_UP)
    if side == "BUY" and close >= upper:
        return "limit_up"
    if side == "SELL" and close <= lower:
        return "limit_down"
    return None


def size_order(
    rules: TradingRules,
    *,
    side: str,
    quantity: Decimal,
    held: Decimal,
    bar: Bar,
) -> tuple[Decimal, Optional[str]]:
    """整手 + 参与率约束后的数量；返回 (数量, skip 原因)。

    数量为 0 时原因非空（below_lot / max_participation），调用方必须记录而不是
    当作"没下单"。
    """
    qty = quantity
    if side == "BUY":
        qty = _floor_lot(qty, rules.lot_size)
        if qty <= 0:
            return Decimal(0), "below_lot"
    else:
        # 清仓允许零股（A 股：零股只能一次性卖出）；部分卖出取整到整手。
        if qty < held:
            qty = _floor_lot(qty, rules.lot_size)
            if qty <= 0:
                return Decimal(0), "below_lot"
    if rules.max_participation is not None:
        cap = (bar.volume * rules.max_participation).to_integral_value(
            rounding=ROUND_FLOOR
        )
        if qty > cap:
            qty = cap
            if side == "BUY":
                qty = _floor_lot(qty, rules.lot_size)
            elif qty < held:
                qty = _floor_lot(qty, rules.lot_size)
            if qty <= 0:
                return Decimal(0), "max_participation"
    return qty, None


def with_min_commission(fill: Any, min_commission: Decimal) -> Any:
    """把低于下限的佣金补到 ``min_commission``（现金同额扣减）。

    ``FillCost`` 是冻结 dataclass，返回新对象；费用不低于下限时原样返回。
    """
    if fill.commission >= min_commission:
        return fill
    extra = min_commission - fill.commission
    return replace(
        fill,
        commission=min_commission,
        cash_delta=fill.cash_delta - extra,
    )