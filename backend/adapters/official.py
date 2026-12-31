"""Publications of public institutions: press releases, release calendars and company filings.

Only feeds that the publishers offer for automatic reading are used, and only facts are taken: title, link, time, figure.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from email.utils import parsedate_to_datetime
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from defusedxml import ElementTree

from backend.adapters.base import ProviderError
from backend.adapters.http import HttpSource
from backend.core.config import get_settings

NEW_YORK = ZoneInfo("America/New_York")


@dataclass(frozen=True, slots=True)
class Headline:
    title: str
    url: str
    published_at: datetime
    topic: str


@dataclass(frozen=True, slots=True)
class Event:
    uid: str
    name: str
    category: str
    starts_at: datetime
    time_known: bool = True
    url: str | None = None
    source_ts: datetime | None = None


@dataclass(frozen=True, slots=True)
class Fact:
    item: str
    concept: str
    unit: str
    starts_on: date | None
    ends_on: date
    value: Decimal
    form: str
    fiscal_year: int | None
    fiscal_period: str | None
    filed_on: date
    accession: str


def clean(text: str) -> str:
    """Plain text of a title. Feeds mix entities, tags and line breaks."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(text))).split())


def read_rss(content: bytes, host: str, topic: dict[str, str], default: str) -> list[Headline]:
    try:
        root = ElementTree.fromstring(content)
    except Exception as exc:  # the parser and its safety checks raise several types
        raise ProviderError("invalid feed") from exc
    out = []
    for item in root.iter("item"):
        title, link = clean(item.findtext("title") or ""), (item.findtext("link") or "").strip()
        try:
            at = parsedate_to_datetime((item.findtext("pubDate") or "").strip())
        except ValueError:
            continue
        # A link must lead to the publisher: a changed feed must not be able to send readers elsewhere.
        url = httpx.URL(link) if link.startswith("https://") else None
        if (
            not title
            or url is None
            or not (url.host == host or url.host.endswith("." + host))
            or len(link) > 700
        ):
            continue
        at = at if at.tzinfo else at.replace(tzinfo=UTC)
        out.append(
            Headline(
                title[:500],
                re.sub(r"(?<!:)//+", "/", link),
                at.astimezone(UTC),
                topic.get((item.findtext("category") or "").strip(), default),
            )
        )
    return out


def read_ics(text: str) -> list[dict[str, str]]:
    """The properties of each VEVENT. Long lines are folded with a leading space (RFC 5545)."""
    lines = re.sub(r"\r?\n[ \t]", "", text).splitlines()
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in lines:
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            events.append(current)
            current = None
        elif current is not None and ":" in line:
            name, value = line.split(":", 1)
            current[name.split(";")[0]] = re.sub(r"\\([,;\\])", r"\1", value).replace("\\n", " ")
    return events


def read_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


