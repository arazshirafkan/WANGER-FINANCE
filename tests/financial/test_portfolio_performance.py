"""Returns and risk of a portfolio against published formulas, hand calculations and numpy."""

import math
from datetime import date, timedelta
from decimal import Decimal as D

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.modules.portfolio import performance as perf
from backend.modules.portfolio.performance import Day, xirr

D0 = date(2026, 1, 1)


def day(n, value, inflow=0, outflow=0, traded=True):
    return Day(
        D0 + timedelta(days=n),
        None if value is None else D(str(value)),
        D(str(inflow)),
        D(str(outflow)),
        traded,
    )


def series(returns, start=1000.0):
    out, v = [day(0, start, start)], start
    for n, r in enumerate(returns, 1):
        v *= 1 + float(r)
        out.append(day(n, repr(v)))
    return out


class TestTimeWeighted:
    def test_deposits_do_not_count_as_gains(self):
        # +10 %, then 1,000 more arrives and the value rises by 5 %: 1.10 × 1.05 − 1 = 15.5 %
        days = [day(0, 1000, 1000), day(1, 1100), day(2, 2205, 1000)]
        r = perf.period(days, D0 - timedelta(days=1))
        assert r.twr.value == pytest.approx(0.155)
        assert (r.gain, r.net_flow) == (D(205), D(2000))

    def test_withdrawal(self):
        # 1000 grows to 1200 and 600 is taken out: the return of the day is 20 %.
        r = perf.period([day(0, 1000, 1000), day(1, 600, 0, 600)], D0)
        assert r.twr.value == pytest.approx(0.2)

    def test_sold_out_and_started_again(self):
        days = [day(0, 100, 100), day(1, 0, 0, 110), day(2, 0), day(3, 50, 50), day(4, 55)]
        assert perf.period(days, D0 - timedelta(days=1)).twr.value == pytest.approx(1.1 * 1.1 - 1)

    @pytest.mark.parametrize(
        ("days", "reason"),
        [
            ([day(0, 100, 100), day(1, None), day(2, 120)], "missing_prices"),
            ([day(0, 100, 100), day(1, -5)], "negative_value"),
            ([day(0, 100), day(1, 100)], "value_without_capital"),
        ],
    )
    def test_a_broken_chain_gives_a_reason_and_no_number(self, days, reason):
        r = perf.period(days, D0 - timedelta(days=1))
        assert (r.twr.value, r.twr.reason) == (None, reason)

    def test_total_loss(self):
        assert perf.period([day(0, 100, 100), day(1, 0)], D0).twr.value == -1

    def test_annual_rate_needs_a_year(self):
        assert perf.annualise(0.05, 200).reason == "under_one_year"
        assert perf.annualise(0.21, 731).value == pytest.approx(0.1, abs=2e-4)

    @settings(max_examples=100, deadline=None)
    @given(
        st.lists(
            st.tuples(st.floats(-0.2, 0.2), st.floats(0, 500), st.floats(0, 0.5)), min_size=1, max_size=40
        )
    )
    def test_flows_never_change_the_return(self, steps):
        """Money may come and go: the time-weighted return is the chain of the market's returns."""
        days, v = [day(0, 1000, 1000)], 1000.0
        for n, (r, inflow, share) in enumerate(steps, 1):
            end = (v + inflow) * (1 + r)
            out = end * share
            v = end - out
            days.append(day(n, repr(v), repr(inflow), repr(out)))
        expected = math.prod(1 + r for r, _, _ in steps) - 1
        assert perf.period(days, D0).twr.value == pytest.approx(expected, abs=1e-9)


class TestMoneyWeighted:
    def test_excel_reference(self):
        # The example of Microsoft's XIRR documentation: 0.373362535
        flows = [(date(2008, 1, 1), -10000), (date(2008, 3, 1), 2750), (date(2008, 10, 30), 4250),
                 (date(2009, 2, 15), 3250), (date(2009, 4, 1), 2750)]  # fmt: skip
        assert xirr([(d, D(a)) for d, a in flows]).value == pytest.approx(0.373362535, abs=1e-8)

    def test_simple_year(self):
        assert xirr([(date(2025, 1, 1), D(-100)), (date(2026, 1, 1), D(90))]).value == pytest.approx(-0.1)

    @pytest.mark.parametrize(
        ("flows", "reason"),
        [
            ([(D0, D(-1))], "too_few_flows"),
            ([(D0, D(-1)), (D0 + timedelta(days=9), D(-1))], "no_sign_change"),
            # −100, +230, −132 has the two solutions 10 % and 20 %.
            ([(date(2023, 1, 1), D(-100)), (date(2024, 1, 1), D(230)), (date(2024, 12, 31), D(-132))], "several_solutions"),
        ],
    )  # fmt: skip
    def test_no_single_answer(self, flows, reason):
        r = xirr(flows)
        assert (r.value, r.reason) == (None, reason)

    def test_no_yearly_rate_from_a_few_weeks(self):
        r = perf.period([day(0, 100, 100), *(day(n, 100 + n) for n in range(1, 20))], D0 - timedelta(days=1))
        assert r.mwr.reason == "under_one_year"
        assert r.mwr_period.value == pytest.approx(r.twr.value) == pytest.approx(0.19)


