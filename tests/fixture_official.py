"""TEST-ONLY publishers: the real parsers fed with small recorded answers. ``NOW`` in the texts becomes a near date."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx

from backend.adapters.official import (
    BureauOfEconomicAnalysis,
    EuropeanCentralBank,
    FederalReserve,
    SecurityAndExchangeCommission,
)

DOWN: set[str] = set()


def _when(days: int, hour: int = 14) -> datetime:
    return (datetime.now(UTC) + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def rss(*items: tuple[str, str, int, str]) -> str:
    rows = "".join(
        f"<item><title>{t}</title><link><![CDATA[{u}]]></link><category>{c}</category>"
        f"<pubDate>{_when(d):%a, %d %b %Y %H:%M:%S} GMT</pubDate></item>"
        for t, u, d, c in items
    )
    return f'\ufeff<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>x</title>{rows}</channel></rss>'


def _calendar() -> str:
    soon = _when(3)
    rows = [
        {"title": "FOMC Meeting", "type": "FOMC", "time": "2:00 p.m.", "month": f"{soon:%Y-%m}", "days": str(soon.day),
         "description": "&lt;p&gt;Two-day meeting&lt;/p&gt;", "link": "https://www.federalreserve.gov/x.htm"},
        {"title": "H.15 &#39;Rates&#39;", "type": "Stat", "time": "", "month": f"{soon:%Y-%m}", "days": f"{soon.day}, 99"},
        {"title": "Holiday", "type": "Other", "time": "", "month": f"{soon:%Y-%m}", "days": "1"},
        {"title": "No month", "type": "Stat", "time": "4:15 p.m.", "days": "1"},
    ]  # fmt: skip
    return "\ufeff" + json.dumps({"events": rows})


def _ics() -> str:
    return (
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Gross Domestic Product\\, 3rd Quarter (Advance Estima\r\n te)\r\n"
        f"DTSTART;VALUE=DATE-TIME:{_when(5, 13):%Y%m%dT%H3000Z}\r\nDTSTAMP;VALUE=DATE-TIME:{_when(-9):%Y%m%dT%H%M%SZ}\r\n"
        "UID:bea-1\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )


def _fact(start: str | None, end: str, value: float, form: str, filed: str) -> dict:
    return ({"start": start} if start else {}) | {"end": end, "val": value, "form": form, "filed": filed, "fy": 2026, "fp": "FY", "accn": f"a-{filed}"}  # fmt: skip


def company() -> dict:
    """Invented company. Trailing revenue: 400 + 330 − 300 = 430; earnings per share 6 + 5 − 4.5 = 6.5."""

    def flow(year: float, now: float, before: float) -> list[dict]:
        return [
            _fact("2024-10-01", "2025-09-30", year, "10-K", "2025-11-01"),
            _fact("2024-10-01", "2025-06-30", before, "10-Q", "2025-08-01"),
            _fact("2025-10-01", "2026-06-30", now, "10-Q", "2026-08-01"),
            _fact("2025-10-01", "2026-06-30", now + 1000, "8-K", "2026-08-02"),
        ]

    def usd(rows: list[dict]) -> dict:
        return {"units": {"USD": rows}}

    return {
        "facts": {
            "us-gaap": {
                "Revenues": usd(flow(400, 330, 300)),
                "NetIncomeLoss": usd(flow(100, 80, 75)),
                "GrossProfit": usd(flow(200, 160, 145)),
                "EarningsPerShareDiluted": {"units": {"USD/shares": flow(6, 5, 4.5)}},
                "StockholdersEquity": usd(
                    [
                        _fact(None, "2025-09-30", 190, "10-K", "2025-11-01"),
                        _fact(None, "2026-06-30", 210, "10-Q", "2026-08-01"),
                    ]
                ),
            },
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {"shares": [_fact(None, "2026-07-15", 20, "10-Q", "2026-08-01")]}
                }
            },
        }
    }


def _answer(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.url.host in DOWN:
        return httpx.Response(404)
    if path == "/feeds/press_all.xml":
        return httpx.Response(
            200,
            text=rss(
                ("Fed &amp; markets", "https://www.federalreserve.gov/a.htm", -1, "Monetary Policy"),
                ("Elsewhere", "https://evil.example/a", -1, "Monetary Policy"),
                ("Script", "javascript:alert(1)", -1, "Monetary Policy"),
                ("Very old", "https://www.federalreserve.gov/old.htm", -900, "Other"),
            ),
        )
    if path == "/json/calendar.json":
        return httpx.Response(200, text=_calendar())
    if path == "/rss/press.html":
        return httpx.Response(200, text=rss(("ECB decides", "https://www.ecb.europa.eu//press/b.en.html", -2, "")))  # fmt: skip
    if path == "/news/pressreleases.rss":
        return httpx.Response(200, text=rss(("SEC adopts", "https://www.sec.gov/c", -3, "")))
    if path.endswith("online-calendar-subscription.ics"):
        return httpx.Response(200, text=_ics())
    if path.startswith("/api/xbrl/companyfacts/"):
        assert request.headers["user-agent"].endswith("ops@example.com")
        return httpx.Response(200, json=company())
    return httpx.Response(404)


def fixture_publishers():
    t = httpx.MockTransport(_answer)
    found = (
        FederalReserve(t), EuropeanCentralBank(t), BureauOfEconomicAnalysis(t), SecurityAndExchangeCommission("ops@example.com", t),
    )  # fmt: skip
    return {p.id: p for p in found}
