"""Portfolios through the API: transactions, valuation, history, imports, reconciliation."""

import io
import itertools
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.core.db import session_factory
from tests import fixture_provider as market
from tests.fixture_provider import DOWN, set_quote
from tests.helpers import book, folio

pytestmark = pytest.mark.integration


def ago(days, hour=12):
    return (
        (datetime.now(UTC) - timedelta(days=days))
        .replace(hour=hour, minute=0, second=0, microsecond=0)
        .isoformat()
    )


def day(days):
    return (datetime.now(UTC) - timedelta(days=days)).date().isoformat()


def new(api, **settings):
    return api.post("/portfolios", {"name": uuid.uuid4().hex[:8], "currency": "USD", **settings})


def custom(api, symbol="HOUSE", **fields):
    body = {"symbol": symbol, "name": symbol, "asset_class": "stock", "quote_currency": "USD", **fields}
    return api.post("/instruments", body)["id"]


def see(api, p):
    return api.get(f"/portfolios/{p['id']}")


class TestTransactions:
    def test_life_of_a_position(self, api):
        set_quote("BTC-USD", "130", "130")
        p = new(api)
        book(api, p, "deposit", amount="3000", traded_at=ago(9))
        book(api, p, "buy", "BTC-USD", quantity="10", price="100", fees="5", traded_at=ago(8))
        book(api, p, "buy", "BTC-USD", quantity="10", price="120", fees="5", traded_at=ago(7))
        book(api, p, "sell", "BTC-USD", quantity="15", price="130", fees="3", traded_at=ago(6))
        v = see(api, p)
        assert (D(v["realised_pnl"]), D(v["cash"])) == (D("339.5"), D("2737"))
        assert (D(v["value"]), D(v["unrealised_pnl"])) == (D("3387"), D("47.5"))
        assert D(v["total_pnl"]) == D(v["realised_pnl"]) + D(v["unrealised_pnl"]) == 387
        assert v["holdings"][0]["price_source"] == "coinbase"
        # The same records under the other method: another split of the same total.
        v = api.req("PATCH", f"/portfolios/{p['id']}", json={"cost_basis": "average"})
        assert (D(v["realised_pnl"]), D(v["total_pnl"])) == (D("289.5"), 387)
        lots = api.get(f"/portfolios/{p['id']}/lots")
        assert D(lots["closed"][0]["pnl"]) == D("289.5") and D(lots["open"][0]["quantity"]) == 5

    def test_impossible_histories_are_refused_and_leave_nothing(self, api):
        p = folio(api, ("BTC-USD", "1"))
        path = f"/portfolios/{p['id']}/transactions"
        btc = api.instrument("BTC-USD")
        e = api.error("POST", path, "insufficient_quantity", 422, json={"type": "sell", "traded_at": ago(1), "instrument_id": btc, "quantity": "2", "price": "5"})  # fmt: skip
        assert D(e["params"]["available"]) == 1
        # Dated before the purchase
        api.error("POST", path, "insufficient_quantity", 422, json={"type": "sell", "traded_at": ago(60), "instrument_id": btc, "quantity": "1", "price": "5"})  # fmt: skip
        api.error(
            "POST", path, "in_future", 422, json={"type": "deposit", "traded_at": ago(-2), "amount": "1"}
        )
        api.error("POST", path, "currency_mismatch", 422, json={"type": "buy", "traded_at": ago(1), "instrument_id": btc, "quantity": "1", "price": "5", "currency": "EUR"})  # fmt: skip
        assert api.get(path)["total"] == 2
        # Removing the purchase under a later sale is just as impossible.
        book(api, p, "sell", "BTC-USD", quantity="1", price="110", traded_at=ago(2))
        bought = next(t for t in api.get(path)["items"] if t["type"] == "buy")
        api.error("DELETE", f"{path}/{bought['id']}", "insufficient_quantity", 422)
        assert api.get(path)["total"] == 3

    def test_correction_keeps_the_old_row(self, api):
        p = new(api)
        t = book(api, p, "deposit", amount="100", traded_at=ago(3))
        path = f"/portfolios/{p['id']}/transactions"
        fixed = api.req(
            "PUT", f"{path}/{t['id']}", json={"type": "deposit", "traded_at": ago(3), "amount": "150"}
        )
        assert fixed["replaces_id"] == t["id"]
        assert D(see(api, p)["cash"]) == 150
        rows = api.get(f"{path}?voided=true")["items"]
        assert {r["void_reason"] for r in rows} == {None, "corrected"}
        api.error("DELETE", f"{path}/{t['id']}", "already_voided", 409)
        api.req("DELETE", f"{path}/{fixed['id']}")
        assert D(see(api, p)["cash"]) == 0

    def test_the_same_form_twice_is_one_transaction(self, api):
        p, key = new(api), str(uuid.uuid4())
        a = book(api, p, "deposit", amount="5", client_key=key)
        assert book(api, p, "deposit", amount="5", client_key=key)["id"] == a["id"]
        assert D(see(api, p)["cash"]) == 5

    def test_the_database_refuses_edits(self, api):
        p = new(api)
        t = book(api, p, "deposit", amount="5")
        for statement in (
            "UPDATE transactions SET amount = 6 WHERE id = :i",
            "UPDATE transactions SET voided_at = now(), void_reason = 'x', amount = 6 WHERE id = :i",
            "DELETE FROM transactions WHERE id = :i",
        ):
            with pytest.raises(DBAPIError, match="append-only"), session_factory().begin() as db:
                db.execute(text(statement), {"i": t["id"]})
        api.req("DELETE", f"/portfolios/{p['id']}")

    def test_exchange_rates(self, api):
        house = custom(api, "HAUS", quote_currency="EUR")
        p = new(api)
        t = book(api, p, "buy", house, quantity="1", price="100", traded_at=ago(3))
        assert (D(t["fx_rate"]), t["fx_source"], t["currency"]) == (D("1.1"), "ecb", "EUR")
        t = book(api, p, "buy", house, quantity="1", price="100", traded_at=ago(2), fx_rate="1.0")
        assert t["fx_source"] == "manual"
        h = see(api, p)["holdings"][0]
        assert (D(h["cost"]), D(h["fx_effect"]), D(h["price_effect"])) == (210, 10, 0)
        # A currency no source covers: the rate must be stated and then keeps serving, under its own name.
        home = custom(api, "KHANE", quote_currency="IRR")
        body = {
            "type": "buy",
            "traded_at": ago(1),
            "instrument_id": home,
            "quantity": "1",
            "price": "1000000",
        }
        api.error("POST", f"/portfolios/{p['id']}/transactions", "fx_rate_required", 422, json=body)
        api.post(f"/portfolios/{p['id']}/transactions", {**body, "fx_rate": "0.000001"})
        v = see(api, p)
        assert (
            v["complete"]
            and next(h for h in v["holdings"] if h["symbol"] == "KHANE")["fx_source"] == "last_trade"
        )

    def test_settings_that_cannot_change(self, api):
        p = folio(api, ("BTC-USD", "1"))
        path = f"/portfolios/{p['id']}"
        api.error("PATCH", path, "currency_fixed", 409, json={"currency": "EUR"})
        api.error("PATCH", path, "cash_in_use", 409, json={"track_cash": False})
        api.req("PATCH", path, json={"status": "archived"})
        api.error("POST", f"{path}/transactions", "portfolio_archived", 409, json={"type": "deposit", "traded_at": ago(1), "amount": "1"})  # fmt: skip
        assert api.get("/portfolios") == [] and len(api.get("/portfolios?archived=true")) == 1

    def test_accounts(self, api):
        p = new(api)
        path = f"/portfolios/{p['id']}/accounts"
        wallet = api.post(path, {"name": "Wallet", "kind": "wallet"})
        api.error("POST", path, "name_taken", 409, json={"name": "Wallet"})
        book(api, p, "deposit", amount="5", account_id=wallet["id"])
        api.error("DELETE", f"{path}/{wallet['id']}", "in_use", 409)
        api.req("DELETE", f"{path}/{p['accounts'][0]['id']}")
        api.error("DELETE", f"{path}/{wallet['id']}", "in_use", 409)


