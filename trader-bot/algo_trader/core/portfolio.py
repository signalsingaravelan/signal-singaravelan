"""Broker-agnostic position-sizing and allocation logic.

Pure functions: given an account's available cash and its configured ticker
allocation percentages, compute how much to buy of each ticker. Given a
positions snapshot, compute what to liquidate. No broker/API calls here.
"""

import math
from typing import Dict, List, Tuple


def investable_cash(cash: float, cash_buffer: float) -> float:
    """Cash available to invest after holding back `cash_buffer` (never negative)."""
    return max(cash - cash_buffer, 0.0)


def plan_buy(cash: float, allocations: Dict[str, float], min_order_amount: float,
             cash_buffer: float = 0.0) -> List[Tuple[str, float]]:
    """Split available cash across tickers per their configured percentages.

    `cash_buffer` is held back once (not per ticker) before splitting. Each
    amount is rounded DOWN to the cent so the plan's total can never exceed the
    investable cash (rounding to nearest could overshoot by a cent per ticker).

    Tickers whose computed dollar amount falls below `min_order_amount` are
    skipped (the rest of the plan still proceeds).
    """
    investable = investable_cash(cash, cash_buffer)
    plan = []
    for symbol, percent in allocations.items():
        # investable * percent is the amount in cents; tiny epsilon absorbs float error
        amount = math.floor(investable * percent + 1e-6) / 100.0
        if amount >= min_order_amount:
            plan.append((symbol, amount))
    return plan


def plan_sell_all(positions: Dict[str, float]) -> List[str]:
    """Return every symbol currently held with a nonzero position."""
    return [symbol for symbol, qty in positions.items() if qty and qty > 0]
