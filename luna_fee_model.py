"""NSE standard retail tariff estimates; not contract-note verification.

Sources: https://upstox.com/brokerage-charges/ ,
https://zerodha.com/charges/ and Angel One's published standard tariff.
One buy and one sell; delivery assumes one depository debit. Slippage,
account-specific plans and other service charges remain separate.
"""
from math import isfinite
from app.execution_costs import IndiaNseDeliveryCostModel, IndiaNseIntradayCostModel


def _broker(value):
    name = str(value).lower().strip()
    return {"zerodha": "kite", "angel": "angelone"}.get(name, name)


def side_cost(notional, side, product, broker):
    broker, product, side = _broker(broker), str(product).lower(), str(side).upper()
    if product == "delivery":
        return IndiaNseDeliveryCostModel(broker).fee(notional, side, depository_debit=side == "SELL")
    if product == "intraday":
        return IndiaNseIntradayCostModel(broker).fee(notional, side)
    raise ValueError("product must be intraday or delivery")


def round_trip_cost(notional, product, broker, *, exit_notional=None):
    return side_cost(notional, "BUY", product, broker) + side_cost(notional if exit_notional is None else exit_notional, "SELL", product, broker)


def round_trip_cost_pct(notional, product, broker):
    if not isfinite(notional) or notional <= 0:
        raise ValueError("Position value must be finite and positive")
    return round_trip_cost(notional, product, broker) / notional * 100


def min_notional_for_cost_pct(max_pct, product, broker, lo=5000., hi=5000000.):
    """Sizing illustration only; never overrides capital or risk limits.

Fees are rounded per order, so use a conservative unrounded bound by adding
one paise per leg during the search.
"""
    if not all(isfinite(x) and x > 0 for x in (max_pct, lo, hi)) or lo > hi:
        raise ValueError("Positive finite target and ordered position bounds required")
    def cost(value):
        return (round_trip_cost(value, product, broker) + .02) / value * 100
    if cost(hi) > max_pct:
        return None
    if cost(lo) <= max_pct:
        return lo
    for _ in range(60):
        mid = (lo + hi) / 2
        if cost(mid) > max_pct:
            lo = mid
        else:
            hi = mid
    return hi
