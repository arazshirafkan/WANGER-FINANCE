"""Every calculator against figures worked out by hand."""

from decimal import Decimal as D

import pytest

from backend.core.errors import ValidationError
from backend.modules.calculators.domain import REGISTRY, calculate


def run(name, **values):
    given = {f.name: f.example for f in REGISTRY[name].fields} | values
    return {r["key"]: r["value"] for r in calculate(name, given)}


CASES = [
    # 10000 × 1 % = 100; each unit risks 2 + (50 + 48) × 0.1 % = 2.098; 100 / 2.098 = 47.66 → 47
    ("position_size", {}, {"units": 47, "budget": 100, "loss_at_stop": "98.606", "position_value": 2350, "share_of_equity": "23.5"}),
    ("position_size", {"entry": "48", "stop": "50", "fee": "0"}, {"units": 50, "loss_at_stop": 100}),
    ("profit_loss", {}, {"gross": 600, "net": 596, "return": "11.92"}),
    ("profit_loss", {"short": "1"}, {"gross": -600, "net": -604}),
    ("percent_return", {}, {"change": 180, "return": 18}),
    ("percent_return", {"end": "500", "income": "0"}, {"return": -50, "needed_to_recover": 100}),
    ("compound_growth", {"principal": "1000", "rate": "10", "years": "2", "periods": "1", "contribution": "100"}, {"end_value": 1420, "paid_in": 1200, "growth": 220}),
    ("compound_growth", {"principal": "0", "rate": "0", "years": "1"}, {"end_value": 1200, "effective_rate": 0}),
    ("cagr", {}, {"cagr": 10, "total": "61.051"}),
    ("cagr", {"end": "0"}, {"cagr": -100}),
    ("currency_conversion", {}, {"converted": "1074.6", "cost": "5.4"}),
    ("average_cost", {}, {"average": "110.5", "units": 20, "cost": 2210}),
    ("break_even", {"buy_fee": "1", "sell_fee": "0"}, {"price": 101, "rise": 1, "fees": 10}),
    ("dividend_yield", {}, {"yield": 4, "yield_after_tax": "3.4", "yield_on_cost": "6.4", "income_after_tax": 272}),
    ("risk_reward", {}, {"risk": 5, "reward": 15, "ratio": 3, "needed_win_rate": 25}),
    ("risk_reward", {"stop": "105", "target": "90"}, {"ratio": 2}),
    ("drawdown", {}, {"max_drawdown": 25, "peak": 120, "trough": 90, "recovery": "33.3333333333", "current": 0}),
    ("allocation", {}, {"total": 10000, "effective_holdings": "2.1739130435"}),
    ("rebalancing", {}, {"turnover": 2000, "total": 10000}),
    ("margin", {}, {"initial_margin": 1250, "borrowed": 3750, "maintenance_margin": 1250, "call_price": 50, "call_at_once": 1}),
    ("margin", {"leverage": "2"}, {"call_price": "33.3333333333", "call_at_once": 0}),
    ("leverage", {}, {"leverage": 3, "result": -1500, "result_on_equity": -15, "fall_that_ends_equity": "33.3333333333"}),
]  # fmt: skip


@pytest.mark.parametrize(("name", "values", "expected"), CASES)
def test_by_hand(name, values, expected):
    got = run(name, **values)
    assert {k: got[k] for k in expected} == {k: D(v) for k, v in expected.items()}


def test_every_calculator_has_a_case_and_a_working_example():
    assert {c[0] for c in CASES} | {"xirr"} == set(REGISTRY)
    for name in REGISTRY:
        assert run(name)


def test_xirr_agrees_with_its_definition():
    r = run("xirr")
    rate = float(r["xirr"]) / 100
    assert -1000 - 500 / (1 + rate) ** (181 / 365) + 1620 / (1 + rate) == pytest.approx(0, abs=1e-5)


def test_rebalancing_with_new_money_sells_nothing():
    rows = run("rebalancing", new_money="2000")["rows"]
    assert [r["trade"] for r in rows] == [200, 1800]


@pytest.mark.parametrize(
    ("name", "values", "code"),
    [
        ("position_size", {"stop": "50"}, "stop_equals_entry"),
        ("position_size", {"equity": "0"}, "must_be_positive"),
        ("position_size", {"equity": None}, "required"),
        ("position_size", {"equity": "NaN"}, "invalid_number"),
        ("position_size", {"equity": "1e40"}, "invalid_number"),
        ("position_size", {"risk": "101"}, "too_large"),
        ("position_size", {"surprise": "1"}, "unknown_field"),
        ("risk_reward", {"target": "90"}, "target_wrong_side"),
        ("rebalancing", {"holdings": [{"name": "A", "value": "1", "target": "50"}]}, "weights_sum"),
        ("compound_growth", {"periods": "1.5"}, "must_be_whole"),
        ("compound_growth", {"rate": "1000", "years": "100"}, "out_of_range"),
        ("allocation", {"holdings": [{"name": "A", "value": "0"}]}, "must_be_positive"),
        ("allocation", {"holdings": []}, "invalid_rows"),
        ("allocation", {"holdings": "x"}, "invalid_rows"),
        ("xirr", {"flows": [{"date": "yesterday", "amount": "1"}]}, "invalid_date"),
        ("margin", {"leverage": "0.5"}, "too_small"),
        ("nothing", {}, "unknown_calculator"),
    ],
)
def test_refusals(name, values, code):
    given = {f.name: f.example for f in REGISTRY[name].fields} if name in REGISTRY else {}
    with pytest.raises(ValidationError) as e:
        calculate(name, given | values)
    assert e.value.code == code
