# Portfolio methodology

How holdings, results and returns are calculated from transactions. Code: `backend/modules/portfolio/ledger.py`
(`ledger-1`) and `performance.py` (`performance-1`). The version is shown beside every result; change it with the rules.
None of this is tax or accounting advice.

## The ledger

Every figure is replayed from the transactions, so it can be explained by them. A transaction is never edited: a correction
marks the earlier version as corrected and adds a new one. A history that cannot have happened, such as a sale before the
purchase, is refused with the date on which it breaks.

| Rule | Detail |
|---|---|
| Exactness | `Decimal` throughout; nothing is rounded before display |
| Currency | Every amount is kept in its own currency and in the portfolio's, at the rate of the transaction. Without a stated rate, the published rate of that day is used; without one, the entry is refused |
| Cash | One balance per account, in the portfolio's currency. Foreign cash balances are not modelled |
| Without cash tracking | Each purchase counts as money paid in and each receipt as money taken out |
| Same time | Deposits, then corporate actions, purchases, income, sales, withdrawals |

| Transaction | Effect |
|---|---|
| Purchase | Cost = quantity × price × multiplier + fees + taxes |
| Sale | Proceeds = quantity × price × multiplier − fees − taxes; result = proceeds − cost of the units sold |
| First in, first out | The oldest lots of the same account are closed first |
| Average cost | All units of an instrument in an account share one cost |
| Transfer in, out | Moves units with their cost. No gain arises; net paid in changes by the cost |
| Split | Units × ratio; cost unchanged |
| Dividend in shares | Adds units; cost unchanged |
| Spin-off | The stated share of the cost moves to the new company with the original dates |
| Merger | Units × ratio in the new company. Cash received first gives back cost; only the excess is a gain |
| Dividend, interest | Income before tax. Tax and fees on it count as costs |
| Fee, tax | Costs |

**Identity checked on every read:** realised + unrealised + income − costs = value − net paid in.

Unrealised result = value at today's rate − cost at the rates of purchase, so it contains the currency effect.
The part shown as currency = cost in the instrument's currency × (today's rate − average purchase rate).

## Value of a day

Quantity held at the end of the day × closing price × exchange rate of that day. Days are UTC.

- The price comes from the market source, else from a price the user entered, else from the user's own last transaction;
  its origin is shown.
- A market price may stand in for at most ten following days, for weekends and holidays. These days are counted on the page.
- Prices before a split are brought to the units of the day.
- A missing price or rate makes the value of the day unknown. It is never counted as zero, and returns over it are left open.

## Returns

| Figure | Formula |
|---|---|
| Return of a day | (value + money out) ÷ (value of the day before + money in) − 1 |
| Time-weighted | Product of (1 + daily return) − 1. Independent of when money was paid in; comparable with an index |
| Money-weighted | The rate at which the present value of opening value, payments and closing value is zero (XIRR, actual days ÷ 365), shown for the length of the period |
| Per year | (1 + total)^(365.25 ÷ days) − 1, only from 365 days on |
| Gain | Change in value − net payments |

Money paid in counts from the start of its day, money taken out until the end of its day. That is a convention: a large
payment in the middle of a volatile day shifts the return of that day.

The money-weighted rate is found by bisection between −99.99 % and 1,000,000 %. If no rate or more than one rate exists,
that is said and no number is given.

Transaction costs reduce returns. Dividends are in the portfolio's return; **the benchmark is a price index without
dividends**, which favours the portfolio. The page says so.

## Risk

Measured from daily returns, without days on which nothing was priced. Periods per year are counted from the data: about 252
for shares, 365 for coins.

| Figure | Formula | At least |
|---|---|---|
| Volatility | Sample standard deviation × √periods | 20 days |
| Downside deviation | √mean(min(return − risk-free, 0)²) × √periods, over all days | 20 |
| Largest fall | Largest fall of the growth index from an earlier high; payments play no part | 2 |
| Sharpe | Mean excess return ÷ standard deviation × √periods | 60 |
| Sortino | Mean excess return ÷ downside deviation × √periods | 60 |
| Calmar | Yearly return ÷ largest fall | 365 days |
| Value at risk, 95 % | Loss exceeded on 5 % of past days | 60 |
| Average loss beyond it | Mean of those days | 60 |
| Beta, correlation | Against the benchmark, on days priced for both | 60 shared |
| Alpha (Jensen) | (Mean excess return − beta × mean excess return of the benchmark) × periods | 60 shared |
| Tracking error | Standard deviation of the difference × √periods | 60 shared |
| Information ratio | Mean difference × periods ÷ tracking error | 60 shared |

Below its minimum a figure is replaced by the reason. The risk-free rate is the user's input, 0 by default.

## Checks of the records

Shown under "Checks and prices" and never corrected silently: result that does not add up, missing prices, negative cash,
likely duplicates, prices far from the market's, and stored daily values that differ from today's calculation.
A statement can be compared line by line; the differences are listed and nothing is changed.

## Calculators

`GET /calculators` returns the formula, limits and a worked example of each. The page shows the same text. Every worked example is a
test.

## How this was checked

`tests/financial/test_ledger.py`, `test_portfolio_performance.py` and `test_calculators.py` compare with results worked
out by hand or by a second method, and with random histories for the identity above. The author of the code wrote these tests: an
independent check by another person is still open.

## Known limits

- Short positions, options and futures margin are not part of portfolios; paper trading has short positions.
- Tax lots by specific choice, wash sales and national tax rules are missing.
- Corporate actions are entered by hand; no licensed source is connected.
- No blended benchmark, and no benchmark with dividends.
