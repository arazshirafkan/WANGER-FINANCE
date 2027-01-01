"""Dashboards, news, calendar, company figures, portfolio limits, exports, plans and administration."""

import csv
import io
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy import update

from backend.adapters.official import clean, publishers, read_ics
from backend.core.db import session_factory
from backend.core.platform_models import Job
from backend.modules.alerts import portfolios as limits
from backend.modules.alerts.service import after_quiet
from backend.modules.exports.document import printed
from backend.modules.identity.models import User
from backend.modules.news.service import collect
from backend.modules.portfolio.performance import Day
from tests import fixture_official
from tests.fixture_provider import set_quote
from tests.helpers import book, folio

pytestmark = pytest.mark.integration


class TestDashboards:
    def body(self, name="Mine", **config):
        return {"name": name, "config": {"widgets": [{"id": "a", "kind": "summary", "width": 2}], **config}}

    def test_life(self, api, make_user):
        d = api.post("/dashboards", self.body())
        api.error("POST", "/dashboards", "name_taken", 409, json=self.body())
        changed = self.body(
            widgets=[{"id": "b", "kind": "news", "hidden": True}], period="ytd", currency="EUR"
        )
        api.req("PUT", f"/dashboards/{d['id']}", json=changed)
        saved = api.get("/dashboards")[0]["config"]
        assert (
            saved["widgets"] == [{"id": "b", "kind": "news", "width": 1, "hidden": True}]
            and saved["period"] == "ytd"
        )
        api.post("/dashboards", self.body("Two"))
        api.error("POST", "/dashboards", "plan_limit", json=self.body("Three"))
        foreign = folio(make_user())
        api.error(
            "PUT", f"/dashboards/{d['id']}", "not_found", 404, json=self.body(portfolio_id=foreign["id"])
        )
        two = [{"id": "a", "kind": "news"}, {"id": "a", "kind": "news"}]
        api.error("PUT", f"/dashboards/{d['id']}", "invalid_request", 422, json=self.body(widgets=two))
        api.req("DELETE", f"/dashboards/{d['id']}")
        assert len(api.get("/dashboards")) == 1


class TestPublishers:
    def test_news_and_calendar(self, api):
        for _ in range(2):  # a second round changes nothing
            with session_factory().begin() as db:
                assert collect(db)["federal_reserve"] == {"headlines": 2, "events": 2}
        news = api.get("/news")
        assert {n["title"] for n in news["items"]} == {"Fed & markets", "ECB decides", "SEC adopts"}
        assert news["total"] == 3 and news["items"][0]["publisher"] == "Federal Reserve Board"
        assert [n["url"] for n in api.get("/news?q=ecb")["items"]] == [
            "https://www.ecb.europa.eu/press/b.en.html"
        ]
        assert api.get("/news?q=%25")["total"] == 0
        assert api.get("/news?topic=monetary_policy")["total"] == 2
        events = {e["name"]: e for e in api.get("/calendar")}
        assert set(events) == {
            "FOMC Meeting",
            "H.15 'Rates'",
            "Gross Domestic Product, 3rd Quarter (Advance Estimate)",
        }
        fomc = datetime.fromisoformat(events["FOMC Meeting"]["starts_at"])
        assert fomc.hour in (18, 19) and events["FOMC Meeting"]["time_known"]  # 2 p.m. in New York
        assert not events["H.15 'Rates'"]["time_known"]
        assert [e["name"] for e in api.get("/calendar?category=monetary_policy")] == ["FOMC Meeting"]
        api.error("GET", "/calendar?start=2026-01-01&end=2027-01-01", "range_days", 422)

    def test_one_failing_publisher_leaves_the_others(self, api):
        fixture_official.DOWN.add("www.ecb.europa.eu")
        try:
            with session_factory().begin() as db:
                r = collect(db)
        finally:
            fixture_official.DOWN.clear()
        assert r["ecb_press"] == {"headlines": "HTTP 404"} and r["sec"] == {"headlines": 1}

    def test_parsers(self):
        assert clean("&lt;p&gt;Rates &amp;amp; <b>more</b>&lt;/p&gt;\n") == "Rates & more"
        assert read_ics("BEGIN:VEVENT\nSUMMARY:a\\, b\n c\nEND:VEVENT")[0]["SUMMARY"] == "a, bc"


