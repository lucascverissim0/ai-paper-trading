# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-04 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -0.88% | -3.81% |
| Trading fees (modelled) | $12.83 | $2.00 |
| Claude API cost (measured) | $3.54 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$25.23 (-2.52%) | -$40.08 (-4.01%) |
| Worst fall from a peak | -1.59% | -3.81% |

**Verdict so far: the AI is AHEAD of buy-and-hold by $14.86 after all costs.**

Days since start: 21 - AI decisions made: 5 - API budget used: $3.54 of $60.00.

Stop-losses that sold a position between runs: 3.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$28.36 (-2.84%) |
| 60% SPY / 40% IEF | -$15.00 (-1.50%) |
| Equal weight, 8 ETFs | -$22.66 (-2.27%) |
| Trend rule (above 200-day average) | -$36.81 (-3.68%) |

Last decision (2026-12-04): GKOS 10%, HAE 10%.

Reason given: The market is in a correction, with QQQ below both averages and the jobs report, a Fed hike and CPI all within a week, so I stay about 80% in cash. I keep the two healthcare leaders that are acting well near their highs. I lift GKOS's stop slightly and add nothing new until the indexes recover their averages.

Stop-losses in place: GKOS at 249.00, HAE at 116.00.
