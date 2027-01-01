# Known limitations

| Subject | Limitation |
|---|---|
| Public use | Not allowed by the present data licences; nothing is deployed |
| Shares and funds | No prices without a Twelve Data key; the key path was never used for real. Own prices can be entered |
| Company figures | US companies that file with the SEC; needs `WANGER_SEC_CONTACT`. Never run against the real service in this version |
| Calendar | Federal Reserve, ECB, BEA. No forecasts, results, earnings or dividends |
| News | Three official publishers, in English |
| Corporate actions | By hand |
| Portfolio | Long positions only; cash in one currency per portfolio |
| Tax | No tax report; lots are first in, first out or average |
| Benchmark | Prices without dividends; one at a time |
| Days | End at midnight UTC, also for exchanges that close earlier |
| Payment | None. Plans limit amounts; nothing can be bought |
| Alerts | In the app and by email; checked every few minutes, not at once |
| AI assistant | Slow on a computer without a graphics card; does not know news |
| Accessibility | Automatic checks only |
| Security | No independent review |
| Reports | At most a few thousand rows as PDF; CSV takes the rest |

More on single subjects: [security](../SECURITY.md#known-limits), [calculations](PORTFOLIO_METHODOLOGY.md#known-limits),
[tests](TESTING.md#not-covered).