class TestPeriods:
    def test_starts(self):
        end, first = date(2026, 3, 31), date(2020, 5, 5)
        got = {p: perf.period_start(p, end, first) for p in perf.PERIODS}
        assert got["1m"] == date(2026, 2, 28) and got["ytd"] == date(2025, 12, 31)
        assert got["1y"] == date(2025, 3, 31) and got["all"] == date(2020, 5, 4)

    def test_young_history_is_marked(self):
        assert perf.period([day(0, 100, 100), day(1, 101)], date(2020, 1, 1)).shortened

    def test_months(self):
        rows = [(date(2026, 1, 30), 0.1), (date(2026, 1, 31), 0.1), (date(2026, 2, 1), -0.5)]
        got = perf.monthly_returns(rows)
        assert [(m["year"], m["month"], round(m["return"], 4)) for m in got] == [
            (2026, 1, 0.21),
            (2026, 2, -0.5),
        ]


class TestRisk:
    rng = np.random.default_rng(7)
    r = rng.normal(0.0005, 0.01, 400)

    def rows(self, r):
        days = series(r)
        found = perf.daily_returns(days[1:], D(1000))
        return days[1:], found

    def test_against_numpy(self):
        days, returns = self.rows(self.r)
        m = perf.risk_metrics(days, returns)
        year = 365.25
        assert m["volatility"].value == pytest.approx(self.r.std(ddof=1) * math.sqrt(year), rel=1e-6)
        assert m["sharpe"].value == pytest.approx(
            self.r.mean() / self.r.std(ddof=1) * math.sqrt(year), rel=1e-6
        )
        down = math.sqrt(np.mean(np.minimum(self.r, 0) ** 2))
        assert m["sortino"].value == pytest.approx(self.r.mean() / down * math.sqrt(year), rel=1e-6)
        curve = np.concatenate([[1], np.cumprod(1 + self.r)])
        worst = max(1 - curve / np.maximum.accumulate(curve))
        assert m["max_drawdown"].value == pytest.approx(worst, rel=1e-9)
        assert m["calmar"].value == pytest.approx((curve[-1] ** (year / 400) - 1) / worst, rel=1e-6)
        assert m["beta"].reason == "no_benchmark"

    def test_benchmark(self):
        b = self.rng.normal(0.0003, 0.012, 400)
        mine = 0.0001 + 1.5 * b
        days, returns = self.rows(mine)
        prices = dict(zip([d.day for d in days], np.cumprod(1 + b) * 50, strict=True))
        m = perf.risk_metrics(days, returns, 0.0, prices)
        assert m["beta"].value == pytest.approx(1.5, rel=1e-6)
        assert m["correlation"].value == pytest.approx(1)
        assert m["alpha"].value == pytest.approx(0.0001 * 365.25, rel=1e-3)
        assert m["beta"].n == 399

    def test_weekends_are_bridged(self):
        """A portfolio priced every day against a benchmark closed on weekends: same asset, so beta is 1."""
        days, returns = self.rows(self.r)
        prices = {d.day: float(d.value) for d in days if d.day.weekday() < 5}
        m = perf.risk_metrics(days, returns, 0.0, prices)
        assert m["beta"].value == pytest.approx(1, rel=1e-6)
        assert m["tracking_error"].value == pytest.approx(0, abs=1e-6)

    def test_carried_days_do_not_dampen_volatility(self):
        days = [Day(d.day, d.value, d.inflow, d.outflow, d.day.weekday() < 5) for d in series(self.r)]
        flat = [days[0], *(Day(b.day, b.value if b.traded else None, traded=b.traded) for b in days[1:])]
        filled, last = [], D(1000)
        for d in flat:
            last = d.value if d.value is not None else last
            filled.append(Day(d.day, last, d.inflow, d.outflow, d.traded))
        m = perf.risk_metrics(filled, perf.daily_returns(filled))
        assert 0.8 < m["volatility"].value / (0.01 * math.sqrt(365.25)) < 1.3

    def test_small_samples_have_no_ratios(self):
        days, returns = self.rows(self.r[:30])
        m = perf.risk_metrics(days, returns)
        assert m["volatility"].value and m["sharpe"].reason == "too_few_days"

    def test_drawdown_days(self):
        rows = [(D0 + timedelta(days=i), r) for i, r in enumerate([0.1, -0.2, 0.05, 0.3, -0.01])]
        f = perf.drawdowns(rows)
        assert f["max"] == pytest.approx(0.2)
        assert f["worst"]["peak"] == D0 and f["worst"]["trough"] == D0 + timedelta(days=1)
        assert f["worst"]["recovered"] == D0 + timedelta(days=3) and f["longest_days"] == 3
