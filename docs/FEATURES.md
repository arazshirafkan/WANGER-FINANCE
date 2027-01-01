# Feature inventory

1 January 2027. **Verified** = automated tests passed, and the screen was used in a real browser with the test market.
**Tested** = automated tests only. **Implemented** = built, with something below that was never tried for real.
Nothing is deployed.

| # | Module | Status | Where | Missing or unproven |
|---|---|---|---|---|
| 1 | Dashboard: 17 kinds of boxes; move, resize, hide, several dashboards; period, currency, portfolio, benchmark | Verified | `/` | Boxes move by buttons, not by dragging |
| 2 | Market data: freshness, source, gaps, replacement | Verified | `/markets` | Shares need a key that was never used for real; see [licences](DATA_LICENSES.md) |
| 3 | Instruments: search, identifiers, own instruments | Verified | `/discover` | |
| 3 | Company figures from SEC filings | Implemented | `/market` | Tested with invented filings only; needs a contact address; US companies only |
| 4 | Charts, 15 indicators, drawings, layouts | Verified | `/market`, `/charts` | |
| 5 | Watchlists, scanner | Verified | `/watchlists` | |
| 6 | Portfolios: 15 transaction types, lots, several accounts and currencies, corrections with history | Verified | `/portfolios` | Corporate actions by hand |
| 6 | Import from CSV and Excel: mapping, preview, undo | Verified | `/portfolios` | No ready-made settings per broker |
| 7 | Returns, comparison, risk, allocation, income, stress, rebalancing | Verified | `/analytics` | Blended benchmarks |
| 8 | Paper trading | Verified | `/paper` | No funding cost or liquidation |
| 9 | Journal, decision guardian, replay | Verified | `/journal` | |
| 10 | 16 calculators | Verified | `/calculators` | |
| 11 | Economic calendar: Fed, ECB, BEA | Implemented | `/calendar` | No forecasts, results or other countries; [reasons](adr/0017-official-sources.md) |
| 12 | Headlines: Fed, ECB, SEC | Implemented | `/news` | No press; needs a licence |
| 13 | Alerts on prices, indicators, portfolios; quiet hours; email | Verified | `/alerts` | Email only with a local test server. No push messages |
| 14 | AI assistant with cited facts and two separate consents | Verified | `/research` | Small local models only |
| 15 | Reports as PDF, Excel, CSV in two languages | Verified | `/reports` | |
| – | Plans and limits, enforced by the server | Verified | `/settings` | **Payment activation pending**: nothing can be bought |
| – | Administration: accounts, plans, health, jobs, audit | Tested | `/admin` | |
| – | Accounts, two-step sign-in, sessions, export, deletion | Verified | `/settings` | Google never with real credentials |
| – | English and Persian, light and dark, phone | Verified | everywhere | No test by a person with a screen reader |

## Deferred

Feature switches, teams, broker connections, push messages, native apps, blended benchmarks, payments.

## Will not be built here

Real orders, custody, personal investment advice, price forecasts.
