# AI paper-trading test

A forward test of one question: **can Claude, picking individual stocks, beat simply buying and
holding the S&P 500 (SPY) once every cost is counted?** The owner's target is +100% a year.

Everything runs on its own in the cloud. It uses **simulated money only**: the code only knows
Alpaca's paper-trading address and cannot place a real trade.

## What to expect, honestly (read first)

- No public, audited strategy makes 100% a year reliably. The best verified long record, Renaissance
  Technologies' Medallion fund, averaged about 66% a year before fees and 39% after (1988-2018,
  reconstructed by its biographer); it is closed to outsiders and trades at high frequency.
- The verified people who made 100%+ in a year are real-money contest winners trading **momentum
  growth stocks**: Mark Minervini won the US Investing Championship with +155% (1997) and +334.8%
  (2021). Kristjan Kullamagi ("Qullamaggie"), a breakout trader, reports turning a few thousand dollars
  into tens of millions; that is self-reported, not audited. Their common method: buy the market's
  strongest stocks as they break out near new highs, cut each loser fast with a stop-loss, let
  winners run, concentrate in a few names, step aside when the market is weak. About 30% of their
  trades win; the few big winners pay for everything.
- Version 3 automates the closest version of that method. +100% is the target, not a promise. A
  concentrated stock portfolio can also fall 30-50%. A 2026 study that rebuilt published AI trading
  agents with costs and look-ahead controlled ("The Alpha Illusion", arXiv 2605.16895) found they
  trailed buy-and-hold on 4 of 5 stocks. Judge after months, not weeks.
- No backtest is possible: Claude already knows past market moves, so only this forward test counts.

## How it works (version 3, since 2026-11-13)

Every US trading day the **keeper** starts the run 30 minutes after the open (10:00 New York time), and once
more 45 minutes later if that day's run saved nothing. A run never decides twice a day. It starts the strategy
orchestrator the same way one hour after the open (see *Strategy orchestrator*).

Why a keeper (since 2026-12-08): GitHub's own timer started this project's runs 8 to 12 hours late, after the
US close, so from 13 November to 4 December the run decided on only 5 of 16 trading days. The keeper
([bot/keeper.py](bot/keeper.py), workflow `keeper`) is a chain of GitHub runs that wait: each one sleeps until
something is due, starts it at the right minute, and after 5.5 hours queues the next keeper run, which takes
over (GitHub stops a job at 6 hours). One keeper runs at a time. It reads the market calendar only: no order,
no AI call, no cost (GitHub does not charge Actions minutes on a public repository). GitHub's own timers stay
as spares: `daily-run` keeps its four tries (14:50, 16:30, 18:10 and 19:40 UTC) and `keeper` restarts itself
every 3 hours if the chain ever breaks. A keeper run that fails within 30 minutes queues no next run, so a
broken keeper can never start runs in a loop; GitHub emails the failure (also when Alpaca refuses the keys, or
its calendar stays unreadable for a whole keeper run). To stop the keeper, cancel its running run under
*Actions* (or disable the `keeper` workflow).

What one run does:

