# ADR-0014: Wanger Finance starts from Wanger Trading

Status: accepted, 30 December 2026

## Context

The repository was empty. Wanger Trading, by the same owner and under the same licence, already had tested sign-in, market
data with freshness, charts, paper trading and two languages. Writing these again would cost weeks and lose their tests.

## Decision

The tree of Wanger Trading was imported unchanged as the first commit, and Wanger Finance is developed from there in its
own repository. Nothing is shared at run time. The name of the revision is in the commit message.

## Consequences

Corrections in one product do not reach the other by themselves. The parts for traders stay available, but the navigation
puts investing first.
