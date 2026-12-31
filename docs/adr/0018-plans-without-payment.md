# ADR-0018: Plans are enforced, payment is not connected

Status: accepted, 30 December 2026

## Context

Prices are ideas until customers confirm them, and taking money needs a legal owner, terms, tax handling and a provider
account.

## Decision

Plans, limits and features are checked on the server from one table of definitions. An administrator can change a user's
plan. No page asks for a card or pretends that a purchase is possible; it says that payment is not active.

## Consequences

Limits can be tested now. Connecting a payment provider later changes who sets the plan, not where it is checked.