class TestCompanies:
    def test_figures_and_ratios(self, api):
        set_quote("AAPL", "130", "130")
        f = api.get(f"/fundamentals/{api.instrument('AAPL')}")
        assert f["status"] == "ok" and f["last_filing"]["form"] == "10-Q"
        assert f["trailing"]["revenue"] == {"value": "430", "ends_on": "2026-06-30", "basis": "trailing"}
        ratios = {r["key"]: r["value"] for r in f["ratios"]}
        assert (D(ratios["price_earnings"]), D(f["market_cap"]), D(ratios["return_on_equity"])) == (
            20,
            2600,
            D("0.5"),
        )
        assert ratios["dividend_yield"] is None and ratios["debt_equity"] is None  # not filed: not zero
        assert f["years"][-1]["revenue"] == "400"

    def test_without_filings(self, api, monkeypatch):
        assert api.get(f"/fundamentals/{api.instrument('BTC-USD')}")["status"] == "not_applicable"
        monkeypatch.setattr(publishers()["sec"], "contact", None)
        assert api.get(f"/fundamentals/{api.instrument('MSFT')}")["status"] == "not_configured"


class TestPortfolioAlerts:
    def test_fires_once_then_rests(self, api):
        p = folio(api, ("BTC-USD", "1"), cash="100")
        set_quote("BTC-USD", "100", "100")
        weight = api.post(
            "/portfolio-alerts", {"portfolio_id": p["id"], "kind": "weight_above", "threshold": "0.6"}
        )
        low = api.post(
            "/portfolio-alerts", {"portfolio_id": p["id"], "kind": "value_below", "threshold": "150"}
        )
        api.error("POST", "/portfolio-alerts", "must_be_fraction", 422, json={"portfolio_id": p["id"], "kind": "drawdown_above", "threshold": "20"})  # fmt: skip

        def look():
            fired = []
            for a in (weight, low):
                with session_factory().begin() as db:
                    fired.append(
                        limits.evaluate(
                            db, db.get(limits.PortfolioAlert, uuid.UUID(a["id"])), datetime.now(UTC)
                        )
                    )
            return fired

        assert look() == [False, False]
        set_quote("BTC-USD", "300", "300")
        assert look() == [True, False] and look() == [False, False]
        set_quote("BTC-USD", "20", "20")
        assert look() == [False, True]
        set_quote("BTC-USD", "300", "300")
        assert look() == [False, False]  # true again, but still resting
        kinds = [
            (n["params"]["rule"], n["params"]["symbol"])
            for n in api.get("/notifications")["items"]
            if n["kind"] == "portfolio_alert"
        ]
        assert sorted(kinds) == [("value_below", None), ("weight_above", "BTC-USD")]
        assert D(api.get("/portfolio-alerts")[1]["last_value"]) == D("0.75")

    def test_a_fall_from_the_high(self, api, monkeypatch):
        p = folio(api, ("BTC-USD", "1"), cash="100")
        a = api.post(
            "/portfolio-alerts", {"portfolio_id": p["id"], "kind": "drawdown_above", "threshold": "0.2"}
        )
        day = date(2026, 5, 1)
        values = [D(200), D(250), D(175)]
        days = [
            Day(day + timedelta(days=n), v, inflow=D(200) if n == 0 else D(0)) for n, v in enumerate(values)
        ]
        monkeypatch.setattr(limits.past, "history", lambda *_: SimpleNamespace(days=days))
        with session_factory().begin() as db:
            assert limits.evaluate(db, db.get(limits.PortfolioAlert, uuid.UUID(a["id"])), datetime.now(UTC))
        assert float(api.get("/portfolio-alerts")[0]["last_value"]) == pytest.approx(0.3)

    def test_unknown_prices_never_fire(self, api):
        i = api.post(
            "/instruments", {"symbol": "X1", "name": "X", "asset_class": "stock", "quote_currency": "USD"}
        )["id"]
        p = folio(api)
        book(api, p, "transfer_in", i, quantity="1", traded_at="2026-06-01T00:00:00Z")
        a = api.post(
            "/portfolio-alerts", {"portfolio_id": p["id"], "kind": "value_below", "threshold": "1000"}
        )
        with session_factory().begin() as db:
            assert not limits.evaluate(
                db, db.get(limits.PortfolioAlert, uuid.UUID(a["id"])), datetime.now(UTC)
            )
        assert api.get("/portfolio-alerts")[0]["last_value"] is None

    def test_quiet_hours(self, api):
        u = User(timezone="Asia/Tehran", quiet_from=22, quiet_to=7)
        at = datetime(2026, 5, 1, 20, 0, tzinfo=UTC)  # 23:30 in Tehran
        assert after_quiet(u, at) == datetime(2026, 5, 2, 3, 30, tzinfo=UTC)
        assert after_quiet(u, at + timedelta(hours=5)) == datetime(2026, 5, 2, 3, 30, tzinfo=UTC)
        assert after_quiet(u, at + timedelta(hours=8)) is None
        assert after_quiet(User(timezone="UTC"), at) is None
        me = api.req("PATCH", "/me", json={"quiet_from": 22, "quiet_to": 7})
        assert (me["quiet_from"], me["quiet_to"]) == (22, 7)
        api.error("PATCH", "/me", "required", 422, json={"quiet_from": 3})
        assert api.req("PATCH", "/me", json={"quiet_from": 5, "quiet_to": 5})["quiet_from"] is None


