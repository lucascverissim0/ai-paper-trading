# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-14 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.81% | -5.22% |
| Trading fees (modelled) | $13.92 | $2.00 |
| Claude API cost (measured) | $6.81 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$38.87 (-3.89%) | -$54.24 (-5.42%) |
| Worst fall from a peak | -1.87% | -6.12% |

**Verdict so far: the AI is AHEAD of buy-and-hold by $15.37 after all costs.**

Days since start: 31 - AI decisions made: 10 - API budget used: $6.81 of $60.00.

Stop-losses that sold a position between runs: 4.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$36.95 (-3.70%) |
| 60% SPY / 40% IEF | -$27.38 (-2.74%) |
| Equal weight, 8 ETFs | -$37.28 (-3.73%) |
| Trend rule (above 200-day average) | -$53.60 (-5.36%) |

Last decision (2026-12-14): HAE 10%.

Reason given: The market remains in a correction: indexes are below both averages, breadth is weak, the Fed is hiking into a soft labor market and credit spreads are widening. So I stay about 90% in cash and add no new names until the indexes reclaim their averages. I keep HAE, which is still holding a tight base near its high, with its stop at 120.

Stop-losses in place: HAE at 120.00.
