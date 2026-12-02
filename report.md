# AI paper-trading test - results (version 3: stock picking)

Last update: 2026-12-02 - status: running

Simulated money only. No real money is used or at risk.

Results restated as if $1,000 had been invested.

| | AI strategy | Buy and hold SPY |
|---|---|---|
| Return before costs | -1.32% | -1.38% |
| Trading fees (modelled) | $12.83 | $2.00 |
| Claude API cost (measured) | $2.33 | $0.00 |
| Other costs | $0.00 | $0.00 |
| Gain after all costs | -$28.33 (-2.83%) | -$15.81 (-1.58%) |
| Worst fall from a peak | -1.32% | -1.73% |

**Verdict so far: the AI is BEHIND buy-and-hold by $12.52 after all costs.**

Days since start: 19 - AI decisions made: 3 - API budget used: $2.33 of $60.00.

Stop-losses that sold a position between runs: 3.

Under 12 months, a result either way can be luck. Dividends are left out on both sides.

Simple rules on the same days, prices and fees (no AI cost):

| Rule | Gain after fees |
|---|---|
| Buy and hold QQQ (Nasdaq-100) | -$11.96 (-1.20%) |
| 60% SPY / 40% IEF | -$9.94 (-0.99%) |
| Equal weight, 8 ETFs | -$20.76 (-2.08%) |
| Trend rule (above 200-day average) | -$24.84 (-2.48%) |

Last decision (2026-12-02): GKOS 10%, HAE 10%.

Reason given: The market is in a correction with a Fed hike, jobs and CPI all due next week, so I keep about 80% in cash. I hold HAE in its tight base and add one 10% starter in GKOS, the cleanest healthcare leader at a new high, with a stop about 7% below. Most other candidates are takeover-pinned, dilution-driven one-off spikes or extended, wide-range biotech names, so I skip them.

Stop-losses in place: GKOS at 247.00, HAE at 115.00.
