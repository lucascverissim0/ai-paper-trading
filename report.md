# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-09 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.20% | -3.06% |
| Trading fees (modelled) | $12.83 | $2.00 |
| Claude API cost (measured) | $4.84 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$29.67 (-2.97%) | -$32.61 (-3.26%) |
| Worst fall from a peak | -1.59% | -3.87% |

**Verdict so far: the AI is AHEAD of buy-and-hold by $2.95 after all costs.**

Days since start: 26 - AI decisions made: 7 - API budget used: $4.84 of $60.00.

Stop-losses that sold a position between runs: 3.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$30.28 (-3.03%) |
| 60% SPY / 40% IEF | -$16.99 (-1.70%) |
| Equal weight, 8 ETFs | -$22.41 (-2.24%) |
| Trend rule (above 200-day average) | -$51.59 (-5.16%) |

Last decision (2026-12-09): GKOS 10%, HAE 10%.

Reason given: The market is still in a correction, with a Fed hike today and CPI tomorrow, so I stay about 80% in cash and add nothing new. I keep the two healthcare leaders, HAE and GKOS, which are acting well in tight ranges near their highs. I raise both stops slightly to sit just under their recent base lows.

Stop-losses in place: GKOS at 250.00, HAE at 120.00.
