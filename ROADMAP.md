# Roadmap and status

What each module can do is in the [feature inventory](docs/FEATURES.md).

## Wanger Finance

Status words in this table: **done** means built, tested and documented here. **Partly** names what is missing.

| Phase | Subject | Status | Missing or unproven |
|---|---|---|---|
| 0 | Audit, documents, decisions | done | |
| 1 | Foundation | done | Taken over from Wanger Trading and renamed |
| 2 | Identity and security | partly | Google sign-in and a mail provider never used for real; no outside review |
| 3 | Instruments and data providers | partly | Shares never tried with a real key; display licences missing |
| 4 | Market explorer | partly | Company figures never fetched from the real SEC service in this version |
| 5 | Watchlists | done | |
| 6 | Portfolio ledger | done | |
| 7 | Dashboard | done | |
| 8 | Analytics | done | No blended benchmark |
| 9 | Paper trading | done | |
| 10 | Journal and calculators | done | |
| 11 | Calendar and research | partly | Official publishers only, without forecasts |
| 12 | Alerts | done | No push messages |
| 13 | AI assistant | done | Small local models only |
| 14 | Reports and plans | partly | Payment activation pending |
| 15 | Languages, accessibility, design | partly | No test by a person with a screen reader |
| 16 | Hardening | partly | No outside security review |
| 17 | Release | partly | No public deployment: blocked by [licences](docs/COMPLIANCE.md) |

The evidence is in [docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md).

## Next

1. The owner answers: who will use it, and whether FRED may stay ([licences](docs/DATA_LICENSES.md)).
2. Connect the free outside services and test them for real: Twelve Data, an SMTP server, Google, the SEC contact.
3. A second person checks calculations and the Persian text, and uses it for a few weeks.
4. Before other people use it: permissions, a security review, and the [compliance list](docs/COMPLIANCE.md).

## Later, if users ask

Import settings for common brokers, PDF import, benchmarks with dividends and blended ones, dividend forecasts, push messages,
teams, feature switches, payments, sign-in through [Wanger Platform](docs/adr/0007-sign-in-providers.md).

## Not planned

Real orders, custody, signals and price forecasts.
