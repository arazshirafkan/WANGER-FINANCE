# Wanger Finance

**Think clearly. Invest responsibly.**

Portfolios, markets, research and practice in one place, in English and Persian. Every figure shows where it comes from, how
old it is and how it was calculated, and says why when it is missing.

**Status: private beta, not ready for production or public use.** The market-data licences do not yet cover other
people, and no outside reviewer has checked the security: [release readiness](docs/RELEASE_READINESS.md).

It is not a broker, bank or adviser. It never sends a real order, never holds money or a broker's credentials, and never
predicts profit.

| Module | What it does |
|---|---|
| Dashboard | Boxes you arrange, several dashboards, period, currency and benchmark |
| Portfolios | Built from transactions: lots, several accounts and currencies, corrections with history, import with preview and undo |
| Analytics | Time- and money-weighted return, risk, allocation, income, stress, rebalancing |
| Calculators | 16, each with its formula and a worked example |
| News and calendar | Headlines and dates of the Federal Reserve, ECB, SEC and BEA |
| Reports | PDF, Excel and CSV |
| Market intelligence | Streaming prices from public sources with their age, source and gaps; charts with 15 indicators, volume profile and drawing tools |
| Analysis | Structure, levels, momentum and "if … then" scenarios, each with its evidence, method and limits |
| Scanner, watchlists, alerts | Filter all instruments; alerts on price or indicators, in the app or by email |
| Decision guardian | 20 transparent checks of a plan, plus your own rules; a locked copy once you commit |
| Risk engine | Position size, exposure, VaR and CVaR, margin, stress and risk of ruin |
| Paper trading | Market, limit, stop and stop-limit orders against live quotes, with fees, slippage, partial fills, a ledger and an equity curve |
| Journal | Every trade with its reason; CSV import and export, images, edit history |
| Performance lab | Results with sample sizes and confidence ranges |
| Strategy lab | Rules or sandboxed Python, several timeframes, optimisation, out-of-sample and walk-forward tests, comparison, over-fitting warnings |
| Market regime | A description of trend, volatility, liquidity and correlation; not a forecast |
| Decision replay | What you knew, before what happened; decision, execution and outcome judged apart |
| Learning engine | Patterns in your own trades, shown only when they pass a statistical test |
| AI researcher | Checked facts first; an optional language model that is refused when it is not grounded |

English and Persian (right to left), light and dark, phone to desktop.

## Run it

Needs Docker with Compose 2.24 or later. Everything it uses is free.

```sh
sh scripts/init-env.sh          # writes .env with random secrets
docker compose up --build -d
```

Open <http://localhost:8000> and create an account. Crypto, forex and index prices work without any key.
Optional free extras (Google sign-in, shares, a local language model) are described in
[.env.example](.env.example).

## Develop

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22, PostgreSQL 16 and optionally Redis.

```sh
uv sync && uv run alembic upgrade head && uv run python -m backend.cli seed
uv run uvicorn backend.api.main:app --reload     # API on :8000
uv run python -m backend.workers.main            # orders, backtests, learning
npm ci --prefix apps/web && npm run dev --prefix apps/web    # web app on :5173
```

[CONTRIBUTING.md](CONTRIBUTING.md) lists the checks; [docs/TESTING.md](docs/TESTING.md) explains them.

## Documents

[Product](docs/PRD.md) · [Architecture](ARCHITECTURE.md) · [Decisions](docs/adr/README.md) ·
[API](docs/API_CONTRACT.md) · [Database](docs/DATABASE_SCHEMA.md) · [Risk engine](docs/RISK_ENGINE_SPEC.md) ·
[Methodology](docs/FINANCIAL_METHODOLOGY.md) · [Market data](docs/MARKET_DATA_SPEC.md) · [AI policy](docs/AI_POLICY.md) · [Security](SECURITY.md) ·
[Privacy](docs/PRIVACY.md) · [Risk disclosure](docs/RISK_DISCLOSURE.md) ·
[Testing](docs/TESTING.md) · [Configuration](docs/CONFIGURATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Operations](docs/OPERATIONS.md) ·
[Portfolio calculations](docs/PORTFOLIO_METHODOLOGY.md) · [Features](docs/FEATURES.md) · [Known limitations](docs/KNOWN_LIMITATIONS.md) ·
[Data licences](docs/DATA_LICENSES.md) · [Adding a provider](docs/PROVIDERS.md) · [Compliance](docs/COMPLIANCE.md) · [Risks](docs/RISKS.md) ·
[Costs](docs/COSTS.md) · [Competitors](docs/COMPETITORS.md) · [Release checklist](docs/RELEASE_CHECKLIST.md) ·
[Roadmap and status](ROADMAP.md) · [Release readiness](docs/RELEASE_READINESS.md) · [Changelog](CHANGELOG.md)

<div dir="rtl">

## فارسی

ونگر فایننس پرتفو، بازار، پژوهش و تمرین را یکجا می‌آورد. پرتفو از تراکنش‌های شما ساخته می‌شود و هر رقم می‌گوید از کجا آمده
و چطور حساب شده است. همچنین کمک می‌کند پیش از معامله برنامه بنویسید، آن را با حدهای خودتان بسنجید، با پول شبیه‌سازی‌شده تمرین کنید
و بعد تصمیم را جدا از نتیجه‌اش مرور کنید. هیچ سفارش واقعی ثبت نمی‌کند و هیچ سودی را پیش‌بینی یا تضمین نمی‌کند.

برای اجرا، دو دستور بخش «Run it» را بزنید، نشانی `http://localhost:8000` را باز کنید و دکمهٔ «فارسی» را انتخاب کنید.

</div>

## Licence

[AGPL-3.0-or-later](LICENSE). Market data belongs to its providers; read
[their terms](docs/MARKET_DATA_SPEC.md#sources) before any public or commercial use.
Nothing here is investment advice; read the [risk disclosure](docs/RISK_DISCLOSURE.md).