class TestExports:
    def make(self, api, p, **fields):
        body = {"portfolio_id": p["id"], "kind": "statement", "format": "csv", "locale": "en", **fields}
        return api.http.post("/api/v1/exports", json=body)

    def folio(self, api):
        set_quote("BTC-USD", "150", "150")
        p = folio(api, ("BTC-USD", "3"))
        book(
            api,
            p,
            "sell",
            "BTC-USD",
            quantity="1",
            price="140",
            traded_at=(datetime.now(UTC) - timedelta(days=3)).isoformat(),
            notes="=1+1",
        )
        book(api, p, "dividend", "BTC-USD", amount="7")
        return p

    @pytest.mark.parametrize("kind", ["statement", "performance", "transactions", "realised", "income"])
    @pytest.mark.parametrize("locale", ["en", "fa"])
    def test_all_kinds_and_formats(self, api, kind, locale):
        api.plan("pro")
        p = self.folio(api)
        for form, magic in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK"), ("pdf", b"%PDF")):
            r = self.make(api, p, kind=kind, format=form, locale=locale)
            assert r.status_code == 200 and r.content.startswith(magic), r.text[:300]
            assert r.headers["content-disposition"].endswith(f'.{form}"')

    def test_figures_agree_with_the_page(self, api):
        p = self.folio(api)
        rows = {r[0]: r for r in csv.reader(io.StringIO(self.make(api, p).content.decode("utf-8-sig"))) if r}
        page = api.get(f"/portfolios/{p['id']}")
        assert (
            D(rows["Value"][1]) == D(page["value"])
            and D(rows["Total result"][1]) == D(page["total_pnl"]) == 147
        )

        from openpyxl import load_workbook

        sheets = load_workbook(io.BytesIO(self.make(api, p, kind="transactions", format="xlsx").content))
        note = next(c for c in sheets.worksheets[1]["L"] if c.value == "=1+1")
        assert note.data_type != "f"

    def test_formulas_are_defused(self, api):
        text = self.make(api, self.folio(api), kind="transactions").text
        assert "'=1+1" in text and ",=1+1" not in text

    def test_missing_is_said(self, api):
        i = api.post(
            "/instruments", {"symbol": "X2", "name": "X", "asset_class": "stock", "quote_currency": "USD"}
        )["id"]
        p = folio(api)
        book(api, p, "transfer_in", i, quantity="1", traded_at="2026-06-01T00:00:00Z")
        text = self.make(api, p).text
        assert "Value,not available" in text and "Incomplete" in text and "X2" in text

    def test_period_and_plan(self, api):
        p = self.folio(api)
        assert self.make(api, p, format="pdf").json()["error"]["code"] == "feature_not_in_plan"
        old = self.make(api, p, kind="realised", end="2026-01-01").text
        assert "Realised result,0" in old
        assert self.make(api, p, start="2026-02-01", end="2026-01-01").status_code == 422
        for _ in range(9):
            self.make(api, p)
        assert self.make(api, p).json()["error"]["code"] == "plan_limit"

    def test_printed(self):
        values = ["1234.5", "0.000012345678", "-1500", "1000"]
        assert [printed(D(v), "?") for v in values] == ["1,234.5", "0.000012345678", "-1,500", "1,000"]


