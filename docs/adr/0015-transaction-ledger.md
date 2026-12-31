# ADR-0015: The transaction ledger is the only source of a portfolio

Status: accepted, 30 December 2026

## Context

Typed-in holdings cannot explain where a value came from, cannot be reconciled and give no true return.

## Decision

`transactions` is the authority. Cash, lots, cost, realised profit, income and history are computed from it by one pure
function, `ledger.replay`. A row is never edited: a correction voids it and adds another that names it, and the database
enforces this. Every write replays the whole portfolio first and is refused if the result is impossible, for example
a sale of more than was held on that day. Results may be cached, keyed by the revision of the portfolio.

## Consequences

The same transactions always give the same figures. Each write costs a replay, which takes well under a second for tens of
thousands of rows. Short positions are not supported. Cash is kept in the portfolio's currency only; balances in other
currencies are converted at the rate of the transaction.
