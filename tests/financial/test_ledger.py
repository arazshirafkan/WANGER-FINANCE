"""The portfolio ledger against results worked out by hand, and laws that must hold for any history."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.core.errors import ValidationError
from backend.modules.portfolio.ledger import Entry, Ledger, check, positions, replay

A, B, X, Y = (uuid.UUID(int=n) for n in range(1, 5))  # two accounts, two instruments
START = datetime(2026, 1, 1, tzinfo=UTC)


def e(kind, day=0, **fields):
    e.seq += 1
    numbers = {k: D(str(v)) if isinstance(v, int | float | str) else v for k, v in fields.items()}
    return Entry(uuid.uuid4(), e.seq, kind, START + timedelta(days=day), **{"account": A, **numbers})


e.seq = 0


def buy(q, p, day=0, **f):
    return e("buy", day, instrument=X, quantity=q, price=p, **f)


def sell(q, p, day=0, **f):
    return e("sell", day, instrument=X, quantity=q, price=p, **f)


def only(ledger):
    [p] = positions(ledger)
    return p


class TestCost:
    def test_fifo_partial_sale_with_fees(self):
        # 10 at 100 (+5 fee) and 10 at 120 (+5). Sell 15 at 130 (−3).
        # Proceeds 1950 − 3 = 1947. Cost 1005 + half of 1205 = 1607.50. Result 339.50.
        r = replay([buy(10, 100, 0, fees=5), buy(10, 120, 1, fees=5), sell(15, 130, 2, fees=3)], "fifo")
        assert r.realised_total == D("339.5")
        assert (only(r).quantity, only(r).cost_base) == (5, D("602.5"))
        assert [x.quantity for x in r.realised] == [10, 5]
        assert sum(x.proceeds_base for x in r.realised) == 1947

    def test_average_partial_sale_with_fees(self):
        # Pool 20 units for 2210 = 110.50 each. 1947 − 15 × 110.50 = 289.50.
        r = replay([buy(10, 100, 0, fees=5), buy(10, 120, 1, fees=5), sell(15, 130, 2, fees=3)], "average")
        assert r.realised_total == D("289.5")
        assert only(r).average_price == D("110.5")

    def test_methods_agree_once_everything_is_sold(self):
        rows = [buy(3, 90), buy(4, 110, 1), sell(2, 95, 2), sell(5, 130, 3)]
        assert replay(rows, "fifo").realised_total == replay(rows, "average").realised_total == 130

    def test_foreign_currency_is_fixed_at_each_days_rate(self):
        # 10 at 100 EUR when a euro is 1.10; sold at 100 EUR when it is 1.20: the gain is only the currency.
        r = replay([buy(10, 100, 0, fx_rate="1.10"), sell(10, 100, 5, fx_rate="1.20")], "fifo")
        assert r.realised_total == 100
        assert r.cash_total == 100

    def test_multiplier(self):
        r = replay([buy(1, 5000, multiplier=50), sell(1, 5010, 1, multiplier=50)], "fifo")
        assert r.realised_total == 500

    def test_accounts_keep_their_own_lots(self):
        rows = [buy(1, 100), e("buy", 0, account=B, instrument=X, quantity=1, price=200)]
        r = replay([*rows, e("sell", 1, account=B, instrument=X, quantity=1, price=250)], "fifo")
        assert r.realised_total == 50
        with pytest.raises(ValidationError) as err:
            replay([*rows, e("sell", 1, account=B, instrument=X, quantity=2, price=250)], "fifo")
        assert err.value.code == "insufficient_quantity" and err.value.params["available"] == 1


class TestIncomeAndCash:
    def test_dividend_is_income_and_not_a_gain(self):
        r = replay(
            [e("deposit", amount=1000), buy(10, 100), e("dividend", 5, instrument=X, amount=20, taxes=3)],
            "fifo",
        )
        assert (r.realised_total, r.income_total, r.costs, r.cash_total) == (0, 20, 3, 17)

    def test_cash_movements(self):
        r = replay(
            [
                e("deposit", amount=1000), e("withdrawal", 1, amount=200), e("interest", 2, amount=5), e("interest", 3, amount=-2),
                e("fee", 4, amount=1), e("tax", 5, amount=4), e("cash_adjustment", 6, amount="-0.5"),
            ], "fifo",
        )  # fmt: skip
        assert (r.cash_total, r.contributed, r.costs) == (D("797.5"), D("799.5"), 5)

    def test_without_a_cash_account_each_payment_is_a_flow(self):
        r = replay([buy(1, 100), sell(1, 130, 1)], "fifo", track_cash=False)
        assert (r.cash_total, r.contributed, r.realised_total) == (0, -30, 30)


class TestCorporateActions:
    def test_split_keeps_the_cost(self):
        r = replay([buy(10, 100), e("split", 1, instrument=X, ratio=4), sell(20, 30, 2)], "fifo")
        assert (only(r).quantity, only(r).cost_base, r.realised_total) == (20, 500, 100)

    def test_split_on_the_day_of_a_trade_applies_first(self):
        r = replay([buy(10, 100), sell(40, 30, 1), e("split", 1, instrument=X, ratio=4)], "fifo")
        assert r.realised_total == 200

    def test_reverse_split(self):
        r = replay([buy(100, 1), e("split", 1, instrument=X, ratio="0.1")], "fifo")
        assert (only(r).quantity, only(r).average_price) == (10, 10)

    def test_stock_dividend_spreads_over_lots(self):
        r = replay([buy(10, 100), buy(30, 100, 1), e("stock_dividend", 2, instrument=X, quantity=4)], "fifo")
        assert [x.quantity for x in r.lots[A, X]] == [11, 33]
        assert only(r).cost_base == 4000

    def test_spin_off_moves_a_share_of_the_cost(self):
        r = replay(
            [buy(10, 100), e("spin_off", 1, instrument=X, related=Y, ratio="0.5", cost_fraction="0.2")],
            "fifo",
        )
        found = {p.instrument: (p.quantity, p.cost_base) for p in positions(r)}
        assert found == {X: (10, 800), Y: (5, 200)}

    def test_merger_with_cash(self):
        # Cost 1000; 300 paid in cash gives back cost first, so no gain yet.
        r = replay([buy(10, 100), e("merger", 1, instrument=X, related=Y, ratio=2, amount=300)], "fifo")
        assert (only(r).instrument, only(r).quantity, only(r).cost_base) == (Y, 20, 700)
        assert (r.realised_total, r.cash_total) == (0, -700)

    def test_merger_that_pays_more_than_the_cost(self):
        r = replay([buy(10, 100), e("merger", 1, instrument=X, related=Y, ratio=1, amount=1200)], "fifo")
        assert (r.realised_total, only(r).cost_base) == (200, 0)

    def test_action_on_nothing_is_refused(self):
        with pytest.raises(ValidationError) as err:
            replay([e("split", 0, instrument=X, ratio=2)], "fifo")
        assert err.value.code == "nothing_held"


class TestOrder:
    def test_entry_order_does_not_matter(self):
        rows = [buy(5, 10), buy(5, 12, 1), sell(7, 15, 2), e("dividend", 3, instrument=X, amount=2)]
        a, b = replay(rows, "fifo"), replay(rows[::-1], "fifo")
        assert (a.realised_total, a.cash_total, a.quantities()) == (
            b.realised_total,
            b.cash_total,
            b.quantities(),
        )

    def test_sale_before_the_purchase_is_refused(self):
        early = sell(1, 15, 0)
        with pytest.raises(ValidationError) as err:
            replay([buy(5, 10, 1), early], "fifo")
        assert err.value.params["transaction_id"] == str(early.id)
        assert err.value.params["date"] == "2026-01-01"


@pytest.mark.parametrize(
    ("entry", "code"),
    [
        (e("buy", instrument=X, quantity=0, price=1), "must_be_positive"),
        (e("buy", quantity=1, price=1), "instrument_required"),
        (e("deposit", amount=5, instrument=X), "instrument_not_allowed"),
        (e("deposit"), "must_be_positive"),
        (e("interest"), "must_not_be_zero"),
        (e("split", instrument=X), "must_be_positive"),
        (e("split", instrument=X, ratio=2, fees=1), "fees_not_allowed"),
        (e("merger", instrument=X, related=X, ratio=2), "related_required"),
        (e("spin_off", instrument=X, related=Y, ratio=2, cost_fraction=1), "must_be_fraction"),
        (e("sell", instrument=X, quantity=1, price=1, fees=-1), "must_be_non_negative"),
        (e("gift", instrument=X), "unknown_type"),
    ],
)  # fmt: skip
def test_malformed_transactions(entry, code):
    with pytest.raises(ValidationError) as err:
        check(entry)
    assert err.value.code == code


# --- laws ----------------------------------------------------------------------------------------

amount = st.decimals("0.01", "10000", places=4)
fee = st.decimals("0", "20", places=2)
rate = st.decimals("0.2", "5", places=6)
step = st.tuples(
    st.sampled_from(
        ["buy", "sell", "dividend", "fee", "deposit", "withdrawal", "split", "transfer_in", "transfer_out", "interest", "stock_dividend", "merger", "spin_off"]
    ),
    st.sampled_from([A, B]), st.sampled_from([X, Y]), amount, amount, fee, rate, st.decimals("0.01", "1", places=3),
)  # fmt: skip


@settings(max_examples=300, deadline=None)
@given(st.lists(step, max_size=25), st.sampled_from(["fifo", "average"]), st.booleans(), rate, rate)
def test_result_adds_up_for_any_history(steps, method, track_cash, px, py):
    """Value less money paid in is always realised + unrealised + income − costs, whatever happened."""
    ledger = Ledger(method, track_cash)
    for day, (kind, account, instrument, a, b, f, fx, part) in enumerate(steps):
        held = ledger.held(account, instrument)
        other = Y if instrument == X else X
        if kind in ("sell", "transfer_out", "split", "stock_dividend", "merger", "spin_off") and held <= 0:
            continue
        if kind in ("deposit", "withdrawal") and not track_cash:
            continue
        fields = {
            "buy": {"quantity": a, "price": b, "fees": f}, "sell": {"quantity": held * part, "price": b, "taxes": f},
            "dividend": {"amount": a, "taxes": f}, "fee": {"amount": a}, "interest": {"amount": a},
            "deposit": {"amount": a}, "withdrawal": {"amount": a}, "split": {"ratio": fx},
            "transfer_in": {"quantity": a, "price": b, "fees": f}, "transfer_out": {"quantity": held * part},
            "stock_dividend": {"quantity": a}, "merger": {"ratio": fx, "amount": b, "related": other},
            "spin_off": {"ratio": fx, "cost_fraction": part * D("0.9"), "related": other},
        }[kind]  # fmt: skip
        ledger.apply(e(kind, day, account=account, instrument=None if kind in ("deposit", "withdrawal", "fee", "interest") else instrument, fx_rate=fx, **fields))  # fmt: skip
    price = {X: px, Y: py}
    value = ledger.cash_total + sum((q * price[i] for i, q in ledger.quantities().items()), D(0))
    cost = sum((lot.cost_base for lots in ledger.lots.values() for lot in lots), D(0))
    unrealised = value - ledger.cash_total - cost
    parts = ledger.realised_total + unrealised + ledger.income_total - ledger.costs
    assert abs(value - ledger.contributed - parts) < D("1e-20")
    assert all(lot.quantity > 0 and lot.cost_base >= 0 for lots in ledger.lots.values() for lot in lots)
