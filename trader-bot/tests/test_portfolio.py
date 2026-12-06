"""Tests for broker-agnostic allocation logic (algo_trader.core.portfolio)."""

import pytest

from algo_trader.core.portfolio import plan_buy, plan_sell_all


def test_plan_buy_single_ticker_full_allocation():
    plan = plan_buy(cash=10_000, allocations={"TQQQ": 100}, min_order_amount=1.0)
    assert plan == [("TQQQ", 10_000.0)]


def test_plan_buy_splits_cash_by_percentage():
    plan = plan_buy(
        cash=10_000,
        allocations={"VTI": 20, "VOO": 20, "VUG": 30, "VGT": 15, "QQQ": 15},
        min_order_amount=1.0,
    )
    assert dict(plan) == {
        "VTI": 2000.0,
        "VOO": 2000.0,
        "VUG": 3000.0,
        "VGT": 1500.0,
        "QQQ": 1500.0,
    }


def test_plan_buy_skips_tickers_below_minimum_order_amount():
    plan = plan_buy(cash=10, allocations={"VTI": 95, "QQQ": 5}, min_order_amount=1.0)
    # QQQ's 5% of $10 = $0.50, below the $1 minimum -> skipped, VTI still included
    assert plan == [("VTI", 9.5)]


def test_plan_buy_with_zero_cash_returns_empty_plan():
    plan = plan_buy(cash=0, allocations={"TQQQ": 100}, min_order_amount=1.0)
    assert plan == []


def test_plan_buy_subtracts_buffer_once_not_per_ticker():
    plan = plan_buy(
        cash=1_005,
        allocations={"VTI": 50, "VOO": 30, "QQQ": 20},
        min_order_amount=1.0,
        cash_buffer=5.0,
    )
    assert dict(plan) == {"VTI": 500.0, "VOO": 300.0, "QQQ": 200.0}


def test_plan_buy_reproduces_rejected_order_case():
    # Buying power $10,437.41 with QQQ at 100% must never request more than that minus the buffer
    plan = plan_buy(cash=10_437.41, allocations={"QQQ": 100}, min_order_amount=1.0, cash_buffer=5.0)
    assert plan == [("QQQ", 10_432.41)]


@pytest.mark.parametrize("cash", [10_437.41, 10_000.03, 999.99, 123.45, 7.77, 10.01])
@pytest.mark.parametrize("allocations", [
    {"VTI": 95, "QQQ": 5},
    {"A": 33.33, "B": 33.33, "C": 33.34},
    {"VTI": 20, "VOO": 20, "VUG": 30, "VGT": 15, "QQQ": 15},
    {"A": 12.5, "B": 37.5, "C": 50},
])
def test_plan_buy_total_never_exceeds_investable_cash(cash, allocations):
    plan = plan_buy(cash=cash, allocations=allocations, min_order_amount=1.0, cash_buffer=5.0)
    total = round(sum(amount for _, amount in plan), 2)
    assert total <= round(cash - 5.0, 2)


def test_plan_buy_rounds_amounts_down_to_the_cent():
    # 1/3 of $100 = $33.333... -> $33.33, and 2/3 = $66.666... -> $66.66 (not $66.67)
    plan = plan_buy(cash=100, allocations={"A": 100 / 3, "B": 200 / 3}, min_order_amount=1.0)
    assert dict(plan) == {"A": 33.33, "B": 66.66}


@pytest.mark.parametrize("cash", [0, 3.0, 5.0])
def test_plan_buy_with_cash_at_or_below_buffer_returns_empty_plan(cash):
    plan = plan_buy(cash=cash, allocations={"TQQQ": 100}, min_order_amount=1.0, cash_buffer=5.0)
    assert plan == []


def test_plan_sell_all_returns_every_held_symbol():
    positions = {"TQQQ": 12.5, "VTI": 3.0}
    assert sorted(plan_sell_all(positions)) == ["TQQQ", "VTI"]


def test_plan_sell_all_ignores_zero_and_negative_positions():
    positions = {"TQQQ": 0.0, "VTI": 3.0, "QQQ": -1.0}
    assert plan_sell_all(positions) == ["VTI"]


def test_plan_sell_all_with_no_positions_returns_empty():
    assert plan_sell_all({}) == []
