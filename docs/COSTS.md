# Costs

Spent so far: **nothing**. No paid service is connected, and none is switched on without the owner's approval.

| Item | Personal use | For other people | Certainty |
|---|---|---|---|
| Software | 0 | 0 | AGPL-3.0; everything used is open source |
| Server | 0 on one's own computer | A server with about 2 cores and 4 GB serves some 50 people per process | Measured load, [readiness](RELEASE_READINESS.md#performance); ask a host for the price |
| Market data | 0 | **Unknown and decisive.** Written consent of Coinbase and the index owners, a display plan of Twelve Data, an answer from Kraken | Quotes must be requested: [licences](DATA_LICENSES.md) |
| News | 0, official publishers | A licence for press headlines | Not requested |
| Company figures | 0, SEC | 0 | Public data of the US government |
| Language model | 0, local | Cost per question; a daily ceiling for the whole server is enforced, 0 by default | Depends on the provider |
| Email | 0 | A free or paid SMTP service | |
| Payment processing | none | A share of each payment | No provider chosen |
| Legal review, security review | none | One-off and recurring | Not requested |

## What a user costs

Computing and storage are small: 1,000 transactions take well under a megabyte. Data licences are usually a fixed monthly
amount, so they decide how many paying people are needed. For a fixed cost F a month and an average income of A per person:
people needed = F ÷ (A − payment fees − cost of questions to a language model). With A = $5, every $1,000 of fixed cost needs
more than 200 paying people.

**Recommendation:** ask for the data quotes before a payment provider is connected or any price is published.