**When Claude is asked (since 2026-12-14, Lucas's choice: less API cost).** The run starts every trading day and
the screen (step 1) is always made, but Claude (steps 2 to 4) is asked only on the first trading day of each week
and on days when something changed since its last valid decision: a stop-loss sold, the market condition changed
(the orchestrator's rule from SPY, see *Strategy lab*), a price reached its stop, some shares have no open
stop-loss order at Alpaca (checked against Alpaca's open orders every day), or an order of the last decision did
not fill. On a quiet day nothing is bought or sold, the stop-loss orders at Alpaca stay in place, nothing is spent,
and the dashboard lists the day as a quiet day. A failed decision is asked again the next day. The market
condition is read from the same prices as the orchestrator's, so on the days it changes both are asked and the
orchestrator reuses the stock side's news briefing; on a day the orchestrator is asked alone, it gets the stock
side's latest briefing, marked with its date.

1. **Screen (code, free).** Every active, tradable US-listed stock, ETF and ADR (foreign companies
   listed in the US) on NYSE, Nasdaq, NYSE Arca, NYSE American and Cboe, about 8,000 symbols. It keeps
   the liquid ones (price at least $5, at least $20M traded a day) in the "trend template" of momentum
   traders: price above rising 50, 150 and 200-day averages, within 25% of the 52-week high, at least
   30% above the 52-week low, and stronger than 70% of liquid stocks over 3-12 months. Leveraged funds
   are left out of the screen. The 40 strongest become the day's candidates. It also measures the market
   backdrop: SPY, QQQ and IWM against their averages, and the share of stocks in an uptrend.
2. **Analyst (Claude Haiku 5.5, cheap).** For each new candidate and each stock held, it reads the
   price figures and the last 15 headlines (free Alpaca news) and writes a short card: business,
   growth facts, catalysts, risks, next earnings date if stated, and a setup score from 1 to 10.
   Cards are reused for 7 days, so most days only new candidates cost anything.
3. **Market briefing (Claude Opus 5.5 + web search).** Up to 5 searches on the first day, 3 after:
   market direction, Fed and rates, earnings calendar, leading groups, news on holdings and top
   candidates. Plus free economic data from FRED (rates, yield curve, inflation, unemployment, credit
   spreads, VIX).
4. **Decision (Claude Opus 5.5, three independent answers).** It sees all of the above, its positions
   with gains and stops, and a scorecard of its past decisions. Each answer lists the stocks to hold,
   their weight, a stop-loss price and a reason. **A stock is held only if most answers hold it**, at the
   median weight. It may also name any tradable stock that is not a candidate (e.g. a stock it reads
   about in the news).
5. **Orders and stop-losses.** Sells first, then buys in whole shares with the cash available (never
   borrows). Then every position gets a stop-loss order at Alpaca that sells it automatically during
   market hours, between runs: Claude's price if usable, otherwise 8% below the price. A stop closer than
   5% to the price is moved down to 5% below it (since 2026-12-07: stops about 2% below the price sold ANDG
   and HNGE the day they were bought). **A stop is never lowered**, only raised.
6. The ledger (`state/ledger.json`), `report.md` and the dashboard data are saved in the repository.

Rules enforced by code: long only, no borrowing, no shorting, changes under 3% of the portfolio
ignored (1% until 2026-12-07: at $1 + 0.1% per order a small change costs more than it can bring), a
stop-loss at least 5% below the price under every position. Lucas chose **no loss limit on the whole test and no cap
per stock**. Stopped if the API budget is reached (then positions and stops simply stay).

## Money: what it costs and how it is counted

- **Claude API:** each call's real cost is measured from the API's own token counts, plus $0.01 per
  web search. Expected about $0.60 to $1.00 per day Claude is asked (analyst cards a few cents, research about
  $0.30, three decisions about $0.30-0.60). Until 2026-12-13 it was asked every trading day (about $13 to $20 a
  month); since 2026-12-14 a week with no change costs one decision instead of five.
- **Hard ceiling:** before any call the code checks that every call of the day, each at its most
  expensive possible size, would stay inside the test budget of **$60** (`API_BUDGET_USD`, Lucas's
  choice). The budget can never be set above the $200 credit.
- **Trading fees:** Alpaca's paper account charges nothing, which is unrealistic. The report charges
  every order, stop-loss sales included, as a small European investor would pay: **$1 per order + 0.1%**,
  restated at a real size of **$1,000**. With 5-10 stocks, a $1 fee is about 0.7% per order: frequent
  trading is expensive at this size.
- **Result shown:** gain after trading fees and API cost at $1,000, next to the same $1,000 bought
  once in SPY and held. Both sides ignore dividends.

All these numbers are in [bot/config.py](bot/config.py).

## Fair comparison: simple rules that cost nothing

On the same days, prices and fees, the code also runs four portfolios that need no AI: buy and hold
QQQ (tech); 60% SPY / 40% IEF; equal weight in 8 ETFs, rebalanced monthly; and a trend rule over those
8 ETFs. If Claude cannot beat rules anyone could follow for free, it adds nothing.

## Strategy lab: fixed rules tested on past prices (since 2026-12-08)

Goal (Lucas, 2026-12-07): a set of strategies that each do well in some market condition, and an AI that
picks among them according to the conditions. Claude cannot be tested on past prices (it already knows how
those days ended), but fixed rules can. So the rules are tested here first; the AI orchestrator that will
choose among the strategies that pass is measured live, next to a rule-based switcher.

**The candidates** ([bot/strategies.py](bot/strategies.py)), each a published rule with its published
settings, nothing tuned on results, ETFs only:

| Strategy | Rule | Meant for | Source |
|---|---|---|---|
| S&P 500 trend | SPY above its 200-day average, else T-bills (BIL); monthly | uptrends | Faber 2007 |
| Nasdaq-100 trend | QQQ above its 200-day average, else T-bills (BIL); monthly | uptrends | Faber 2007, on the Nasdaq-100 (see below) |
| Dual momentum | SPY or EFA, whichever rose more over 12 months, if SPY beat T-bills; else bonds (AGG); monthly | uptrends, downtrends | Antonacci 2014 |
| Sector rotation | 3 strongest over 6 months of 9 sector ETFs, gold and long bonds, a third each; a third below its 200-day average goes to T-bills; monthly | nervous uptrends, pullbacks | Faber 2010 (gold and bonds added) |
| Short dips (RSI 2) | SPY / QQQ after a sharp 1-2 day dip in an uptrend, sold on the first close above the 5-day average | pullbacks | Connors and Alvarez 2008 |
| Defensive | Treasuries (IEF) and gold, each only above its 200-day average, else T-bills; monthly | downtrends, crises | Faber 2007 |
| S&P 500 x2 / x3 trend | SSO / UPRO while SPY is above its 200-day average, else T-bills; daily | calm uptrends | Gayed and Bilello 2016 |
| Nasdaq-100 x2 / x3 trend | QLD / TQQQ while QQQ is above its 200-day average, else T-bills; daily | calm uptrends | Gayed and Bilello 2016, on the Nasdaq-100 (see below) |

The published trend rules use the S&P 500. The Nasdaq-100 versions are tested too (Lucas asked for QLD and
TQQQ), but that index was picked in 2026, after a decade in which it led: their results may be flattered by
that choice, so they are reported next to the S&P 500 versions, never alone.

**Market conditions** ([bot/regime.py](bot/regime.py)), from SPY alone: crisis (20-day volatility above 30% a
year), downtrend (below the 200-day average), pullback (above the 200-day, below the 50-day), nervous uptrend
(above both, volatility above 15%), calm uptrend (the rest).

**Protocol, fixed before the first run** ([bot/backtest.py](bot/backtest.py)):
- Alpaca daily prices adjusted for splits and dividends, from 2016. A decision uses closes up to the day
  before and trades at that day's open. Fees: $1 per order + 0.1% + 0.05% slippage, shown at $1,000 and
  $10,000; changes under 3% of the portfolio skipped, as live.
- Design period: from the first day every rule can decide (one year after the first prices) to the end of 2021. Test period: 2022
  to the last day (the 2022 bear market, the 2023-2024 rise, the April 2025 crash). One look at it.
- The **regime switcher** holds, in each condition, the strategy that did best in that condition in the design
  period; the condition is read every Monday (first trading day of the week).
- **Gates** for Lucas's goal (highest return after costs, falls up to 50% accepted), test period at $1,000: a
  strategy is kept if its worst fall stays within 50% and its return beats both SPY's and T-bills' (BIL held),
  or beats both in a condition it is meant for (a specialist; beating SPY in a downtrend is no merit, T-bills
  do it). The switcher must beat the best kept strategy and an equal mix of them.
- Honest limits: 10 strategies were tried, and the best of 10 always looks better than its future. Four years
  of test can still be luck. The live test ignores dividends while these prices include them (on both sides
  of every comparison). Momentum stocks are not tested here: past prices of individual stocks miss every
  company delisted since, which makes such a test look far better than it was; Claude's stock picking keeps
  running live instead.

Run it: *Actions* > *strategy-backtest* > *Run workflow* (a few minutes, no cost). It writes
`docs/data/strategy_backtest.json`.

**First run (2026-12-08)**, test period 2022-01-03 to 2026-12-07 at $1,000 after fees: kept are the
Nasdaq-100 x2 trend (+73.9%, worst fall -41.7%), the Nasdaq-100 trend (+63.5%, -19.9%), defensive (a
downtrend specialist) and the S&P 500 x2 trend (a calm-uptrend specialist); SPY held made +60.9% (-24.5%).
The published S&P 500 trend rules did not beat SPY, so the two all-round winners carry the hindsight
warning above. The regime switcher over all 10 made +102.2% but fell 51.0% at worst: it fails the gate.
Full table on pull request #3.

## Strategy search: more rules without AI (since 2026-12-14)

Lucas asked for something profitable without AI where it is not needed: swing trading, leverage or machine
learning. [bot/search.py](bot/search.py) tests 3 more candidates with the lab's prices, fees, simulator and test
period, fixed on 2026-12-14 before any run:

| Candidate | Rule | Source |
|---|---|---|
| Turn of the month | SPY on the last trading day of each month and the first 3 of the next, cash on the other days | Lakonishok and Smidt 1988; McConnell and Xu 2008 |
| Turn of the month x2 | SSO (2x S&P 500) on the same days | the same, with a 2x fund |
| Machine learning x2 | each week a logistic regression on 10 price figures estimates the chance that SPY beats T-bills over the next 5 days: above 50%, SSO; else T-bills | settings fixed here; refitted each January on known weeks only |

- **No day trading:** at $1,000 with these fees, one round trip of the whole account costs about $5 (0.5%), so a
  round trip every trading day costs more than 100% a year.
- **Gate**, test period at $1,000: a worst fall within 50% and a total return above SPY's and T-bills'. The output
  also shows each month's result against Lucas's wish of +5% a month.
- **Apart from the lab:** results go to `docs/data/strategy_search.json`; the orchestrator does not change. A
  candidate that passes goes to the orchestrator only if Lucas decides so.
- **Honest limit:** 2022 to today was already the lab's test period. With round 1, 13 rules have been tried on it,
  and the best of 13 always looks better than its future.

**First run (2026-12-14):** none of the 3 passes. Turn of the month -14.3% (its 120 orders cost $282 in fees on
$1,000), turn of the month x2 -7.3%, machine learning x2 +20.3% (the same as T-bills) with a worst fall of 48.8%;
SPY held +57.4%. Table on pull request #8.

**Round 2 (fixed on 2026-12-14 before its run):** rules from top journals with few trades.

| Candidate | Rule | Source |
|---|---|---|
| Halloween | SPY from November to April, T-bills from May to October | Bouman and Jacobsen 2002 (American Economic Review); out of sample: Andrade, Chhaochharia and Fuerst 2013 (Financial Analysts Journal) |
| Halloween x2 | SSO (2x) from November to April, SPY from May to October | the same; "levering it up starting in November" |
| Volatility-managed x2 | each month, exposure = (16% / SPY's volatility over 21 days) squared, at most 2, steps of 0.25 | Moreira and Muir 2017 (Journal of Finance); doubts out of sample: Cederburg et al. 2020 (Journal of Financial Economics) |

Stricter gate for round 2, as 13 rules were already tried on the test period: a rule must also pass in the design
period (2018-2021). With round 2, 16 rules have been tried on the test period.

Run it: *Actions* > *strategy-search* > *Run workflow* (a few minutes, no cost).

## Sharpe search: a Sharpe ratio of 2 sought (since 2026-12-14)

Lucas asked on 2026-12-14 to keep looking until a rule shows a Sharpe ratio of at least 2, with funds and stocks
(no crypto). [bot/sharpe_search.py](bot/sharpe_search.py) tests new rules in rounds, each fixed before its run.
The February decision and the code that decides on the paper accounts do not change. A rule that passes goes on
paper or real money only if Lucas decides so.

**The bar** (fixed on 2026-12-14 before any run, check 6 added by Lucas after round 3; at $1,000, after all costs,
on the whole history from early 2017):

1. A Sharpe ratio of at least 2.0 (mean daily return above T-bills / its standard deviation x the square root of 252).
2. A deflated Sharpe ratio of at least 0.95 (Bailey and Lopez de Prado 2014): the result is corrected for luck,
   counting every rule and mix ever tried on past prices in this repo (19 before this search).
3. A Sharpe of at least 1.0 in each half of the days.
4. A worst fall of at most 25%.
5. Each setting moved 20% down or up keeps a Sharpe of at least 1.5 over the same days.
6. It performs well too: a yearly growth at least 5 points above the T-bills' over the same days (a Sharpe of 2
   alone can come from a fund that earns 1% a year above T-bills with 0.5% swings).

Then, before any real money, a rule that passes runs on paper for at least 3 months and its paper result must match
its back-test (same orders, fees and value within 1%). Three months cannot prove a Sharpe of 2; they catch faults.
Lucas decides each step.

No design/test split: Alpaca's prices start in 2016 and every year since 2022 was already used by 18 rules and
mixes, so no untouched years are left. The protection is the rules fixed before the run, checks 2, 3 and 5 and the
paper months. Honest limit: over about 10 years, a measured Sharpe of 2 is far above what luck gives with 26 tries,
so check 2 seldom fails a rule that passes check 1; it does not replace untouched years.

**Round 3** (fixed on 2026-12-14 before its run; monthly decisions, stocks chosen each quarter; the papers'
settings where the prices allow, but 63 and 252 days of volatility where risk parity and low volatility use 3 years,
which would push the start to 2019):

| Candidate | Rule | Source |
|---|---|---|
| GTAA 5 | SPY, EFA, IEF, DBC, VNQ, a fifth each; a fifth below its 200-day average to T-bills | Faber 2007 |
| GTAA 5, volatility target | the same 5 funds weighted by 1 / volatility, scaled to at most 10% expected yearly volatility, the rest in T-bills | Faber 2007; Harvey et al. 2018 (Journal of Portfolio Management) |
| Risk parity | SPY, TLT, GLD, DBC weighted by 1 / volatility, always invested | Asness, Frazzini and Pedersen 2012 (Financial Analysts Journal), without leverage |
| Risk parity with trend | the same, a fund below its 200-day average to T-bills | the same, with Faber's filter |
| Low-volatility stocks | the 10 least volatile of the 28 Dow Jones stocks of 31 Dec 2016 | Blitz and van Vliet 2007; Baker, Bradley and Wurgler 2011 |
| Momentum stocks with market filter | the 10 of those 28 with the best return from 12 to 1 month ago, while SPY is above its 200-day average; else T-bills | Jegadeesh and Titman 1993; Daniel and Moskowitz 2016 |
| Blend | a third each of GTAA 5 volatility target, risk parity with trend and low-volatility stocks | mix of different sources of return |

The Dow Jones list is the one known on the start day (no survivor chosen with hindsight), without DuPont and United
Technologies, whose tickers do not give one continuous price history (a small choice made knowing their fate).

**Honest limits:** about 10 years of prices (Alpaca serves from 2016), with one crash (2020) and one bear market
(2022). The US stock market's long-run Sharpe is about 0.3-0.5, and the best of the 18 rules before had 0.46 on
2022-2026. At $1,000 each order costs at least $1, so rules with many funds pay much in fees; the output also shows
$10,000. Results: `docs/data/sharpe_search_round3.json`, `..._round4.json`, ...

**Round 3 result (2017-04-03 to 2026-12-11):** none passes. Best Sharpe at $1,000: risk parity 0.51 (0.62 at
$10,000); SPY held 0.66, Nasdaq-100 trend 0.75. At $1,000, fees of $155-$511 over the period cut the Sharpe of the
many-fund rules by up to 0.44. Table on pull request #12. Lesson: at $1,000 a rule must trade little.

**Round 4** (fixed on 2026-12-14 after round 3's result and before its run): few funds, few orders.

| Candidate | Rule | Source |
|---|---|---|
| Three-fund trend | SPY, IEF, GLD, a third each; a third below its 200-day average to T-bills | Faber 2007 |
| Permanent portfolio | a quarter each in SPY, TLT, GLD and T-bills, always held | Browne 1999 |
| S&P 500 trend, volatility-managed | SPY while above its 200-day average, exposure = volatility over 252 days / over 21 days, at most 1, steps of 0.25 | Faber 2007; Moreira and Muir 2017 |
| Nasdaq-100 trend, volatility-managed | the same on QQQ (Nasdaq-100 chosen with hindsight) | the same |
| Trend mix | half the lab's Nasdaq-100 trend, half three-fund trend | Faber 2007 |

Also shown, not a rule and not counted as a try: the **hindsight ceiling**, the best Sharpe that any fixed long-only
mix of 12 funds had over the same days, chosen knowing the whole period, with no fees, rebalanced daily. A fixed
mix of these funds cannot do much better, so it shows how far a Sharpe of 2 is for fixed mixes (rules that change
their weights are not bound by it).

**Round 4 result (2017-01-04 to 2026-12-11):** none passes. Best Sharpe at $1,000: Nasdaq-100 trend,
volatility-managed, 0.91 (worst fall 20.4%); SPY held 0.68, Nasdaq-100 trend 0.80. Hindsight ceiling: 0.93 (45% QQQ,
44% gold, 11% commodities). No fixed mix of these funds comes near 2. Table on pull request #13.

**Round 5** (fixed on 2026-12-14 after round 4's result and before its run; Lucas: "Keep going"): rules that change
their weights and leave falling markets early. Momentum 13612W = (12 x 1-month + 4 x 3-month + 2 x 6-month +
12-month return) / 4, a month being 21 trading days. Settings from the author's own pages. In check 5, small counts are
also moved by 1: T=2 to 1 and 3, B=1 to 2.

| Candidate | Rule | Source |
|---|---|---|
| VAA-G4 | VOO, VEA, VWO, BND all with momentum above 0: the best 2, half each; else all in the best of SHY, IEF, LQD | Keller and Keuning 2017 |
| VAA-G12 | 12 funds (SPY IWM QQQ VGK EWJ VWO VNQ GSG GLD TLT HYG LQD), the best 2; half to the best cash fund when 2-3 funds have momentum 0 or less, all when 4 or more | the same |
| DAA-G12 | the same 12 funds; canaries VWO and BND both above 0: the best 6; one not: the best 3 and half in cash; both not: all in cash | Keller and Keuning 2018 |
| Nasdaq-100 vol-managed + gold trend | half round 4's best rule, half gold above its 200-day average (else T-bills); chosen with hindsight after round 4 | Moreira and Muir 2017; Faber 2007 |

Honest arithmetic: a Sharpe of 2 needs yearly swings of at most half the gain above T-bills, and check 6 asks a gain
of at least 5 points (for example 10% a year above T-bills with swings of 5% or less). No long-only rule tried so far
comes near that.

**Round 5 result (2017-01-04 to 2026-12-11):** none passes. Keller's three rules: Sharpe 0.08-0.11 (fees of $456-$705
at $1,000; their bond funds fell with stocks in 2022). Nasdaq-100 volatility-managed + gold trend: 0.90, worst fall
17.8%. After 35 tries, luck alone gives a best Sharpe of about 0.86. Table on pull request #14.

**Round 6** (fixed on 2026-12-14 after round 5's result and before its run; Lucas chose volatility funds and inverse
funds):

| Candidate | Rule | Source |
|---|---|---|
| S&P 500 momentum, inverse fund | SPY when its 12-month return beats T-bills', else SH (inverse S&P 500); monthly | Moskowitz, Ooi and Pedersen 2012 |
| Nasdaq-100 momentum, inverse fund | QQQ, else PSQ (inverse Nasdaq-100); Nasdaq-100 chosen with hindsight | the same |
| Short volatility, trend | SVXY while above its 200-day average, else T-bills; monthly | Carr and Wu 2009; Faber 2007 |
| Short volatility, futures curve | SVXY on days when VIXY rose less than VIXM over 10 days, else T-bills; daily | Simon and Campasano 2014 (proxy; 10 days chosen here) |

Warning written before the run: on 2018-02-05 short-volatility funds lost most of their value overnight; the
worst-fall check will most likely fail the trend rule (the curve rule may have left before). SVXY was -1x until
2018-02-27 and is -0.5x since, so an SVXY rule must also reach a Sharpe of 2, a worst fall of at most 25% and 5 points
above T-bills from 2018-03-01 on (check 7, written before the run). The curve signal is a rough proxy: it mostly
follows whether volatility futures fall.

Run it: *Actions* > *sharpe-search* > *Run workflow* (a few minutes, no cost; the latest round unless one is given).

## Strategy orchestrator: Claude picks among the kept strategies (paper account 2, since 2026-12-08)

[bot/orchestrator.py](bot/orchestrator.py), workflow `orchestrator-run`, started by the keeper one hour after
the open of each trading day (after the stock-picking run, whose news briefing it reuses at no extra cost).

- **What Claude decides:** how to split account 2 among the strategies the lab kept (weights in steps of 10%,
  the rest in cash). Each strategy then runs its own rule exactly as in the lab: the code computes what it
  holds each day, and the account trades when those holdings change and on the first trading day of each
  month, as in the lab (whole shares, sells first, no borrowing, changes under 3% skipped, no stop-loss
  orders: the rules are the exits).
- **When:** the first trading day of each week, and when the market condition changes, at most 3 times a
  week; between those days the split stays. Three independent answers, median weights, as on the stock side.
  Claude sees each strategy's rule, its lab record by market condition, its live record, the market figures,
  the economy and the day's news briefing.
- **Without a usable answer:** Claude's last split stays; before its first split, the rule switcher's choice.
  Weights must be fractions (0.3 for 30%): an answer in percent is not used.
- **Measured against, on the same prices and fees:** each kept strategy alone, SPY held, and the rule switcher
  over the same kept strategies (in each condition, the one that did best in it from 2017 to 2021). Claude
  cannot be tested on past prices, so this live comparison is the only test of its added value. Alpaca's
  paper accounts pay no dividends, so these lines leave dividends out too (the strategies still decide on
  dividend-adjusted prices, exactly as in the lab). T-bills (BIL) pay their whole yield as dividends: while a
  strategy parks in BIL, both the account and these lines show about 0% instead of about 4% a year.
- **Cost:** about $0.30-0.60 per question to Claude, 1-3 questions a week; own budget **$20**
  (`ORCH_API_BUDGET_USD`), checked at the worst case before every question. $60 + $15 + $20 stays within
  the $200 credit.
- **Safety:** it uses only paper account 2 (`DT_ALPACA_*` keys) and stops if those keys open the stock-picking
  account, or if account 2 holds any share it did not buy itself.
- **Real money:** these are US-listed ETFs (QQQ, QLD, SSO, IEF, GLD, BIL), which EU private investors usually
  cannot buy; a real version would need European (UCITS) equivalents, and the 2x funds behave differently.

## History

- 2026-12-14: Lucas lifted the freeze for strategy searches only, to look for a Sharpe ratio of 2 (see *Sharpe search*); the February rule and the decision code stay frozen.
- 2026-12-14: February real-money decision written before any result (see *February decision*); decision code frozen until 2027-02-17; watchdog alerts and the February decision tab added.
- 2026-12-14: Claude is asked on the first trading day of each week and on days when something changed, no longer
  every trading day (see *When Claude is asked*). The 9 daily decisions before (2026-11-13 to 2026-12-11) cost
  $0.58 to $1.03 each; 7 of the 9 placed no order.
- Version 1-2 (2026-11-13): Claude chose weights among 8 ETFs. Replaced the same day by version 3 at
  Lucas's request; its ledger is kept in `state/archive/etf-test-2026-11.json`.

## Setup (about 30 minutes, once)

1. **Alpaca paper account**
   - Open https://app.alpaca.markets/signup, fill in the form with your email and confirm it.
     Alpaca: "Anyone globally can create an Alpaca Paper Only Account" with just an email.
   - Log in at https://app.alpaca.markets/login.
   - Top-left corner: click the account selector and choose the **Paper Trading** account.
   - On the **Home** page, find the **API Keys** box and click **Generate** (or **Regenerate**).
   - Copy both values into a password manager or note: **API Key ID** and **Secret Key**.
     The secret is shown only once. Regenerating later cancels the old keys.
2. **Anthropic API key and spend limit**
   - Open https://platform.claude.com/settings/keys and sign in.
   - Click **Create key**, name it `paper-trading`, keep the defaults, confirm.
   - Copy the key (starts with `sk-ant-`). It is shown only once.
   - Open https://platform.claude.com/settings/spend-limits, click **Set limit** (or **Adjust
     limit**) next to *Monthly spend limit*, enter `25`, save. This caps all API use of your account.
3. **GitHub**: create a free account if you have none and a **private** repository. Upload this
   folder to it (I can do this for you once the repository exists).
4. In the repository: *Settings* > *Secrets and variables* > *Actions* > *New repository secret*,
   three times: `ANTHROPIC_API_KEY`, `ALPACA_KEY_ID`, `ALPACA_SECRET_KEY`.
5. Start it once by hand, while the US market is open (15:30-22:00 Paris time):
   *Actions* > *daily-run* > *Run workflow*. Then it runs alone every trading day.

GitHub emails you if a run fails. GitHub may pause scheduled runs in a project with no activity for
60 days; the daily commits should prevent this, and if GitHub ever emails about it, click to keep it on.

## Reading the results

Live dashboard: https://lucascverissim0.github.io/ai-paper-trading/

- **Overview:** value of $1,000 against SPY and the simple rules, fall from the peak, costs, holdings.
- **Positions & trades:** open positions with their P&L and today's move, today's value curve, every
  trade with its price, fee, realised P&L and the reason of that day's decision.
- **Performance:** return, volatility, Sharpe and Sortino ratios (against the 3-month Treasury bill
  rate), worst fall, best and worst day, beta and correlation to SPY, for the AI and every comparison;
  and, for each decision, whether it did better than keeping the previous holdings.
- **Positions** also shows each stop-loss and today's candidates with their analyst cards.
- **Decisions & news:** for each day, what changed and why per stock, the stops set, stop-losses that
  sold, the news Claude read with its sources, the economic data, the facts that drove it, and its three
  answers. Plus the latest free headlines on the stocks held.
- **Strategies tab** (the orchestrator on paper account 2): the account at $1,000 after all costs against
  the rule switcher, SPY and each kept strategy alone; today's market condition with its figures, the split
  with Claude's reason and the ETFs held; the strategy lab's table (each strategy's test result overall and
  by market condition, kept or dropped and why); and each day's question to Claude.

Decision data updates after the daily run; live positions, P&L and headlines every 15 minutes while the
US market is open and once 5 minutes after the close (a separate free workflow, `live-refresh`, started by the
keeper, that reads the account and never trades).

Or open `report.md` in the repository. The line that matters: **"the AI is AHEAD of / BEHIND
buy-and-hold by $X after all costs"**.

## Day trading side (2026-11-19 to 2026-12-07, retired)

**Paused on 2026-12-07 and retired on 2026-12-08 (Lucas's choice).** Its own test on past prices (2024 to
November 2026) loses 95% with the fees above and 28% even with a no-commission broker; before any cost it made
+45% against +53% for SPY. Its first 3 live trades all lost (-$18.89 at $1,000). Its workflow (`day-trade`)
is removed, so nothing trades on its paper account any more; that account was left with no shares. The code
([bot/daytrade.py](bot/daytrade.py), `DT_TRADING = False`) and the dashboard history stay for the record.
The text below describes how it traded.

A second, separate test on its **own paper account**: buy stocks that break out in the morning, sell
everything before the close, never hold overnight. **Claude picks, rules trade**: at 9:35 Claude reads the
morning's candidates and their headlines and says which ones may be bought, best first; fixed rules buy them
on a breakout, protect each with a stop-loss and sell everything before the close.
Code: [bot/daytrade.py](bot/daytrade.py) and [bot/dt_ai.py](bot/dt_ai.py). Settings: the `DT_` lines of
[bot/config.py](bot/config.py).

### What to expect, honestly

- **Nobody can guarantee a profit, and most day traders lose.** In Brazil, where every trade is reported,
  97% of people who day traded for more than 300 days lost money and only 1.1% earned more than the minimum
  wage (Chague, De-Losso and Giovannetti, 2019). In Taiwan, fewer than 1% of day traders were reliably
  profitable over the years studied (Barber, Lee, Liu and Odean).
- The rules used here have the best published record I found: "opening-range breakout on stocks in play"
  (Zarattini, Barbon and Aziz, 2024, a working paper, not peer-reviewed). On 2016-2023 they report about 41%
  a year after commissions, against about 15% for the S&P 500. That backtest used up to 4 times the account
  (borrowed money) and short sales; this version does neither. Independent replications are mixed: about
  1 trade in 5 wins, and some years look poor.
- **Fees decide everything at $1,000.** With your fee model ($1 + 0.1% per order), a $200 position pays about
  $2.40 to go in and out: at 2 trades a day that is about $1,200 a year, more than the $1,000 itself. So every result
  is shown twice: with your fees, and with a no-commission broker (0.05% per order for the spread and
  slippage). If day trading ever went real, the broker's costs would matter more than the rules.
- Fixed rules **can** be tested fairly on the past (nothing in them knows what happened next); Claude cannot
  (it already knows how those days ended). So the test on past prices replays the rules alone since January
  2024, after the paper's own data, and is on the dashboard. Its main flaw: it only sees shares listed today
  (companies delisted since are missing), which flatters it.
- What Claude adds is measured live instead: every day at the close the same rules are replayed on all the
  morning's candidates, as if Claude had said yes to each, on that day's minute prices. The dashboard shows
  that "without Claude" line next to the real one, after the same fees and with Claude's cost counted.
- Claude's cost: one call a day (Claude Opus, quick setting), a few cents; capped at $15 in total for day
  trading (`DT_API_BUDGET_USD`), apart from the stock side's $60. Past the cap, the rules alone choose.

### The rules

1. Before the open: every tradable US share (the same exchanges as above, leveraged funds left out) that
   traded at least 1M shares a day and moved at least $0.50 a day on average over the last 14 trading days.
2. At 9:35 New York time: the **stocks in play** are the 20 whose first 5 minutes traded the most volume
   compared with their own usual first 5 minutes (at least 100% of it), opening at $5 or more.
3. Only those that **rose** in their first 5 minutes are candidates (long only).
4. **Claude** reads each candidate's figures (gap, first 5 minutes, volume, daily range) and its headlines
   from the last 3 days, plus how SPY opened. It turns down those without a strong, fresh, company-specific
   catalyst (no news, sympathy moves, share offerings, pending takeovers, tiny speculative names) and scores
   the rest. It cannot change anything else. No answer within 90 seconds, or a bad one: the rules alone
   choose that day (noted on the dashboard).
5. An approved candidate is bought, at market, as soon as its price goes above the high of those 5 minutes,
   Claude's best scores first. A breakout already more than 10% of its daily range above that high when first
   seen is skipped, not chased.
6. At most 5 purchases a day, each a fifth of the account, never borrowing. No new purchase after 12:00.
7. Each purchase carries a **stop-loss 10% of the stock's daily average range (ATR) below the entry**, held by
   Alpaca itself (an OTO order), so it works even between runs.
8. **Everything is sold at 15:50**, 10 minutes before the close (12:50 on half days).
9. Safety by code: it refuses keys that open the stock-picking account, refuses to start on an account that
   already holds shares, never buys the same stock twice a day, and sells at the next open anything a missed
   closing run left overnight (shown on the dashboard).

### The timer (until 2026-12-07)

A free outside timer, **cron-job.org**, was meant to start the `day-trade` workflow on weekdays at 8:20, 8:50,
9:20, 9:50, 14:20 and 14:50 New York time. GitHub's run history shows it never started one (every start was
made by GitHub itself). The keeper replaces it (see *How it works*). A run prepared and waited for 9:35,
watched for breakouts until 12:00, then waited for 15:50 and sold; before GitHub's 6-hour limit it queued the
next run itself.

### Setup (as it was done; steps 3 and 4 are now an optional spare for the keeper)

1. **A second Alpaca paper account.** Log in at https://app.alpaca.markets, click the account number at
   the top left, choose **Open New Paper Account**. Keep the starting balance at $100,000 (at least $25,000:
   under that, Alpaca blocks frequent day trades, like US rules do). With that new account selected, on the
   **Home** page click **Generate** in the **API Keys** box and copy both keys. Never use the first
   account's keys here.
2. **Two GitHub secrets.** Repository *Settings* > *Secrets and variables* > *Actions* > *New repository
   secret*: `DT_ALPACA_KEY_ID` and `DT_ALPACA_SECRET_KEY`. Claude uses the `ANTHROPIC_API_KEY` secret the
   stock side already has.
3. **A GitHub token for the timer.** Open https://github.com/settings/personal-access-tokens/new. Name:
   `keeper timer`. Expiration: the longest offered. Repository access: *Only select repositories* >
   `ai-paper-trading`. Permissions > Repository permissions > **Actions: Read and write** (nothing else).
   Generate and copy it.
4. **The timer.** Create a free account at https://console.cron-job.org/signup and confirm the email. Then
   *Create cronjob*:
   - URL: `https://api.github.com/repos/lucascverissim0/ai-paper-trading/actions/workflows/keeper.yml/dispatches`
   - Schedule: custom, crontab `20 9 * * 1-5`, time zone **America/New_York** (restarts the keeper chain
     before the open if it ever broke; when a keeper is running, the start waits in line and is dropped).
   - Advanced: request method **POST**; request body `{"ref":"main"}`; three headers:
     `Accept: application/vnd.github+json`, `Authorization: Bearer <the token>`,
     `X-GitHub-Api-Version: 2022-11-28`.
   - Save, then *Test run*: the answer should be **204**, and a `keeper` run appears under *Actions*.
   The token can only start or stop this repository's workflows; it cannot change the code or read secrets.

### Reading the results

The dashboard's **Day trading** section: value after your fees (and Claude's cost) and after a no-commission
broker's costs, against the same rules without Claude and SPY bought and held; Claude's answer for each
candidate; today's stocks in play, what was bought and why, open positions with their
stop-loss; every round trip with its result in R (1 R = the distance to the stop-loss); risk figures; and
the test on past prices with its results year by year. The strip at the top adds both tests together.

## February decision: real money or not (rule written 2026-12-14, before any result)

Lucas wants to trade real money from February 2027: **about 1,000 EUR at Trade Republic**. No method can
promise a profit, and a few months of results can be luck. What this test can show by February: the method
ran every trading day, its costs stayed in budget, it can be copied at Lucas's broker and size, and it
passes a rule written before the results were known. Nothing below may be changed before the decision day.

**Candidates** (Lucas's choice): the **AI stock picker** (paper account 1, since 2026-11-13) and the
**Nasdaq-100 trend rule** (QQQ while it closes above its 200-day average, else T-bills; checked monthly),
followed live as one of the orchestrator's comparison lines on paper account 2 since 2026-12-08. The trend
rule's long record: 2017-2021 +185% (worst fall 28.6%), 2022-2026 +63.5% (worst fall 19.9%) against SPY
+60.9% (24.5%); it lost money in 2022 and 2026, and the Nasdaq-100 was chosen with hindsight (the published
S&P 500 version made only +11.5% in 2022-2026).

**Decision day: Wednesday 2027-02-17**, after that day's runs (3 full months of the stock picker). Counted
trading days run from 2026-12-15 to 2027-02-17 (US market closed 2026-12-25, 2027-01-01, 2027-01-18,
2027-02-15). A candidate passes only if all five checks pass:

1. **On time:** every counted trading day has a decision saved before 17:00 UTC, noon in New York, after the
   keeper's second tries (0 missed days).
2. **Budget lasts:** the Claude API spend, projected to the decision day, stays within its budget.
3. **Result:** ahead of SPY after all costs, and a smaller worst fall than SPY's (the rule written here
   before; dividends left out on both sides).
4. **Real size:** check 3 holds at 1,000 EUR with 1 EUR an order (the same share as the modelled $1 on
   $1,000), and whole shares buy at least 90% of every target amount, unless Lucas confirmed that the
   broker sells fractions of that share.
5. **Buyable:** Lucas confirmed in the broker's app that every share or fund the candidate needs is listed.

**Outcome:** both pass: the 1,000 EUR goes to the trend rule, and the stock picker stays on paper and is
judged again on 2027-05-13 (splitting 1,000 EUR would double the weight of the fees). One passes: it gets
the 1,000 EUR. Neither: no real money in February. The decision is taken once, at the first check 45
minutes after 17:00 UTC on the decision day, and kept: later data never changes it.

**At Trade Republic:** EU private investors usually cannot buy US-listed funds (QQQ, BIL). The trend rule
keeps its signal on QQQ prices and holds the **Xtrackers Nasdaq 100 UCITS ETF 1C (IE00BMFKG444)**, about
60.75 EUR a share on 2026-10-27; in a downtrend the money waits as **cash** at the broker (no order, no
currency risk) instead of US T-bills. US shares of the stock picker are usually listed; Trade Republic
sells fractions of selected shares and funds only. Lucas's answers (listed, fractions) go in
[state/real_money.json](state/real_money.json); until then checks 4 and 5 show what is not confirmed.

**Real phase rules:** Lucas places the orders himself; this code cannot trade real money, and I will not
convert it to do so. On day 1 he buys what the dashboard's *Real orders* list holds. He stops and reviews if
the real account falls more than 30% from its peak (above the trend rule's worst fall in 10 years, 28.6%).
Tax rules depend on his country: he checks them himself.

**Freeze until the decision day:** no change to how the stock picker or the orchestrator decide, and no
more strategy searches (each change would restart the clock; each new search on the same years makes a
lucky pass likelier). On 2026-12-14 Lucas lifted the freeze for strategy searches only (see *Sharpe
search*): a rule found there does not join the February decision. Only fixes of faults that stop a run, each logged in *History* with its date. Git tag
`frozen-2026-12-15` marks the decision code.

**How it is watched** (bot/gate.py, bot/watchdog.py, workflow `watchdog`, every 2 hours on GitHub's own
timer, apart from the keeper chain): the checks are written to `docs/data/gate.json` and shown on the
dashboard's **February decision** tab. A GitHub issue (GitHub e-mails Lucas) opens when a counted day has
no decision on time, and closes when the next day is fine. Each day with orders gets an *Orders to place*
issue at real size, labelled `rehearsal` until the decision day, so the manual routine is practised from
December; after it, only the winner's orders are listed (none if neither passed). Each day is checked 45
minutes after its deadline, so a run has time to save its ledger. Each daily run now saves the time of its decision (`decided_at`), and each orchestrator day
saves every kept strategy's own holdings (`strategy_targets`), so the trend rule's signal is on record.

## Run the offline tests

```bash
python3 -m unittest tests.test_bot
python3 -m unittest tests.test_daytrade
python3 -m unittest tests.test_keeper
python3 -m unittest tests.test_strategies
python3 -m unittest tests.test_orchestrator
python3 -m unittest tests.test_search
python3 -m unittest tests.test_gate
python3 -m unittest tests.test_watchdog
python3 -m unittest tests.test_sharpe_search
```
