# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-11 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.84% | -5.84% |
| Trading fees (modelled) | $13.92 | $2.00 |
| Claude API cost (measured) | $6.08 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$38.38 (-3.84%) | -$60.43 (-6.04%) |
| Worst fall from a peak | -1.87% | -6.12% |

**Verdict so far: the AI is AHEAD of buy-and-hold by $22.05 after all costs.**

Days since start: 28 - AI decisions made: 9 - API budget used: $6.08 of $60.00.

Stop-losses that sold a position between runs: 4.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$59.15 (-5.92%) |
| 60% SPY / 40% IEF | -$31.79 (-3.18%) |
| Equal weight, 8 ETFs | -$43.11 (-4.31%) |
| Trend rule (above 200-day average) | -$51.75 (-5.17%) |

Last decision (2026-12-11): HAE 10%.

Reason given: The market is in a correction: indexes are below both averages, breadth is poor, the Fed is hiking and credit spreads are widening, so I keep about 90% in cash and add no new names. I hold only HAE, which is acting well near its high, under its existing 120 stop. I will add leaders again once the indexes reclaim their averages and breadth improves.

Stop-losses in place: HAE at 120.00.