class TestValuation:
    def test_price_sources_are_named(self, api):
        p, house = new(api), custom(api)
        book(api, p, "transfer_in", house, quantity="2", traded_at=ago(5))
        v = see(api, p)
        assert (v["complete"], v["value"], v["missing"], v["holdings"][0]["freshness"]) == (False, None, ["HOUSE"], "unavailable")  # fmt: skip
        book(api, p, "buy", house, quantity="1", price="50", traded_at=ago(4))
        assert see(api, p)["holdings"][0]["price_source"] == "last_trade"
        api.req(
            "PUT",
            f"/portfolios/{p['id']}/prices",
            json={"instrument_id": house, "day": day(1), "price": "60"},
        )
        v = see(api, p)
        assert (v["holdings"][0]["price_source"], D(v["holdings"][0]["market_value"])) == ("manual", 180)
        # A later split makes the old price worth half as much per unit.
        book(api, p, "split", house, ratio="2")
        assert D(see(api, p)["holdings"][0]["market_value"]) == 180
        api.error("PUT", f"/portfolios/{p['id']}/prices", "in_future", 422, json={"instrument_id": house, "day": day(-2), "price": "1"})  # fmt: skip

    def test_a_source_that_is_down_never_gives_a_live_label(self, api):
        DOWN.add("twelve_data")
        p = new(api)
        book(api, p, "buy", "AAPL", quantity="1", price="100", traded_at=ago(3))
        h = see(api, p)["holdings"][0]
        assert h["freshness"] in ("last_trade", "stale")

    def test_allocation(self, api):
        set_quote("BTC-USD", "300", "300")
        house = custom(api, country="DE", sector="Property")
        p = folio(api, ("BTC-USD", "1"), (house, "1"), cash="100")
        a = api.get(f"/portfolios/{p['id']}/analysis")
        shares = {r["key"]: D(r["share"]) for r in a["allocation"]["sector"]}
        assert shares == {None: D("0.6"), "Property": D("0.2"), "cash": D("0.2")}
        assert sum(D(r["share"]) for r in a["allocation"]["account"]) == 1


