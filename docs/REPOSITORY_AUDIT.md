# Repository audits

## Wanger Finance, before the build

30 December 2026. What was found, how it was checked, and what follows from it.

| Question | Finding | Evidence |
|---|---|---|
| Does Wanger Finance exist? | As a name only. The repository `WANGER-FINANCE` was empty: no commit, branch, issue or release | `git log` had no revision; the first commit is `5c245e8` |
| Is there code to build on? | Yes: Wanger Trading by the same owner, 319 files, AGPL-3.0 | Imported unchanged from `e7e6047`: its main branch and the later security audit |
| Backend | Python, FastAPI, SQLAlchemy 2, PostgreSQL 16, optional Redis; one modular application and a worker | `backend/`, `migrations/` (6 revisions) |
| Frontend | React 19, TypeScript, Vite, Tailwind 4; English and Persian | `apps/web/` |
| Tests at import | 503 of 503 backend tests passed on this machine | `pytest -n 4`, 24.8 s |
| Continuous integration | Lint, types, tests, three browsers, container start, backup restore, secret scan | `.github/workflows/` |
| Deployment | None. Containers and an HTTPS overlay exist; no public server | No environment or release in either repository |
| Secrets in the repository | None found in the imported tree | gitleaks runs over the whole history in CI |
| Wanger Platform (shared sign-in) | Exists beside it, "built and tested locally; not deployed" | Its own README |

### What could be reused

| Part | Decision | Reason |
|---|---|---|
| Sign-in, sessions, second factor, account export and deletion | keep | Tested; behind a provider interface so that Wanger Platform can replace it later ([ADR-0007](adr/0007-sign-in-providers.md)) |
| Market data with freshness, source and gaps | keep, extend | Already never shows a stale price as live |
| Charts, indicators, scanner, watchlists, price alerts | keep | Built and tested |
| Paper trading, journal, strategy lab, decision tools | keep | Separate from portfolios in code and tables |
| Grounded assistant | keep, extend | Every sentence is checked against stored facts |
| Portfolios | **replace** | Holdings were typed in and overwritten. There was no transaction, so no cost lots, realised profit, income or true return |

### What was missing against the specification

| Gap | Severity | Consequence |
|---|---|---|
| No transaction ledger, lots, realised results, corporate actions | critical | Holdings could not be explained or reconciled |
| No time-weighted or money-weighted return; "history" was today's holdings over old prices | high | A result could be misread as performance |
| No portfolio import, preview or rollback | high | |
| No arrangeable dashboard | high | |
| No general financial calculators | medium | |
| No economic calendar or news | medium | |
| No PDF or spreadsheet reports | medium | |
| No administration, and no role to protect one | medium | |
| Plans named student and professional; other prices and rules wanted | low | |
| No fundamentals | medium | Free official data exists for US companies only |

Severity is about the finance product; none of these is a leak or a wrong amount in the imported code.

### Complexity

Large. The ledger and the return calculation carry the financial risk, so they are pure functions with reference tests
and property tests. The rest is ordinary application work on an existing base. The biggest obstacles are outside the code:
[data licences](DATA_LICENSES.md), and accounts that only the owner can open.

## Wanger Trading, at the start

25 December 2026, revision `a339614`.

| Question | Finding |
|---|---|
| Contents | One file, `README.md`, with a title. No code, configuration, dependencies or tests |
| Branches | `main` with one commit |
| Visibility | Public |
| Secrets in history | None found |
| Continuous integration | None |
| Licence | None |

**Consequences.** Nothing had to be kept compatible, so the structure in [ARCHITECTURE](../ARCHITECTURE.md) was chosen
freely. Because the repository is public, secret scanning covers the whole history from the first build, and test data is
synthetic. The title in `README.md` was replaced by the present document; no other existing file was changed.

## Wanger Trading, before its upgrade

26 December 2026, revision `0027f58`, against the wider product requirements. "Critical" would have meant wrong money, leaked
data or an open door; none was found.

| Finding | Severity | Result |
|---|---|---|
| No technical indicators, no analysis of an instrument | high | Built, checked against TA-Lib |
| One plain chart without tools, layouts or live movement | high | Built |
| No watchlists, scanner or alerts | high | Built |
| No VaR, CVaR, risk contribution, margin or weekly loss limit | high | Built |
| Backtests on one timeframe, without monthly returns, optimisation table or comparison | medium | Built |
| Paper trading without stop-limit orders or equity curve | medium | Built |
| Prices only polled; no replacement when Coinbase fails | medium | Streaming, and a labelled replacement for display |
| Researcher with six workflows and no evaluation set | medium | Ten workflows, 60 judged answers in two languages |
| No public first page; both languages downloaded by everybody | medium | Built; first load fell from 176 to 97 KB |
| New routes could miss the cross-user test unnoticed | medium | The test now fails for an untried route |
| No figures for a monitor | medium | `/metrics` |
| Sessions lived 14 days even when unused | low | End after 3 unused days |
| Load test without the slowest 1 %, processor or memory | low | Added; it exposed two bottlenecks, both corrected |
| Google, Twelve Data and SMTP unproven with real accounts | external | Still open: needs the owner's credentials |

The architecture met the new requirements, so it was extended and not rewritten.