class FederalReserve(HttpSource):
    id, publisher, country, currency = "federal_reserve", "Federal Reserve Board", "US", "USD"
    topics = {"Monetary Policy": "monetary_policy", "Enforcement Actions": "enforcement"}
    categories = {"FOMC": "monetary_policy", "Beige": "monetary_policy", "Stat": "statistics", "Speeches": "speech", "Testimony": "speech"}  # fmt: skip

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://www.federalreserve.gov", transport=transport)

    def headlines(self) -> list[Headline]:
        return read_rss(
            self.get("/feeds/press_all.xml").content, "federalreserve.gov", self.topics, "regulation"
        )

    def events(self) -> list[Event]:
        try:
            rows = json.loads(self.get("/json/calendar.json").content.decode("utf-8-sig"))["events"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("unexpected calendar") from exc
        out = []
        for row in rows:
            category = self.categories.get(row.get("type") or "")
            month = re.fullmatch(r"(\d{4})-(\d{2})", row.get("month") or "")
            if category is None or month is None:
                continue
            clock = re.fullmatch(r"(\d{1,2}):(\d{2}) ([ap])\.?m\.?", (row.get("time") or "").strip())
            at = (
                time(int(clock[1]) % 12 + (12 if clock[3] == "p" else 0), int(clock[2]))
                if clock
                else time(12)
            )
            name, link = clean(row.get("title") or "")[:300], row.get("link") or ""
            for number in re.findall(r"\d+", row.get("days") or ""):
                try:
                    day = date(int(month[1]), int(month[2]), int(number))
                except ValueError:
                    continue
                starts = datetime.combine(day, at, NEW_YORK).astimezone(UTC)
                out.append(
                    Event(
                        f"{day}|{at:%H%M}|{name}"[:200], name, category, starts, clock is not None,
                        link if link.startswith("https://www.federalreserve.gov/") else None,
                    )
                )  # fmt: skip
        return out


class EuropeanCentralBank(HttpSource):
    id, publisher, country, currency = "ecb_press", "European Central Bank", "EU", "EUR"

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://www.ecb.europa.eu", transport=transport)

    def headlines(self) -> list[Headline]:
        return read_rss(self.get("/rss/press.html").content, "ecb.europa.eu", {}, "monetary_policy")


class BureauOfEconomicAnalysis(HttpSource):
    id, publisher, country, currency = "bea", "US Bureau of Economic Analysis", "US", "USD"

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://www.bea.gov", transport=transport)

    def events(self) -> list[Event]:
        out = []
        for e in read_ics(self.get("/news/schedule/ics/online-calendar-subscription.ics").text):
            try:
                out.append(
                    Event(
                        e["UID"][:200], clean(e["SUMMARY"])[:300], "statistics", read_utc(e["DTSTART"]), True,
                        "https://www.bea.gov/news/schedule", read_utc(e["DTSTAMP"]) if "DTSTAMP" in e else None,
                    )
                )  # fmt: skip
            except (KeyError, ValueError):
                continue
        if not out:
            raise ProviderError("empty calendar")
        return out


# Our name of a figure -> the names companies file it under, best first.
CONCEPTS: dict[str, tuple[str, ...]] = {
    "revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"),
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss",),
    "eps_diluted": ("EarningsPerShareDiluted",),
    "dividends_per_share": ("CommonStockDividendsPerShareDeclared",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capital_expenditure": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    "assets": ("Assets",),
    "liabilities": ("Liabilities",),
    "equity": ("StockholdersEquity",),
    "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "long_term_debt": ("LongTermDebtNoncurrent", "LongTermDebt"),
    "shares": ("EntityCommonStockSharesOutstanding",),
}
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F"}


class SecurityAndExchangeCommission(HttpSource):
    """Press releases are open to all. Filings need the contact address that the SEC's access rules ask for."""

    id, publisher, country, currency = "sec", "US Securities and Exchange Commission", "US", "USD"
    pace = (5.0, 5)  # the published limit is 10 a second

    def __init__(self, contact: str | None, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://www.sec.gov", transport=transport)
        self.contact = contact

    def headlines(self) -> list[Headline]:
        return read_rss(self.get("/news/pressreleases.rss").content, "sec.gov", {}, "regulation")

    def company_facts(self, cik: str) -> list[Fact]:
        if not self.contact:
            raise ProviderError("no contact address is configured")
        self._client.headers["User-Agent"] = f"Wanger Finance {self.contact}"
        data = self.json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
        try:
            return self._facts(data["facts"])
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ProviderError("unexpected filing data") from exc

    @staticmethod
    def _facts(taxonomies: dict[str, Any]) -> list[Fact]:
        concepts = taxonomies.get("us-gaap", {}) | taxonomies.get("dei", {})
        out: dict[tuple[Any, ...], Fact] = {}
        for item, names in CONCEPTS.items():
            for concept in names:
                for unit, rows in concepts.get(concept, {}).get("units", {}).items():
                    for r in rows:
                        if r.get("form") not in FORMS:
                            continue
                        f = Fact(
                            item, concept, unit[:20], date.fromisoformat(r["start"]) if r.get("start") else None,
                            date.fromisoformat(r["end"]), Decimal(str(r["val"])), r["form"], r.get("fy"), r.get("fp"),
                            date.fromisoformat(r["filed"]), r["accn"],
                        )  # fmt: skip
                        key = (item, unit, f.starts_on, f.ends_on)
                        old = out.get(key)
                        # The newest filing wins, unless a better name of the same figure was already found.
                        if old is None or (old.concept == concept and f.filed_on >= old.filed_on):
                            out[key] = f
        return list(out.values())


@lru_cache
def publishers() -> dict[str, Any]:
    settings = get_settings()
    if settings.market_data_fixture:
        from tests.fixture_official import fixture_publishers  # type: ignore[import-not-found,unused-ignore]

        return dict(fixture_publishers())
    found = (
        FederalReserve(), EuropeanCentralBank(), BureauOfEconomicAnalysis(), SecurityAndExchangeCommission(settings.sec_contact),
    )  # fmt: skip
    return {p.id: p for p in found}