class TestPerformance:
    def test_history_follows_the_market(self, api):
        p = new(api, track_cash=False)
        first = market.price(
            "BTC-USD", datetime.fromisoformat(day(100) + "T00:00:00+00:00").timestamp() + 86400
        )
        book(api, p, "buy", "BTC-USD", quantity="1", price=str(round(first, 5)), traded_at=ago(100, 23))
        set_quote("BTC-USD", "50000", "50000")
        r = api.get(f"/portfolios/{p['id']}/performance?period=all")
        assert r["status"] == "ok" and r["issues"] == [] and r["missing"] == []
        assert r["result"]["twr"]["value"] == pytest.approx(50000 / first - 1, rel=1e-6)
        assert r["result"]["mwr_period"]["value"] == pytest.approx(r["result"]["twr"]["value"], rel=1e-6)
        assert len(r["curve"]) == 101 and D(r["curve"][-1]["value"]) == 50000
        assert r["risk"] is None and r["risk_reason"] == "feature_not_in_plan"
        api.plan("investor")
        r = api.get(f"/portfolios/{p['id']}/performance?period=all&benchmark_id={api.instrument('BTC-USD')}")
        assert r["risk"]["beta"]["value"] == pytest.approx(1, abs=0.05)
        assert r["risk"]["volatility"]["value"] > 0
        before = float(
            market._dec(
                market.price("BTC-USD", datetime.fromisoformat(day(100) + "T00:00:00+00:00").timestamp())
            )
        )
        assert r["benchmark"]["return"] == pytest.approx(50000 / before - 1, rel=1e-6)
        assert r["benchmark"]["excess"] == pytest.approx(
            r["result"]["twr"]["value"] - r["benchmark"]["return"]
        )
        assert {x["period"] for x in r["periods"]} >= {"1d", "ytd", "all"}

    def test_deposits_change_nothing_and_new_records_are_seen_at_once(self, api):
        p = new(api)
        book(api, p, "deposit", amount="1000", traded_at=ago(40))
        path = f"/portfolios/{p['id']}/performance"
        assert api.get(path)["result"]["twr"]["value"] == 0
        book(api, p, "deposit", amount="5000", traded_at=ago(20))
        r = api.get(path)
        assert r["result"]["twr"]["value"] == 0 and D(r["result"]["net_flow"]) == 6000
        book(api, p, "interest", amount="60", traded_at=ago(10))
        assert api.get(path)["result"]["twr"]["value"] == pytest.approx(0.01)

    def test_shares_with_a_split_from_a_source_that_adjusts(self, api):
        """The source divides old prices by the split; the ledger holds the old number of shares."""
        p = new(api, track_cash=False)
        adjusted = market.price(
            "AAPL", datetime.fromisoformat(day(60) + "T00:00:00+00:00").timestamp() + 86400
        )
        book(api, p, "buy", "AAPL", quantity="10", price=str(round(adjusted * 4, 4)), traded_at=ago(60))
        book(api, p, "split", "AAPL", ratio="4", traded_at=ago(30))
        r = api.get(f"/portfolios/{p['id']}/performance")
        assert r["issues"] == []
        values = [D(x["value"]) for x in r["curve"]]
        # No jump on the day of the split.
        assert max(abs(b / a - 1) for a, b in itertools.pairwise(values)) < D("0.1")

    def test_unrecorded_split_is_noticed(self, api):
        p = new(api, track_cash=False)
        book(api, p, "buy", "AAPL", quantity="10", price="400", traded_at=ago(60))
        checks = api.get(f"/portfolios/{p['id']}/checks")
        assert not checks["ok"] and "price_far_from_market" in {c["code"] for c in checks["checks"]}

    def test_missing_prices_break_the_chain_with_a_reason(self, api):
        p = new(api)
        book(api, p, "transfer_in", custom(api), quantity="1", traded_at=ago(30))
        r = api.get(f"/portfolios/{p['id']}/performance")
        assert r["result"]["twr"] == {"value": None, "n": 0, "reason": "missing_prices"}
        assert r["missing"] == ["HOUSE"]

    def test_empty(self, api):
        assert api.get(f"/portfolios/{new(api)['id']}/performance")["status"] == "no_transactions"
        assert api.get("/wealth/performance")["status"] == "no_transactions"
        assert D(api.get("/wealth")["value"]) == 0

    def test_everything_together(self, api):
        set_quote("BTC-USD", "200", "200")
        folio(api, ("BTC-USD", "1"), cash="100")
        euro = new(api, currency="EUR")
        book(api, euro, "deposit", amount="100", traded_at=ago(20))
        w = api.get("/wealth?currency=USD")
        assert D(w["value"]) == 410 and w["complete"] and len(w["portfolios"]) == 2
        assert {r["key"]: D(r["value"]) for r in w["allocation"]["currency"]} == {"USD": 300, "EUR": 110}
        r = api.get("/wealth/performance?currency=USD")
        assert D(r["curve"][-1]["value"]) == 410 and D(r["result"]["net_flow"]) == 310

    def test_income(self, api):
        p = folio(api, ("BTC-USD", "1"))
        book(api, p, "dividend", "BTC-USD", amount="7", taxes="1", traded_at=ago(3))
        i = api.get(f"/portfolios/{p['id']}/analysis")["income"]
        assert D(i["total"]) == D(i["last_12_months"]) == 7
        v = see(api, p)
        assert (D(v["income"]), D(v["costs"])) == (7, 1)