class TestPlans:
    def test_catalogue_is_what_is_enforced(self, api):
        r = api.get("/plans")
        assert r["current"] == "free" and r["payment_active"] is False
        assert [(p["plan"], p["monthly_usd"]) for p in r["plans"]] == [
            ("free", 0),
            ("investor", 5),
            ("pro", 15),
            ("advanced", 39),
            ("enterprise", None),
        ]
        assert r["plans"][0]["limits"]["portfolios"] == 5
        for n in range(5):
            api.post("/portfolios", {"name": f"p{n}", "currency": "USD"})
        api.error("POST", "/portfolios", "plan_limit", json={"name": "six", "currency": "USD"})


class TestAdministration:
    def promote(self, api, two_factor=True):
        with session_factory().begin() as db:
            db.execute(
                update(User).where(User.id == uuid.UUID(api.user["id"]))
                .values(role="admin", totp_enabled_at=datetime.now(UTC) if two_factor else None)
            )  # fmt: skip

    PATHS = ("/admin/users", "/admin/health", "/admin/jobs", "/admin/audit")

    def test_closed_to_everybody_else(self, api):
        for path in self.PATHS:
            api.error("GET", path, "admin_only", 403)
        api.error("PATCH", "/me", "invalid_request", 422, json={"role": "admin"})
        self.promote(api, two_factor=False)
        for path in self.PATHS:
            api.error("GET", path, "admin_needs_2fa", 403)

    def test_accounts(self, api, make_user):
        self.promote(api)
        other = make_user()
        folio(other, cash="98765")
        found = api.get(f"/admin/users?q={other.email}")
        assert found["total"] == 1 and "98765" not in str(found)
        path = f"/admin/users/{other.user['id']}"
        assert api.req("PUT", f"{path}/plan", json={"plan": "pro"})["plan"] == "pro"
        assert other.get("/plans")["current"] == "pro"
        api.req("PUT", f"{path}/active", json={"is_active": False})
        other.error("GET", "/me/sessions", "not_authenticated", 401)
        api.error(
            "PUT", f"/admin/users/{api.user['id']}/active", "not_yourself", 409, json={"is_active": False}
        )
        actions = [a["action"] for a in api.get("/admin/audit?action=admin.")["items"]]
        assert actions[:2] == ["admin.user_locked", "admin.plan_changed"]

    def test_jobs_and_health(self, api):
        self.promote(api)
        with session_factory().begin() as db:
            job = Job(
                kind="alert_email",
                payload={"event_id": str(uuid.uuid4())},
                status="failed",
                attempts=3,
                error="x",
            )
            db.add(job)
            db.flush()
            job_id = job.id
        assert str(job_id) in {j["id"] for j in api.get("/admin/jobs")}
        api.post(f"/admin/jobs/{job_id}/retry")
        api.error("POST", f"/admin/jobs/{job_id}/retry", "job_not_failed", 409)
        h = api.get("/admin/health")
        assert {p["id"] for p in h["publishers"]} == {"federal_reserve", "ecb_press", "sec", "bea"} and h[
            "users"
        ] >= 1


def test_calculators_route(api):
    listed = {c["name"]: c for c in api.get("/calculators")}
    assert len(listed) == 16
    r = api.post("/calculators/cagr", {"values": {"start": "100", "end": "121", "years": "2"}})
    assert r["results"][0] == {"key": "cagr", "kind": "percent", "value": "10"}
    api.error(
        "POST",
        "/calculators/cagr",
        "must_be_positive",
        422,
        json={"values": {"start": "0", "end": "1", "years": "1"}},
    )


def test_holdings_go_to_a_remote_model_only_with_their_own_consent(api, monkeypatch):
    from backend.modules.ai_research import service

    class Remote:
        name, is_local = "remote", False

        def complete(self, *_):
            raise AssertionError("the model must not be asked")

    monkeypatch.setattr(service, "language_model", lambda: Remote())
    folio(api, ("BTC-USD", "1"))
    api.req("PATCH", "/me", json={"ai_external_consent": True})
    ask = {"workflow": "portfolio_review", "question": "How is my portfolio?"}
    r = api.post("/research/ask", ask)
    assert r["messages"][-1]["content"]["notice"] == "portfolio_consent_required"
