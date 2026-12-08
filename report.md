# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-08 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.10% | -3.83% |
| Trading fees (modelled) | $12.83 | $2.00 |
| Claude API cost (measured) | $4.17 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$28.03 (-2.80%) | -$40.34 (-4.03%) |
| Worst fall from a peak | -1.59% | -3.87% |

**Verdict so far: the AI is AHEAD of buy-and-hold by $12.31 after all costs.**

Days since start: 25 - AI decisions made: 6 - API budget used: $4.17 of $60.00.

Stop-losses that sold a position between runs: 3.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$41.99 (-4.20%) |
| 60% SPY / 40% IEF | -$22.15 (-2.21%) |
| Equal weight, 8 ETFs | -$29.98 (-3.00%) |
| Trend rule (above 200-day average) | -$51.68 (-5.17%) |

Last decision (2026-12-08): GKOS 10%, HAE 10%.

Reason given: The indexes sit below both key averages, with a Fed hike and CPI in the next two days, so I stay about 80% in cash and add nothing new. I keep HAE and GKOS, the two healthcare leaders acting well near their highs and outperforming the market. HAE's stop rises to 119, just under its base.

Stop-losses in place: GKOS at 249.00, HAE at 119.00.