CSV = """Date,Type,Symbol,Quantity,Price,Fee,Amount,Reference
2026-01-05,Deposit,,,,,10000,a1
2026-01-06,Buy,BTC-USD,2,100,1.5,,a2
2026-01-06,Buy,BTC-USD,2,100,1.5,,a3
2026-02-01,Sell,BTC-USD,-1,150,-1,,a4
2026-02-02,خرید,ETH-USD,۳,۲۰,,,a5
2026-02-03,Dividend,ETH-USD,,,,4.2,a6
"""


class TestImport:
    def upload(self, api, p, content, name="t.csv"):
        return api.post(f"/portfolios/{p['id']}/imports", files={"file": (name, content)})

    def run(self, api, p, up, step="commit", **options):
        return api.post(
            f"/portfolios/{p['id']}/imports/{up['id']}/{step}", {"mapping": up["mapping"], **options}
        )

    def test_preview_commit_repeat_rollback(self, api):
        p = new(api)
        up = self.upload(api, p, CSV)
        assert up["mapping"]["traded_at"] == "Date" and up["rows"] == 6
        seen = self.run(api, p, up, "preview")
        assert seen["possible"] and seen["valid"] == 6 and seen["duplicates"] == 0
        assert {h["symbol"]: D(h["after"]) for h in seen["impact"]["holdings"]} == {
            "BTC-USD": 3,
            "ETH-USD": 3,
        }
        assert D(seen["impact"]["cash_after"]) == D("9690.2")
        assert api.get(f"/portfolios/{p['id']}/transactions")["total"] == 0  # a preview stores nothing
        done = self.run(api, p, up)
        assert done["imported"] == 6 and done["impact"] == seen["impact"]
        assert D(see(api, p)["cash"]) == D(seen["impact"]["cash_after"])
        api.error("POST", f"/portfolios/{p['id']}/imports/{up['id']}/commit", "import_finished", 409, json={"mapping": up["mapping"]})  # fmt: skip
        again = self.upload(api, p, CSV + "2026-02-04,Fee,,,,,1,a7\n")
        assert self.run(api, p, again)["imported"] == 1
        book(api, p, "sell", "BTC-USD", quantity="3", price="100", traded_at=ago(1))
        api.error("POST", f"/portfolios/{p['id']}/imports/{up['id']}/rollback", "insufficient_quantity", 422)
        assert api.post(f"/portfolios/{p['id']}/imports/{again['id']}/rollback")["removed"] == 1
        assert [b["status"] for b in api.get(f"/portfolios/{p['id']}/imports")] == [
            "rolled_back",
            "completed",
        ]

    def test_identical_fills_are_kept(self, api):
        p, line = new(api), "2026-01-06,deposit,5\n"
        up = self.upload(api, p, "date,type,amount\n" + line * 3)
        assert self.run(api, p, up)["imported"] == 3
        up = self.upload(api, p, "date,type,amount\n" + line * 4)
        assert self.run(api, p, up)["imported"] == 1

    def test_errors_name_line_and_column(self, api):
        p = new(api)
        up = self.upload(api, p, "date,type,symbol,quantity,price\n05/01/2026,Buy,BTC-USD,1,1\n2026-01-05,Gift,,1,1\n2026-01-05,Buy,NOPE,x,1\n2026-01-05,Merger,BTC-USD,1,1\n")  # fmt: skip
        r = self.run(api, p, up, "preview")
        found = {e["line"]: {x["code"] for x in e["errors"]} for e in r["errors"]}
        assert found == {2: {"invalid_date"}, 3: {"unknown_type"}, 4: {"unknown_symbol", "invalid_number"}, 5: {"enter_by_hand"}}  # fmt: skip
        api.error("POST", f"/portfolios/{p['id']}/imports/{up['id']}/commit", "import_has_errors", 422, json={"mapping": up["mapping"]})  # fmt: skip

    def test_all_or_nothing(self, api):
        p = new(api)
        up = self.upload(api, p, "date,type,symbol,quantity,price\n2026-01-05,Buy,BTC-USD,1,1\n2026-01-06,Sell,BTC-USD,2,1\n")  # fmt: skip
        r = self.run(api, p, up, "preview")
        assert not r["possible"] and r["problem"]["params"] | {"available": 0, "date": 0} == {"line": 3, "reason": "insufficient_quantity", "available": 0, "date": 0}  # fmt: skip
        api.error("POST", f"/portfolios/{p['id']}/imports/{up['id']}/commit", "import_row_failed", 422, json={"mapping": up["mapping"]})  # fmt: skip
        assert api.get(f"/portfolios/{p['id']}/transactions")["total"] == 0

    def test_excel(self, api):
        from openpyxl import Workbook

        book_, out = Workbook(), io.BytesIO()
        sheet = book_.active
        sheet.append(["Date", "Type", "Symbol", "Quantity", "Price"])
        sheet.append([datetime(2026, 1, 5), "Buy", "SHOP", 0.1, 1234.56])
        book_.save(out)
        p = new(api)
        up = self.upload(api, p, out.getvalue(), "t.xlsx")
        r = self.run(api, p, up, create_missing_class="stock", create_missing_currency="USD")
        assert r["created_instruments"] == ["SHOP"]
        t = api.get(f"/portfolios/{p['id']}/transactions")["items"][0]
        assert (D(t["quantity"]), D(t["price"]), t["traded_at"][:10]) == (
            D("0.1"),
            D("1234.56"),
            "2026-01-05",
        )
        broken = {"file": ("x.xlsx", b"PK\x03\x04broken")}
        api.error("POST", f"/portfolios/{p['id']}/imports", "xlsx_malformed", 422, files=broken)


