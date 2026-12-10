# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-10 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.87% | -4.34% |
| Trading fees (modelled) | $13.92 | $2.00 |
| Claude API cost (measured) | $5.46 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$38.12 (-3.81%) | -$45.37 (-4.54%) |
| Worst fall from a peak | -1.87% | -4.34% |

**Verdict so far: the AI is AHEAD of buy-and-hold by $7.24 after all costs.**

Days since start: 27 - AI decisions made: 8 - API budget used: $5.46 of $60.00.

Stop-losses that sold a position between runs: 4.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$36.31 (-3.63%) |
| 60% SPY / 40% IEF | -$23.67 (-2.37%) |
| Equal weight, 8 ETFs | -$30.83 (-3.08%) |
| Trend rule (above 200-day average) | -$51.59 (-5.16%) |

Last decision (2026-12-10): HAE 10%.

Reason given: The market is in a correction: indexes sit below key averages after a Fed hike, and breadth is weak. I stay about 90% in cash and add no new names until the indexes recover. I keep HAE, which is still acting like a leader near its high, with its stop unchanged at 120.

Stop-losses in place: HAE at 120.00.
