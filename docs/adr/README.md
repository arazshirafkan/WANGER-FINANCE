# Architecture decisions

| | Decision |
|---|---|
| [0001](0001-modular-monolith.md) | One modular application instead of services |
| [0002](0002-postgresql-jobs.md) | Jobs live in PostgreSQL; Redis is optional |
| [0003](0003-synchronous-database-access.md) | Synchronous database access |
| [0004](0004-decimal-money-float-statistics.md) | Decimal for money, floats for statistics |
| [0005](0005-strategy-sandbox.md) | User strategies run in a locked-down process |
| [0006](0006-paper-trading-only.md) | Paper trading only, filled from live quotes |
| [0007](0007-sign-in-providers.md) | Sign-in providers and a future Wanger Hub |
| [0008](0008-replay-review-is-separate.md) | A person's review never changes computed facts |
| [0009](0009-append-only-history.md) | The database enforces append-only history |
| [0010](0010-free-market-data.md) | Only free, documented market-data sources |
| [0011](0011-grounded-ai.md) | Language-model text must be backed by facts |
| [0012](0012-server-sessions.md) | Server sessions instead of access and refresh tokens |
| [0013](0013-live-prices.md) | One upstream line per venue, server-sent events to browsers |
| [0014](0014-import-wanger-trading.md) | Wanger Finance starts from Wanger Trading |
| [0015](0015-transaction-ledger.md) | The transaction ledger is the only source of a portfolio |
| [0016](0016-one-user-one-tenant.md) | One user is one tenant in the first release |
| [0017](0017-official-sources.md) | News, calendar and company figures come from official publishers |
| [0018](0018-plans-without-payment.md) | Plans are enforced, payment is not connected |
| [0019](0019-administrators.md) | Administrators see the service, not the money |