class TestReconcile:
    def test_against_a_statement(self, api):
        p = folio(api, ("BTC-USD", "2"), ("ETH-USD", "1"), cash="50")
        body = {"account_id": p["accounts"][0]["id"], "cash": "49", "holdings": {api.instrument("BTC-USD"): "2", api.instrument("SOL-USD"): "3"}}  # fmt: skip
        r = api.post(f"/portfolios/{p['id']}/reconcile", body)
        assert {h["symbol"]: h["status"] for h in r["holdings"]} == {"BTC-USD": "match", "ETH-USD": "not_on_statement", "SOL-USD": "differs"}  # fmt: skip
        assert not r["matches"] and D(r["cash"]["difference"]) == -1

    def test_own_checks(self, api):
        p = folio(api, ("BTC-USD", "1"), price="50000", cash="50")
        r = api.get(f"/portfolios/{p['id']}/checks")
        assert r["ok"], r
        book(api, p, "withdrawal", amount="80", traded_at=ago(5))
        book(api, p, "withdrawal", amount="80", traded_at=ago(5))
        codes = {c["code"] for c in api.get(f"/portfolios/{p['id']}/checks")["checks"] if not c["ok"]}
        assert codes == {"cash_negative", "possible_duplicates"}


def test_identifiers(api):
    apple = "US0378331005"
    i = custom(api, "MYAPPLE", identifiers={"isin": apple.lower()})
    assert api.get(f"/instruments/{i}")["identifiers"] == {"isin": apple}
    assert [x["symbol"] for x in api.get(f"/instruments?q={apple}")] == ["MYAPPLE"]
    bad = {
        "symbol": "B",
        "name": "B",
        "asset_class": "bond",
        "quote_currency": "USD",
        "identifiers": {"isin": "US0378331006"},
    }
    assert api.http.post("/api/v1/instruments", json=bad).status_code == 422
