# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-03 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.61% | -1.57% |
| Trading fees (modelled) | $12.83 | $2.00 |
| Claude API cost (measured) | $2.91 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$31.80 (-3.18%) | -$17.71 (-1.77%) |
| Worst fall from a peak | -1.61% | -1.80% |

**Verdict so far: the AI is BEHIND buy-and-hold by $14.09 after all costs.**

Days since start: 20 - AI decisions made: 4 - API budget used: $2.91 of $60.00.

Stop-losses that sold a position between runs: 3.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$6.83 (-0.68%) |
| 60% SPY / 40% IEF | -$12.65 (-1.26%) |
| Equal weight, 8 ETFs | -$17.68 (-1.77%) |
| Trend rule (above 200-day average) | -$29.21 (-2.92%) |

Last decision (2026-12-03): GKOS 10%, HAE 10%.

Reason given: The market is in a correction, with QQQ below both averages and a jobs report, a possible Fed hike and CPI all within a week, so I stay about 80% in cash. I keep the two healthcare leaders that are acting well, HAE in its tight base and GKOS at a new high, and raise HAE's stop to just under its base. I will add new names only once the indexes recover their 50-day averages.

Stop-losses in place: GKOS at 247.00, HAE at 116.00.
