# Adding a data provider

A provider is an adapter. Modules ask `backend/adapters/registry.py` and never call a service themselves.

| Kind | Interface | Existing |
|---|---|---|
| Prices | `backend/adapters/base.py`, implemented in `market.py` | Coinbase, Kraken, FRED, Twelve Data |
| Live prices | `feeds.py` | Coinbase, Kraken |
| Publishers: news, calendar, company figures | `official.py` | Fed, ECB, BEA, SEC |
| Language model | `ai.py` | Any OpenAI-compatible endpoint |

1. **Read the terms first** and add a row to the [licence register](DATA_LICENSES.md): personal use, display to others,
   storing, commercial use. If displaying is not allowed, say so there; do not work around it.
2. Implement the interface. Convert numbers to `Decimal` from text. Times are UTC.
3. Raise `ProviderError` when there is no answer. Never return a guess, a zero or an older value as new.
4. Describe delay and kind of price in `ProviderInfo`; the interface shows both.
5. Keep keys in settings as secrets. They never reach the browser or the log.
6. Add simulated answers to `tests/integration`, including errors and malformed data, and one real call to `tests/external`.
7. Only after the real call passed may the documents say that the provider works.

Limits: outgoing calls go through `http.py`, which sets timeouts, a size limit and a general client name without personal data.
The SEC alone receives the operator's `WANGER_SEC_CONTACT`, because its rules require one.

Sources that refuse automated readers are not used: the BLS calendar and the Bank of England feed did.
