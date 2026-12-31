# ADR-0017: News, calendar and company figures come from official publishers

Status: accepted, 30 December 2026

## Context

Free news interfaces forbid redistribution or stop without notice, and scraping is not acceptable.

## Decision

Only feeds that institutions publish for reuse are read: the Federal Reserve, the European Central Bank, the US Securities
and Exchange Commission and the US Bureau of Economic Analysis. Of news, only headline, link, publisher and times are stored.
Forecasts of economic figures are not shown, because no free licensed source has them. A publisher that refuses automatic
readers is not read.

## Consequences

The coverage is narrow and says so. A licensed source can be added behind the same interface. Company figures need a
contact address that the operator must set, because the publisher asks for one.
