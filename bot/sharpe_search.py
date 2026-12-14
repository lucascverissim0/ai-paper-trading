"""Sharpe search (since 2026-12-14): rules sought for a Sharpe ratio of at least 2, after all costs.

Lucas (2026-12-14): "I want to look and keep looking and doing research until you find at least a sharpe of 2", with
funds and stocks (no crypto). This ends the freeze of 2026-12-14 for strategy searches only: the February decision
(README) and the code that decides on the two paper accounts do not change. Results go to
docs/data/sharpe_search_round<N>.json; no rule goes on paper or real money unless Lucas decides so.

The bar, fixed on 2026-12-14 before any run (check 6 added by Lucas on 2026-12-14 after round 3, before round 4). A
rule passes only if all 6 checks hold, at $1,000, after all costs (a rule on a fund that changed, such as SVXY,
must also pass check 7, written in its round's text):
1. A Sharpe ratio of at least 2.0 over the whole history (the lab's Sharpe: the mean daily return above T-bills
   divided by its standard deviation, times the square root of 252).
2. A deflated Sharpe ratio of at least 0.95 (Bailey and Lopez de Prado, "The Deflated Sharpe Ratio", Journal of
   Portfolio Management, 2014): the chance that the true Sharpe is above what the best of N rules with no skill would
   show by luck. N counts every rule and mix ever tried in this repo: TRIALS_BEFORE plus this search's. The spread
   of Sharpe ratios that luck draws from is that of this round's candidates (earlier rules were run on other days),
   never less than the spread that pure noise gives over these days.
3. A Sharpe of at least 1.0 in each half of the days (not one lucky stretch).
4. A worst fall of at most 25%.
5. Neighbours: each numeric setting at 0.8 and at 1.2 times its value (one setting at a time) keeps a Sharpe of at
   least 1.5 over the same days (a rule that works only with its exact settings is luck). Checked only for a rule
   that passes all the other checks.
6. It must perform well too (Lucas): a yearly growth after all costs at least 5 points above the T-bills' over the
   same days (a Sharpe of 2 alone can come from a fund that earns 1% a year above T-bills with 0.5% swings).
After that, before any real money: a rule that passes runs on paper from the day it passes, for at least 3 months, and
its paper result must match its back-test (same orders, fees and value within 1%). Three months cannot prove a Sharpe
of 2; they catch faults and a back-test that cannot be copied in real trading. Lucas decides each step.

Why the whole history and no design/test split: Alpaca's prices start in 2016, and every year since 2022 was already
used to test 18 rules and mixes before this search, so no untouched years are left. The protection is: rules fixed
before any run from published papers, the deflated Sharpe (check 2), the two halves (check 3), the neighbours
(check 5) and the paper months. Honest limit of check 2: over about 10 years, a measured Sharpe of 2 is far above
what luck gives with 26 tries, so check 2 seldom fails a rule that passes check 1; it does not replace untouched years.

Round 3, fixed on 2026-12-14 before any run (rounds 1-2 are bot/search.py). Settings are the papers' where the
prices allow; risk parity and low volatility use 63 and 252 days where the papers use 3 years, because 3 years of
history would push the start from 2017 to 2019. All decide on the first trading day of
each month from closes before that day, as the lab's rules do; the stock rules choose their stocks on the first
trading day of each quarter (January, April, July, October).
- GTAA 5: US stocks (SPY), foreign stocks (EFA), US 7-10 year Treasuries (IEF), commodities (DBC) and real estate
  (VNQ), a fifth each; a fifth whose fund is below its 200-day average goes to T-bills (BIL). Faber, "A Quantitative
  Approach to Tactical Asset Allocation" (Journal of Wealth Management, 2007).
- GTAA 5, volatility target: the same 5 funds weighted by the inverse of their volatility over 63 days, a fund below
  its 200-day average to T-bills, then the funds' part scaled down so that its expected volatility (from the last 63
  days, correlations included) is at most 10% a year; the rest in T-bills. Harvey, Hoyle, Korgaonkar, Rattray,
  Sargaison and Van Hemert, "The Impact of Volatility Targeting" (Journal of Portfolio Management, 2018).
- Risk parity: US stocks (SPY), US 20+ year Treasuries (TLT), gold (GLD) and commodities (DBC), weighted by the inverse
  of their volatility over 63 days, always invested. Asness, Frazzini and Pedersen, "Leverage Aversion and Risk
  Parity" (Financial Analysts Journal, 2012), without their leverage.
- Risk parity with trend: the same, a fund below its 200-day average to T-bills (Faber's filter).
- Low-volatility stocks: the 10 least volatile (252 days) of the 28 Dow Jones stocks of 31 December 2016, a tenth
  each. Blitz and van Vliet, "The Volatility Effect" (Journal of Portfolio Management, 2007); Baker, Bradley and
  Wurgler, "Benchmarks as Limits to Arbitrage" (Financial Analysts Journal, 2011).
- Momentum stocks with market filter: the 10 of those 28 with the best return from 12 months to 1 month ago, a tenth
  each, while SPY is above its 200-day average (checked monthly), else T-bills. Jegadeesh and Titman, "Returns to
  Buying Winners and Selling Losers" (Journal of Finance, 1993); the market filter after Daniel and Moskowitz,
  "Momentum Crashes" (Journal of Financial Economics, 2016): momentum crashes come after market falls.
- Blend: a third each of GTAA 5 volatility target, risk parity with trend and low-volatility stocks. Three different
  sources of return: the Sharpe of a mix rises when its parts do not move together.

The stocks are the Dow Jones Industrial Average on 31 December 2016 (known on the start day: no survivor chosen with
hindsight), without DuPont (DD) and United Technologies (UTX): both changed into other companies (DowDuPont in 2017,
Raytheon Technologies in 2020) and their tickers do not give one continuous price history. Leaving them out is a small
choice made knowing what happened to them.

Round 3 result (run of 2026-12-14, 2017-04-03 to 2026-12-11): none passed. Best Sharpe at $1,000: risk parity 0.51;
SPY held 0.66, Nasdaq-100 trend 0.75. Fees at $1,000 cut the many-fund rules by up to 0.44 (blend 0.13, 0.57 at
$10,000). Lesson: at $1,000 a rule must trade little.

Round 4, fixed on 2026-12-14 after round 3's result and before any round-4 run: few funds, few orders.
- Three-fund trend: US stocks (SPY), US 7-10 year Treasuries (IEF) and gold (GLD), a third each; a third whose fund
  is below its 200-day average goes to T-bills. Faber (2007)'s filter on the three main kinds of asset.
- Permanent portfolio: a quarter each in US stocks (SPY), US 20+ year Treasuries (TLT), gold (GLD) and T-bills (BIL),
  always held. Browne, "Fail-Safe Investing" (1999).
- S&P 500 trend, volatility-managed: SPY while it is above its 200-day average, at an exposure of (its volatility over
  the last 252 days / its volatility over the last 21 days), at most 1, rounded down to a step of 0.25; the rest and
  the days below the average in T-bills. Faber (2007); Moreira and Muir, "Volatility-Managed Portfolios" (Journal of
  Finance, 2017), with the last year's volatility as the normal level.
- Nasdaq-100 trend, volatility-managed: the same on QQQ (the Nasdaq-100 was chosen in 2026, with hindsight).
- Trend mix: half the lab's Nasdaq-100 trend (QQQ above its 200-day average, else T-bills), half three-fund trend.
Also shown, not a rule and not counted as a try: the hindsight ceiling, the best Sharpe that any fixed long-only mix of
12 funds (SPY, QQQ, IWM, EFA, EEM, IEF, TLT, AGG, LQD, GLD, DBC, VNQ) had over the same days, chosen knowing the
whole history, with no fees and rebalanced every day. No fixed mix of these funds rebalanced daily can beat it, and a
fixed mix rebalanced less often lands close to it, so it shows how far a Sharpe of 2 is for fixed mixes. Rules that
change their weights are not bound by it.

Round 4 result (run of 2026-12-14, 2017-01-04 to 2026-12-11): none passed. Best Sharpe at $1,000: Nasdaq-100 trend,
volatility-managed, 0.91 (worst fall 20.4%); SPY held 0.68, Nasdaq-100 trend 0.80. Hindsight ceiling 0.93 (45% QQQ,
44% GLD, 11% DBC). Lesson: no fixed mix of these funds comes near 2; only a rule that changes its weights can.

Round 5, fixed on 2026-12-14 after round 4's result and before any round-5 run (Lucas: "Keep going"): rules that
change their weights, built to leave falling markets early. Momentum is 13612W = (12 r1 + 4 r3 + 2 r6 + r12) / 4,
where rN is the return over the last N months of 21 trading days (the setting month_days). Settings as the author
gives them on his own pages (indexswingtrader.blogspot.com, 2017-07 and 2018-07), one decision a month.
- VAA-G4: risky VOO, VEA, VWO, BND; cash SHY, IEF, LQD; top T=2, breadth B=1. b = the risky funds whose momentum is
  0 or less; cash share = (1/T) x floor(b T / B), at most 1, in the best cash fund by momentum; the rest equally in the
  best T - floor(b T / B) risky funds by momentum. Keller and Keuning, "Breadth Momentum and Vigilant Asset
  Allocation (VAA)" (SSRN 3002624, 2017); the author names T=2/B=1 the best risk-adjusted for G4.
- VAA-G12: the same rule on SPY, IWM, QQQ, VGK, EWJ, VWO, VNQ, GSG, GLD, TLT, HYG, LQD with T=2, B=4 (the first of
  the author's settings for G12).
- DAA-G12: the same 12 risky funds and cash funds; canaries VWO and BND. b = the canaries with momentum 0 or less;
  cash share = (1/T) x floor(b T / 2) in the best cash fund, the rest equally in the best risky funds, T=6: no bad
  canary, the best 6, a sixth each; one, the best 3 and half in cash; two, all in cash. Keller and Keuning, "Breadth Momentum and the Canary Universe: Defensive Asset
  Allocation (DAA)" (SSRN 3212862, 2018).
- Nasdaq-100 volatility-managed and gold trend: half round 4's Nasdaq-100 trend, volatility-managed (same settings),
  half gold (GLD while above its 200-day average, else T-bills). Chosen after round 4 with hindsight: the ceiling's
  best fixed mix was mostly QQQ and gold. Its result is the least trustworthy of the round.
Months are 21 trading days, not calendar month ends (a small difference from the papers' month-end returns).
Neighbours of whole-number settings (T, B): a 20% move that rounds back to the same number moves it by 1 instead, down
(never below 1) and up, so T=2 and B=1 are also checked at T=1, T=3 and B=2 (decided before the run, after review).
Honest arithmetic: a Sharpe of 2 needs yearly swings of at most half the yearly gain above T-bills; with check 6 that
gain is at least 5 points (for example 10% a year above T-bills with swings of 5% or less). No long-only rule tried
so far has swings that low with such a gain.

Round 5 result (run of 2026-12-14, 2017-01-04 to 2026-12-11): none passed. Keller's rules 0.08-0.11 (they change
funds almost every month: $456-$705 of fees at $1,000; their bond funds fell with stocks in 2022). Nasdaq-100
volatility-managed + gold trend 0.90 (halves 1.04 and 0.77, worst fall 17.8%). The luck Sharpe after 35 tries: 0.86.

Round 6, fixed on 2026-12-14 after round 5's result and before any round-6 run (Lucas chose this round: volatility
funds and inverse funds). Both are kinds of return not yet tried: a fund that gains in falling markets, and a fund
paid for selling insurance against market swings.
- Time-series momentum with an inverse fund: SPY when its return over the last 12 months (252 days) is above T-bills'
  (BIL's), else SH (a fund that moves the opposite way to the S&P 500 each day). Monthly. Moskowitz, Ooi and Pedersen,
  "Time Series Momentum" (Journal of Financial Economics, 2012): long when the past year beat cash, short when not.
- The same on the Nasdaq-100: QQQ, else PSQ (the Nasdaq-100 was chosen in 2026, with hindsight).
- Short volatility with trend: SVXY (a fund that gains when expected stock market swings fall; -1x short-term VIX
  futures until February 2018, -0.5x since) while it is above its 200-day average, else T-bills. Monthly. The
  volatility risk premium: Carr and Wu, "Variance Risk Premiums" (Review of Financial Studies, 2009); Faber's filter.
- Short volatility on the futures curve: SVXY on days when VIXY (short-term VIX futures) rose less than VIXM
  (mid-term VIX futures) over the last 10 trading days, else T-bills; decided every day. A rough proxy: VIXY moves
  about twice as much as VIXM, so the signal mostly says whether volatility futures are falling, not exactly whether
  the curve slopes up. After Simon and Campasano, "The VIX Futures Basis: Evidence and Trading Strategies" (Journal
  of Derivatives, 2014), who trade the futures basis itself (with a stock-futures hedge, and long in backwardation);
  the 10 days are a setting chosen here, not from the paper.
Warning written before the run: on 2018-02-05 short-volatility funds lost most of their value overnight. The trend
rule was most likely in SVXY that day, so check 4 (worst fall at most 25%) will most likely fail it; the curve rule
may have left before (volatility futures rose in the days before). They are tried because Lucas asked for them.
Extra check for the two SVXY rules (check 7, written before the run): SVXY was -1x until 2018-02-27 and is -0.5x since,
so a rule must also pass checks 1, 4 and 6 from 2018-03-01 on, the fund as it is today. The 0.05% slippage at the open
may be too low for a daily switch of SVXY.

Honest limits: this is about 10 years of prices (Alpaca serves from 2016), with one big crash (2020) and one bear
market (2022). A Sharpe of 2 means a yearly return 2 times its yearly swings: the US stock market's long-run Sharpe is
about 0.3-0.5. At $1,000, each order costs at least $1, so rules with many funds pay much in fees; the output shows
$10,000 too.

Run with:  python -m bot.sharpe_search   (GitHub workflow sharpe-search; the latest round, or SHARPE_ROUND=3)
A replay of an earlier round uses today's bar, today's data and today's code, and overwrites that round's file.
"""
from __future__ import annotations

import json
import math
import os
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist
from typing import Callable

from . import accounting, backtest, config
from .backtest import CAPITALS, Table
from .strategies import (BENCHMARKS, CASH_ETF, STRATEGIES, History, Strategy, Targets, above_trend, realized_vol,
                         ret)

OUTPUT_DIR = "docs/data"

# --- the bar (fixed on 2026-12-14 before any run) ---------------------------------------------------------
MIN_SHARPE = 2.0
MIN_DEFLATED = 0.95
MIN_HALF_SHARPE = 1.0
MAX_FALL = 0.25
MIN_NEIGHBOUR_SHARPE = 1.5
NEIGHBOUR_FACTORS = (0.8, 1.2)
MIN_EXCESS_GROWTH = 0.05   # Lucas, 2026-12-14 after round 3: yearly growth at least 5 points above T-bills
# Rules and mixes tried on past prices before this search: the lab's 10 rules, its regime switcher and its equal mix
# (bot/backtest.py), the 6 rules of search rounds 1-2 (bot/search.py) and the retired day-trading rule (bot/dt_backtest.py).
TRIALS_BEFORE = 19
EULER_GAMMA = 0.5772156649015329

# --- round 3 ------------------------------------------------------------------------------------------------
GTAA = ("SPY", "EFA", "IEF", "DBC", "VNQ")
PARITY = ("SPY", "TLT", "GLD", "DBC")
DOW_2016 = ("MMM", "AXP", "AAPL", "BA", "CAT", "CVX", "CSCO", "KO", "XOM", "GE", "GS", "HD", "IBM", "INTC", "JNJ",
            "JPM", "MCD", "MRK", "MSFT", "NKE", "PFE", "PG", "TRV", "UNH", "VZ", "V", "WMT", "DIS")
QUARTER_MONTHS = (1, 4, 7, 10)
REFERENCES = ("spy_hold", "qqq_hold", "bills_hold", "nasdaq_trend")
THREE = ("SPY", "IEF", "GLD")
CEILING_FUNDS = ("SPY", "QQQ", "IWM", "EFA", "EEM", "IEF", "TLT", "AGG", "LQD", "GLD", "DBC", "VNQ")
VAA_G4 = ("VOO", "VEA", "VWO", "BND")
KELLER_G12 = ("SPY", "IWM", "QQQ", "VGK", "EWJ", "VWO", "VNQ", "GSG", "GLD", "TLT", "HYG", "LQD")
KELLER_CASH = ("SHY", "IEF", "LQD")
DAA_CANARY = ("VWO", "BND")
SHORT_VOL, VIX_SHORT, VIX_MID = "SVXY", "VIXY", "VIXM"


# --- building blocks ----------------------------------------------------------------------------------------
def daily_rets(closes: list[float], n: int) -> list[float] | None:
    """The last n daily returns; None when the history is too short."""
    if len(closes) < n + 1:
        return None
    rows = closes[-(n + 1):]
    return [b / a - 1 for a, b in zip(rows, rows[1:]) if a > 0]


def inverse_vol(rets: dict[str, list[float]]) -> dict[str, float] | None:
    """Weights proportional to 1 / volatility, summing to 1; None if a volatility is zero."""
    inv = {}
    for s, r in rets.items():
        sd = statistics.stdev(r) if len(r) >= 2 else 0.0
        if sd <= 0:
            return None
        inv[s] = 1.0 / sd
    total = sum(inv.values())
    return {s: v / total for s, v in inv.items()}


def portfolio_vol(weights: dict[str, float], rets: dict[str, list[float]]) -> float:
    """Yearly volatility of the weighted funds from their daily returns (covariances included)."""
    keys = [s for s in weights if weights[s] > 0]
    if not keys:
        return 0.0
    n = min(len(rets[s]) for s in keys)
    if n < 2:
        return 0.0
    rows = {s: rets[s][-n:] for s in keys}
    means = {s: sum(rows[s]) / n for s in keys}
    var = 0.0
    for a in keys:
        for b in keys:
            cov = sum((x - means[a]) * (y - means[b]) for x, y in zip(rows[a], rows[b])) / (n - 1)
            var += weights[a] * weights[b] * cov
    return math.sqrt(max(var, 0.0) * 252)


def tidy(weights: dict[str, float]) -> Targets:
    """Weights rounded to 4 decimals, zeros dropped."""
    return {s: round(w, 4) for s, w in sorted(weights.items()) if round(w, 4) > 0}


def quarter_start(dates: list[str], i: int) -> int:
    """Index of the first trading day of the quarter of day i (or 0 when the data starts later)."""
    j = i
    while j > 0 and not (int(dates[j][5:7]) in QUARTER_MONTHS and backtest.month_start(dates, j)):
        j -= 1
    return j


# --- the rules (factories: settings in, decision function out) ----------------------------------------------
def _trend_slots(hist: History, funds: tuple, trend_days: int) -> Targets | None:
    """An equal slot per fund; a slot whose fund is below its trend_days average goes to T-bills."""
    out: Targets = {}
    for s in funds:
        up = above_trend(hist.closes(s), trend_days)
        if up is None:
            return None
        key = s if up else CASH_ETF
        out[key] = out.get(key, 0.0) + 1.0 / len(funds)
    return out


def _tidy_or_none(t: Targets | None) -> Targets | None:
    return None if t is None else tidy(t)


def gtaa(p: dict) -> Callable[[History], Targets | None]:
    return lambda hist: _tidy_or_none(_trend_slots(hist, GTAA, p["trend_days"]))


def trend3(p: dict) -> Callable[[History], Targets | None]:
    return lambda hist: _tidy_or_none(_trend_slots(hist, THREE, p["trend_days"]))


def permanent(p: dict) -> Callable[[History], Targets | None]:
    """`stocks` in SPY, the rest in equal parts of TLT, GLD and T-bills (Browne: a quarter each)."""
    rest = (1.0 - p["stocks"]) / 3
    return lambda hist: tidy({"SPY": p["stocks"], "TLT": rest, "GLD": rest, CASH_ETF: rest})


def vol_managed_trend(fund: str) -> Callable[[dict], Callable[[History], Targets | None]]:
    def factory(p: dict) -> Callable[[History], Targets | None]:
        def decide(hist: History) -> Targets | None:
            closes = hist.closes(fund)
            up = above_trend(closes, p["trend_days"])
            short, normal = realized_vol(closes, p["vol_short"]), realized_vol(closes, p["vol_long"])
            if up is None or short is None or normal is None:
                return None
            if not up:
                return {CASH_ETF: 1.0}
            exposure = 1.0 if short <= 0 else min(1.0, normal / short)
            if exposure < 1.0:  # rounded down to the step; fully invested stays fully invested
                exposure = math.floor(exposure / p["step"] + 1e-9) * p["step"]
            return tidy({fund: exposure, CASH_ETF: 1.0 - exposure})
        return decide
    return factory


def momentum_13612w(closes: list[float], month_days: int) -> float | None:
    """Keller's 13612W: (12 r1 + 4 r3 + 2 r6 + r12) / 4, rN the return over the last N months of month_days days."""
    rs = [ret(closes, n * month_days) for n in (1, 3, 6, 12)]
    if any(r is None for r in rs):
        return None
    return (12 * rs[0] + 4 * rs[1] + 2 * rs[2] + rs[3]) / 4


def _momenta(hist: History, funds: tuple, month_days: int) -> dict[str, float] | None:
    out = {}
    for s in funds:
        m = momentum_13612w(hist.closes(s), month_days)
        if m is None:
            return None
        out[s] = m
    return out


def _ranked(momenta: dict[str, float], funds: tuple) -> list[str]:
    """Best momentum first; a tie keeps the order of `funds`."""
    return sorted(funds, key=lambda s: (-momenta[s], funds.index(s)))


def _add(out: Targets, symbol: str, weight: float) -> None:
    if weight > 0:
        out[symbol] = out.get(symbol, 0.0) + weight


def vaa(risky: tuple, cash: tuple) -> Callable[[dict], Callable[[History], Targets | None]]:
    def factory(p: dict) -> Callable[[History], Targets | None]:
        def decide(hist: History) -> Targets | None:
            rm, cm = _momenta(hist, risky, p["month_days"]), _momenta(hist, cash, p["month_days"])
            if rm is None or cm is None:
                return None
            top, breadth = p["top"], p["breadth"]
            bad = sum(1 for s in risky if rm[s] <= 0)
            cash_slots = min(top, (bad * top) // breadth)  # cash share = cash_slots / top
            out: Targets = {}
            for s in _ranked(rm, risky)[:top - cash_slots]:
                _add(out, s, 1.0 / top)
            _add(out, _ranked(cm, cash)[0], cash_slots / top)
            return tidy(out)
        return decide
    return factory


def daa(risky: tuple, cash: tuple, canary: tuple) -> Callable[[dict], Callable[[History], Targets | None]]:
    def factory(p: dict) -> Callable[[History], Targets | None]:
        def decide(hist: History) -> Targets | None:
            md = p["month_days"]
            rm, cm, km = _momenta(hist, risky, md), _momenta(hist, cash, md), _momenta(hist, canary, md)
            if rm is None or cm is None or km is None:
                return None
            top = p["top"]
            bad = sum(1 for s in canary if km[s] <= 0)
            cash_slots = min(top, (bad * top) // len(canary))  # Keller's floor(b T / B), with B = the 2 canaries
            out: Targets = {}
            for s in _ranked(rm, risky)[:top - cash_slots]:
                _add(out, s, 1.0 / top)
            _add(out, _ranked(cm, cash)[0], cash_slots / top)
            return tidy(out)
        return decide
    return factory


def tsmom_inverse(fund: str, inverse: str) -> Callable[[dict], Callable[[History], Targets | None]]:
    def factory(p: dict) -> Callable[[History], Targets | None]:
        def decide(hist: History) -> Targets | None:
            r, cash = ret(hist.closes(fund), p["lookback"]), ret(hist.closes(CASH_ETF), p["lookback"])
            if r is None or cash is None:
                return None
            return {fund: 1.0} if r > cash else {inverse: 1.0}
        return decide
    return factory


def short_vol_trend(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        up = above_trend(hist.closes(SHORT_VOL), p["trend_days"])
        if up is None:
            return None
        return {SHORT_VOL: 1.0} if up else {CASH_ETF: 1.0}
    return decide


def short_vol_curve(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        near, mid = ret(hist.closes(VIX_SHORT), p["days"]), ret(hist.closes(VIX_MID), p["days"])
        if near is None or mid is None or not hist.closes(SHORT_VOL):
            return None
        return {SHORT_VOL: 1.0} if near < mid else {CASH_ETF: 1.0}
    return decide


def _sub(p: dict, prefix: str) -> dict:
    return {k[len(prefix) + 1:]: v for k, v in p.items() if k.startswith(prefix + ".")}


def nasdaq_vm_gold(p: dict) -> Callable[[History], Targets | None]:
    nasdaq = vol_managed_trend("QQQ")(_sub(p, "nasdaq"))
    gold = _sub(p, "gold")

    def decide(hist: History) -> Targets | None:
        a = nasdaq(hist)
        b = _trend_slots(hist, ("GLD",), gold["trend_days"])
        if a is None or b is None:
            return None
        out: Targets = {}
        for part in (a, b):
            for s, w in part.items():
                _add(out, s, w / 2)
        return tidy(out)
    return decide


def trend_mix(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        a = _trend_slots(hist, ("QQQ",), p["nasdaq.trend_days"])
        b = _trend_slots(hist, THREE, p["three.trend_days"])
        if a is None or b is None:
            return None
        out: Targets = {}
        for t in (a, b):
            for s, w in t.items():
                out[s] = out.get(s, 0.0) + w / 2
        return tidy(out)
    return decide


def _parity_weights(hist: History, funds: tuple, vol_days: int, trend_days: int | None) -> Targets | None:
    """Inverse-volatility weights over `funds`; with trend_days, a fund below its average goes to T-bills."""
    rets = {}
    for s in funds:
        r = daily_rets(hist.closes(s), vol_days)
        if r is None:
            return None
        rets[s] = r
    w = inverse_vol(rets)
    if w is None:
        return None
    if trend_days is None:
        return w
    out: Targets = {}
    for s in funds:
        up = above_trend(hist.closes(s), trend_days)
        if up is None:
            return None
        key = s if up else CASH_ETF
        out[key] = out.get(key, 0.0) + w[s]
    return out


def gtaa_vol_target(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        w = _parity_weights(hist, GTAA, p["vol_days"], p["trend_days"])
        if w is None:
            return None
        risky = {s: v for s, v in w.items() if s != CASH_ETF}
        rets = {s: daily_rets(hist.closes(s), p["vol_days"]) for s in risky}
        vol = portfolio_vol(risky, rets)
        scale = min(1.0, p["target_vol"] / vol) if vol > 0 else 1.0
        out = {s: v * scale for s, v in risky.items()}
        out[CASH_ETF] = 1.0 - sum(out.values())
        return tidy(out)
    return decide


def risk_parity(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        w = _parity_weights(hist, PARITY, p["vol_days"], None)
        return None if w is None else tidy(w)
    return decide


def risk_parity_trend(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        w = _parity_weights(hist, PARITY, p["vol_days"], p["trend_days"])
        return None if w is None else tidy(w)
    return decide


def _at_quarter_start(hist: History) -> History | None:
    """The history as it stood on the first trading day of today's quarter; None if today is unknown."""
    if hist.upto >= len(hist.dates):
        return None
    return History(hist.dates, hist._closes, quarter_start(hist.dates, hist.upto))


def low_vol_stocks(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        q = _at_quarter_start(hist)
        if q is None:
            return None
        ranked = []
        for s in DOW_2016:
            v = realized_vol(q.closes(s), p["vol_days"])
            if v is None:
                return None  # every stock needs its full history: the choice is never made among a few
            ranked.append((v, s))
        ranked.sort()
        n = p["count"]
        return tidy({s: 1.0 / n for _, s in ranked[:n]})
    return decide


def momentum_stocks(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        q = _at_quarter_start(hist)
        if q is None:
            return None
        up = above_trend(hist.closes("SPY"), p["trend_days"])
        if up is None:
            return None
        ranked = []
        for s in DOW_2016:
            c = q.closes(s)
            if len(c) <= p["lookback"] or p["skip"] >= p["lookback"]:
                return None
            start, end = c[-1 - p["lookback"]], c[-1 - p["skip"]]
            if start <= 0:
                return None
            ranked.append((end / start - 1, s))
        if not up:
            return {CASH_ETF: 1.0}
        ranked.sort(reverse=True)
        n = p["count"]
        return tidy({s: 1.0 / n for _, s in ranked[:n]})
    return decide


def _part(p: dict, prefix: str) -> dict:
    return {k[len(prefix) + 1:]: v for k, v in p.items() if k.startswith(prefix + ".")}


def blend(p: dict) -> Callable[[History], Targets | None]:
    parts = (gtaa_vol_target(_part(p, "gtaa_vt")), risk_parity_trend(_part(p, "parity_trend")),
             low_vol_stocks(_part(p, "low_vol")))

    def decide(hist: History) -> Targets | None:
        out: Targets = {}
        for decide_part in parts:
            t = decide_part(hist)
            if t is None:
                return None
            for s, w in t.items():
                out[s] = out.get(s, 0.0) + w / len(parts)
        return tidy(out)
    return decide


@dataclass(frozen=True)
class Spec:
    """A candidate: its settings and how to build its rule from them (for the neighbour check)."""
    key: str
    label: str
    rule: str
    source: str
    symbols: tuple
    params: dict = field(repr=False)
    build: Callable[[dict], Callable[[History], Targets | None]] = field(repr=False)
    rebalance: str = "monthly"   # or "daily": decided every trading day
    also_from: str | None = None  # checks 1, 4 and 6 must hold from this day on too (the fund changed before it)

    def strategy(self, params: dict | None = None) -> Strategy:
        p = {**self.params, **(params or {})}
        return Strategy(self.key, self.label, self.rule, self.source, (), self.rebalance, self.symbols, self.build(p),
                        0)


GTAA_SRC = "Faber, A Quantitative Approach to Tactical Asset Allocation (Journal of Wealth Management, 2007)"
VT_SRC = ("Harvey, Hoyle, Korgaonkar, Rattray, Sargaison and Van Hemert, The Impact of Volatility Targeting "
          "(Journal of Portfolio Management, 2018)")
RP_SRC = "Asness, Frazzini and Pedersen, Leverage Aversion and Risk Parity (Financial Analysts Journal, 2012), unlevered"
LV_SRC = ("Blitz and van Vliet, The Volatility Effect (Journal of Portfolio Management, 2007); Baker, Bradley and "
          "Wurgler, Benchmarks as Limits to Arbitrage (Financial Analysts Journal, 2011)")
MOM_SRC = ("Jegadeesh and Titman, Returns to Buying Winners and Selling Losers (Journal of Finance, 1993); market "
           "filter after Daniel and Moskowitz, Momentum Crashes (Journal of Financial Economics, 2016)")
VT_PARAMS = {"trend_days": 200, "vol_days": 63, "target_vol": 0.10}
RPT_PARAMS = {"vol_days": 63, "trend_days": 200}
LV_PARAMS = {"vol_days": 252, "count": 10}


def round3() -> tuple[Spec, ...]:
    return (
        Spec("gtaa5", "GTAA 5", "SPY, EFA, IEF, DBC and VNQ, a fifth each; a fifth whose fund is below its 200-day "
             "average goes to T-bills (BIL). Monthly.", GTAA_SRC, GTAA + (CASH_ETF,), {"trend_days": 200}, gtaa),
        Spec("gtaa5_vt", "GTAA 5, volatility target", "The same 5 funds weighted by 1 / volatility (63 days), a fund "
             "below its 200-day average to T-bills, the funds' part scaled to at most 10% expected yearly volatility, "
             "the rest in T-bills. Monthly.", GTAA_SRC + "; " + VT_SRC, GTAA + (CASH_ETF,), dict(VT_PARAMS),
             gtaa_vol_target),
        Spec("risk_parity", "Risk parity", "SPY, TLT, GLD and DBC weighted by 1 / volatility (63 days), always "
             "invested. Monthly.", RP_SRC, PARITY, {"vol_days": 63}, risk_parity),
        Spec("risk_parity_trend", "Risk parity with trend", "The same, a fund below its 200-day average to T-bills. "
             "Monthly.", RP_SRC + "; trend filter: " + GTAA_SRC, PARITY + (CASH_ETF,), dict(RPT_PARAMS),
             risk_parity_trend),
        Spec("low_vol_stocks", "Low-volatility stocks", "The 10 least volatile (252 days) of the 28 Dow Jones stocks "
             "of 31 Dec 2016, a tenth each, chosen each quarter.", LV_SRC, DOW_2016, dict(LV_PARAMS), low_vol_stocks),
        Spec("momentum_stocks", "Momentum stocks with market filter", "The 10 of those 28 stocks with the best return "
             "from 12 to 1 month ago, a tenth each, chosen each quarter, while SPY is above its 200-day average "
             "(checked monthly); else T-bills.", MOM_SRC, DOW_2016 + ("SPY", CASH_ETF),
             {"lookback": 252, "skip": 21, "count": 10, "trend_days": 200}, momentum_stocks),
        Spec("blend", "Blend", "A third each of GTAA 5 volatility target, risk parity with trend and low-volatility "
             "stocks.", "Mix of the three above: different sources of return",
             tuple(sorted(set(GTAA + PARITY + DOW_2016 + (CASH_ETF,)))),
             {**{f"gtaa_vt.{k}": v for k, v in VT_PARAMS.items()}, **{f"parity_trend.{k}": v for k, v in RPT_PARAMS.items()},
              **{f"low_vol.{k}": v for k, v in LV_PARAMS.items()}}, blend),
    )


FABER_SRC = "Faber, A Quantitative Approach to Tactical Asset Allocation (Journal of Wealth Management, 2007)"
VM_SRC = ("Moreira and Muir, Volatility-Managed Portfolios (Journal of Finance, 2017), with the last year's volatility "
          "as the normal level; trend filter: " + FABER_SRC)
VMT_PARAMS = {"trend_days": 200, "vol_short": 21, "vol_long": 252, "step": 0.25}


def round4() -> tuple[Spec, ...]:
    return (
        Spec("trend3", "Three-fund trend", "SPY, IEF and GLD, a third each; a third whose fund is below its 200-day "
             "average goes to T-bills (BIL). Monthly.", FABER_SRC, THREE + (CASH_ETF,), {"trend_days": 200}, trend3),
        Spec("permanent", "Permanent portfolio", "A quarter each in SPY, TLT, GLD and T-bills (BIL), always held.",
             "Browne, Fail-Safe Investing (1999)", ("SPY", "TLT", "GLD", CASH_ETF), {"stocks": 0.25}, permanent),
        Spec("sp500_trend_vm", "S&P 500 trend, volatility-managed", "SPY while above its 200-day average, at an "
             "exposure of (volatility over 252 days / volatility over 21 days), at most 1, in steps of 0.25; the rest "
             "in T-bills. Monthly.", VM_SRC, ("SPY", CASH_ETF), dict(VMT_PARAMS), vol_managed_trend("SPY")),
        Spec("nasdaq_trend_vm", "Nasdaq-100 trend, volatility-managed", "The same on QQQ. Monthly.",
             VM_SRC + ". The Nasdaq-100 was chosen in 2026, with hindsight", ("QQQ", CASH_ETF), dict(VMT_PARAMS),
             vol_managed_trend("QQQ")),
        Spec("trend_mix", "Trend mix", "Half the lab's Nasdaq-100 trend (QQQ above its 200-day average, else T-bills), "
             "half three-fund trend. Monthly.", FABER_SRC + ". The Nasdaq-100 was chosen in 2026, with hindsight",
             ("QQQ",) + THREE + (CASH_ETF,), {"nasdaq.trend_days": 200, "three.trend_days": 200}, trend_mix),
    )


KELLER_SRC = "Keller and Keuning"
VAA_SRC = (KELLER_SRC + ", Breadth Momentum and Vigilant Asset Allocation (VAA) (SSRN 3002624, 2017); settings from "
           "the author's page indexswingtrader.blogspot.com, 2017-07")
DAA_SRC = (KELLER_SRC + ", Breadth Momentum and the Canary Universe: Defensive Asset Allocation (DAA) (SSRN 3212862, "
           "2018); settings from the author's page indexswingtrader.blogspot.com, 2018-07")


def round5() -> tuple[Spec, ...]:
    vm = {f"nasdaq.{k}": v for k, v in VMT_PARAMS.items()}
    return (
        Spec("vaa_g4", "VAA-G4", "Momentum 13612W. All of VOO, VEA, VWO, BND above 0: the best 2, half each; else "
             "100% in the best of SHY, IEF, LQD. Monthly.", VAA_SRC, VAA_G4 + KELLER_CASH,
             {"month_days": 21, "top": 2, "breadth": 1}, vaa(VAA_G4, KELLER_CASH)),
        Spec("vaa_g12", "VAA-G12", "Momentum 13612W on 12 funds; b = funds at 0 or less; the best 2 funds, a half each, "
             "a half going to the best of SHY, IEF, LQD when b is 2 or 3, all of it when b is 4 or more. Monthly.",
             VAA_SRC, KELLER_G12 + KELLER_CASH, {"month_days": 21, "top": 2, "breadth": 4},
             vaa(KELLER_G12, KELLER_CASH)),
        Spec("daa_g12", "DAA-G12", "Momentum 13612W. Canaries VWO and BND both above 0: the best 6 of 12 funds, a sixth "
             "each; one at 0 or less: the best 3, a sixth each, and half in the best of SHY, IEF, LQD; both: all in "
             "that cash fund. Monthly.", DAA_SRC, KELLER_G12 + KELLER_CASH + DAA_CANARY,
             {"month_days": 21, "top": 6}, daa(KELLER_G12, KELLER_CASH, DAA_CANARY)),
        Spec("nasdaq_vm_gold", "Nasdaq-100 vol-managed + gold trend", "Half round 4's Nasdaq-100 trend, "
             "volatility-managed; half GLD while above its 200-day average, else T-bills. Monthly.",
             VM_SRC + "; chosen after round 4 with hindsight (the hindsight ceiling was mostly QQQ and gold)",
             ("QQQ", "GLD", CASH_ETF), {**vm, "gold.trend_days": 200}, nasdaq_vm_gold),
    )


TSMOM_SRC = "Moskowitz, Ooi and Pedersen, Time Series Momentum (Journal of Financial Economics, 2012)"
VRP_SRC = "Carr and Wu, Variance Risk Premiums (Review of Financial Studies, 2009)"


def round6() -> tuple[Spec, ...]:
    return (
        Spec("tsmom_sp500", "S&P 500 momentum, inverse fund", "SPY when its 12-month return beats T-bills', else SH "
             "(the opposite of the S&P 500 each day). Monthly.", TSMOM_SRC, ("SPY", "SH", CASH_ETF),
             {"lookback": 252}, tsmom_inverse("SPY", "SH")),
        Spec("tsmom_nasdaq", "Nasdaq-100 momentum, inverse fund", "QQQ when its 12-month return beats T-bills', else "
             "PSQ (the opposite of the Nasdaq-100 each day). Monthly.",
             TSMOM_SRC + ". The Nasdaq-100 was chosen in 2026, with hindsight", ("QQQ", "PSQ", CASH_ETF),
             {"lookback": 252}, tsmom_inverse("QQQ", "PSQ")),
        Spec("short_vol_trend", "Short volatility, trend", "SVXY while above its 200-day average, else T-bills. "
             "Monthly.", VRP_SRC + "; trend filter: " + FABER_SRC, (SHORT_VOL, CASH_ETF), {"trend_days": 200},
             short_vol_trend, also_from="2018-03-01"),
        Spec("short_vol_curve", "Short volatility, futures curve", "SVXY on days when VIXY rose less than VIXM over "
             "the last 10 trading days, else T-bills. Daily.",
             "Simon and Campasano, The VIX Futures Basis: Evidence and Trading Strategies (Journal of Derivatives, "
             "2014); VIXY against VIXM is a proxy for the basis, the 10 days a setting chosen here",
             (SHORT_VOL, VIX_SHORT, VIX_MID, CASH_ETF), {"days": 10}, short_vol_curve, "daily", "2018-03-01"),
    )


ROUNDS: dict[int, Callable[[], tuple]] = {3: round3, 4: round4, 5: round5, 6: round6}
LATEST = max(ROUNDS)


def candidates(round_: int = LATEST) -> dict[str, Spec]:
    return {s.key: s for s in ROUNDS[round_]()}


def trials_before(round_: int) -> int:
    """Rules and mixes tried before this round: those before the Sharpe search and the earlier rounds'."""
    return TRIALS_BEFORE + sum(len(ROUNDS[r]()) for r in ROUNDS if r < round_)


def output_path(round_: int) -> str:
    return os.environ.get("SHARPE_SEARCH_PATH") or f"{OUTPUT_DIR}/sharpe_search_round{round_}.json"


def search_symbols(round_: int = LATEST) -> list[str]:
    out = {"SPY", CASH_ETF, *CEILING_FUNDS}
    for s in candidates(round_).values():
        out.update(s.symbols)
    for k in REFERENCES:
        out.update({**STRATEGIES, **BENCHMARKS}[k].symbols)
    return sorted(out)


# --- statistics -----------------------------------------------------------------------------------------------
def sharpe(excess: list[float]) -> float | None:
    """Yearly Sharpe ratio from daily returns above T-bills."""
    if len(excess) < 2:
        return None
    sd = statistics.stdev(excess)
    return statistics.mean(excess) / sd * math.sqrt(252) if sd > 0 else None


def expected_max_sharpe(trials: int, variance: float) -> float:
    """Expected best Sharpe (per day) of `trials` rules with no skill whose Sharpe ratios vary by `variance`
    (per day, squared). Bailey and Lopez de Prado (2014), equation (2)."""
    if trials < 2 or variance <= 0:
        return 0.0
    z = NormalDist().inv_cdf
    return math.sqrt(variance) * ((1 - EULER_GAMMA) * z(1 - 1 / trials) + EULER_GAMMA * z(1 - 1 / (trials * math.e)))


def probabilistic_sharpe(excess: list[float], benchmark: float) -> float | None:
    """Chance that the true Sharpe (per day) is above `benchmark`, given skew and fat tails of the daily returns.
    Bailey and Lopez de Prado (2012, 2014)."""
    n = len(excess)
    if n < 3:
        return None
    mean = sum(excess) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in excess) / n)
    if sd <= 0:
        return None
    sr = mean / sd
    skew = sum((x - mean) ** 3 for x in excess) / n / sd ** 3
    kurt = sum((x - mean) ** 4 for x in excess) / n / sd ** 4
    spread = 1 - skew * sr + (kurt - 1) / 4 * sr ** 2
    if spread <= 0:
        return None
    return NormalDist().cdf((sr - benchmark) * math.sqrt(n - 1) / math.sqrt(spread))


def daily_sharpe(excess: list[float]) -> float | None:
    """Sharpe per day (not yearly), with the population standard deviation, as in the deflated Sharpe ratio."""
    n = len(excess)
    if n < 2:
        return None
    mean = sum(excess) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in excess) / n)
    return mean / sd if sd > 0 else None


# --- the search -----------------------------------------------------------------------------------------------
def score(table: Table, series: list, bounds: tuple[int, int], capital: float, rf: list[float]) -> dict:
    """One rule over `bounds` at `capital`: the lab's figures, plus daily returns above T-bills and each half."""
    labels = [None] * len(table.dates)  # no market-condition split here
    ev = backtest.evaluate(table, series, bounds, capital, labels, rf)
    start, end = bounds
    rets = backtest.daily_returns(ev["run"].values, capital)
    excess = [r - f for r, f in zip(rets, rf[start:end + 1])]
    half = len(excess) // 2
    return {"metrics": ev["metrics"], "yearly": ev["yearly"], "run": ev["run"], "dates": ev["dates"],
            "excess": excess, "halves": [sharpe(excess[:half]), sharpe(excess[half:])]}


def ready_day(series: list) -> int | None:
    return next((i for i, t in enumerate(series) if t is not None), None)


def neighbours(spec: Spec) -> list[dict]:
    """Each numeric setting at NEIGHBOUR_FACTORS times its value, one at a time (whole numbers stay whole). A whole
    number that such a move rounds back to itself (a small count such as 1 or 2) moves by 1 instead, never below 1."""
    out = []
    for k, v in spec.params.items():
        for f in NEIGHBOUR_FACTORS:
            if isinstance(v, int):
                nv = round(v * f)
                if nv == v:
                    nv = v - 1 if f < 1 else v + 1
                if nv < 1:
                    continue
            else:
                nv = round(v * f, 6)
            if nv != v and {k: nv} not in out:
                out.append({k: nv})
    return out


def check_neighbours(table: Table, spec: Spec, capital: float, rf: list[float], first: int) -> list[dict]:
    """Each neighbour over the same days as the rule itself (from `first`), or from its own first decision if later."""
    rows = []
    for change in neighbours(spec):
        series = backtest.current_targets(spec.strategy(change), table)
        start = ready_day(series)
        if start is not None:
            start = max(start, first)
        if start is None or start >= len(table.dates) - 2:
            rows.append({"change": change, "sharpe": None, "passes": False})
            continue
        s = sharpe(score(table, series, (start, len(table.dates) - 1), capital, rf)["excess"])
        rows.append({"change": change, "from": table.dates[start], "sharpe": None if s is None else round(s, 2),
                     "passes": s is not None and s >= MIN_NEIGHBOUR_SHARPE})
    return rows


def solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """x with a x = b (Gauss elimination with partial pivoting); None if `a` is singular."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-18:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def best_fixed_mix(excess: dict[str, list[float]]) -> dict | None:
    """Highest yearly Sharpe of a fixed long-only mix (weights >= 0, summing to 1, rebalanced daily, no fees) of the
    funds' daily returns above T-bills. Exact: the best long-only mix is the best unconstrained one of some group of
    funds whose weights all come out positive, so every group is tried."""
    funds = sorted(excess)
    n = len(funds)
    if n == 0:
        return None
    days = len(excess[funds[0]])
    mean = {s: sum(excess[s]) / days for s in funds}
    cov = {(a, b): sum((x - mean[a]) * (y - mean[b]) for x, y in zip(excess[a], excess[b])) / (days - 1)
           for a in funds for b in funds}
    best = None
    for mask in range(1, 1 << n):
        group = [funds[i] for i in range(n) if mask >> i & 1]
        z = solve([[cov[(a, b)] for b in group] for a in group], [mean[a] for a in group])
        if z is None or any(x <= 0 for x in z):
            continue
        sr2 = sum(mean[a] * x for a, x in zip(group, z))
        if sr2 <= 0:
            continue
        sr = math.sqrt(sr2 * 252)
        if best is None or sr > best[0]:
            total = sum(z)
            best = (sr, {a: x / total for a, x in zip(group, z)})
    if best is None:
        return None
    return {"sharpe": round(best[0], 2), "weights": {a: round(w, 4) for a, w in best[1].items()}}


def hindsight_ceiling(table: Table, bounds: tuple[int, int], rf: list[float]) -> dict | None:
    """best_fixed_mix of CEILING_FUNDS over `bounds`, from closes (the day before `bounds` to its end)."""
    start, end = bounds
    excess = {}
    for s in CEILING_FUNDS:
        c = table.closes.get(s)
        if not c or any(v is None or v <= 0 for v in c[max(start - 1, 0):end + 1]):
            continue
        excess[s] = [c[i] / c[i - 1] - 1 - rf[i] for i in range(max(start, 1), end + 1)]
    out = best_fixed_mix(excess)
    if out is not None:
        out["funds"] = sorted(excess)
        out["note"] = ("Not a rule: the best fixed mix of these funds, chosen knowing the whole period, no fees, "
                       "rebalanced daily. Not counted as a try.")
    return out


def excess_growth(values: list[float], capital: float, rf: list[float]) -> float | None:
    """Yearly growth of `values` minus that of T-bills over the same days (rf: T-bill daily returns, same days)."""
    days = len(values)
    if days == 0 or values[-1] <= 0:
        return None
    bills = 1.0
    for f in rf:
        bills *= 1 + f
    return (values[-1] / capital) ** (252 / days) - bills ** (252 / days)


def run_search(table: Table, round_: int = LATEST) -> dict:
    """Every candidate of `round_` and the references over the same days. Pure: no network."""
    specs = candidates(round_)
    refs = {k: {**STRATEGIES, **BENCHMARKS}[k] for k in REFERENCES}
    current = {k: backtest.current_targets(s.strategy(), table) for k, s in specs.items()}
    current.update({k: backtest.current_targets(s, table) for k, s in refs.items()})
    n = len(table.dates)
    start = next((i for i in range(n) if all(current[k][i] is not None for k in current)), None)
    if start is None or start >= n - 2:
        raise SystemExit("Not enough price history: every candidate must be able to decide.")
    bounds = (start, n - 1)
    rf = backtest.tbill_returns(table)
    small = CAPITALS[0]
    scored = {k: {c: score(table, current[k], bounds, c, rf) for c in CAPITALS} for k in current}

    before = trials_before(round_)
    trials = before + len(specs)
    daily = [daily_sharpe(scored[k][small]["excess"]) for k in specs]
    daily = [d for d in daily if d is not None]
    days = n - start
    noise = 1.0 / (days - 1)  # spread of daily Sharpe ratios that pure noise gives over these days
    variance = max(statistics.variance(daily) if len(daily) >= 2 else 0.0, noise)
    benchmark = expected_max_sharpe(trials, variance)

    portfolios = {}
    for k in current:
        sc = scored[k][small]
        m = sc["metrics"]
        row = {
            "label": specs[k].label if k in specs else refs[k].label,
            "kind": "candidate" if k in specs else "reference",
            "rule": specs[k].rule if k in specs else refs[k].rule,
            "source": specs[k].source if k in specs else refs[k].source,
            "metrics": {str(int(c)): scored[k][c]["metrics"] for c in CAPITALS},
            "halves": [None if h is None else round(h, 2) for h in sc["halves"]],
            "yearly": sc["yearly"],
            "curve": backtest.weekly_curve(sc["run"], sc["dates"]),
            "holds": {s: round(w, 4) for s, w in (current[k][-1] or {}).items()},
        }
        if k in specs:
            deflated = probabilistic_sharpe(sc["excess"], benchmark)
            full = sharpe(sc["excess"])  # the lab's Sharpe, before rounding
            fall = accounting.max_drawdown([small] + sc["run"].values)  # before rounding
            growth = excess_growth(sc["run"].values, small, rf[start:])
            checks = {
                "sharpe": {"value": m["sharpe"], "passes": full is not None and full >= MIN_SHARPE},
                "deflated": {"value": None if deflated is None else round(deflated, 4),
                             "passes": deflated is not None and deflated >= MIN_DEFLATED},
                "halves": {"value": row["halves"],
                           "passes": all(h is not None and h >= MIN_HALF_SHARPE for h in sc["halves"])},
                "worst_fall": {"value": m["max_fall"], "passes": fall <= MAX_FALL},
                "growth_above_bills": {"value": None if growth is None else round(growth, 4),
                                       "passes": growth is not None and growth >= MIN_EXCESS_GROWTH},
            }
            since = specs[k].also_from
            if since is not None:
                checks["same_fund_since"] = {"value": None, "passes": False, "from": since}
                i = next((j for j in range(start, n) if table.dates[j] >= since), None)
                if i is not None and i < n - 2:
                    later = score(table, current[k], (i, n - 1), small, rf)
                    s2 = sharpe(later["excess"])
                    f2 = accounting.max_drawdown([small] + later["run"].values)
                    g2 = excess_growth(later["run"].values, small, rf[i:])
                    checks["same_fund_since"]["value"] = {
                        "sharpe": None if s2 is None else round(s2, 2), "max_fall": round(f2, 4),
                        "growth_above_bills": None if g2 is None else round(g2, 4)}
                    checks["same_fund_since"]["passes"] = (s2 is not None and s2 >= MIN_SHARPE and f2 <= MAX_FALL
                                                           and g2 is not None and g2 >= MIN_EXCESS_GROWTH)
            if all(c["passes"] for c in checks.values()):
                rows = check_neighbours(table, specs[k], small, rf, start)
                checks["neighbours"] = {"value": rows, "passes": bool(rows) and all(r["passes"] for r in rows)}
            else:
                checks["neighbours"] = {"value": None, "passes": False, "why": "not checked: fails an earlier check"}
            row["checks"] = checks
            row["passes"] = all(c["passes"] for c in checks.values())
            row["orders_sample"] = backtest._sample(sc["run"].orders)
        portfolios[k] = row

    return {
        "round": round_,
        "period": [table.dates[start], table.dates[-1]],
        "days": days,
        "bar": {"min_sharpe": MIN_SHARPE, "min_deflated": MIN_DEFLATED, "min_half_sharpe": MIN_HALF_SHARPE,
                "max_fall": MAX_FALL, "min_neighbour_sharpe": MIN_NEIGHBOUR_SHARPE,
                "neighbour_factors": list(NEIGHBOUR_FACTORS), "min_growth_above_bills": MIN_EXCESS_GROWTH,
                "capital_usd": small},
        "trials": {"before": before, "this_round": len(specs), "total": trials},
        "hindsight_ceiling": hindsight_ceiling(table, bounds, rf),
        "luck_sharpe_yearly": round(benchmark * math.sqrt(252), 2),
        "passed": [k for k in specs if portfolios[k]["passes"]],
        "portfolios": portfolios,
    }


def main() -> None:
    from .alpaca import AlpacaPaper

    broker = AlpacaPaper(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
    round_ = int(os.environ.get("SHARPE_ROUND") or LATEST)
    if round_ not in ROUNDS:
        raise SystemExit(f"No round {round_}: rounds are {sorted(ROUNDS)}.")
    symbols = search_symbols(round_)
    today = datetime.now(timezone.utc).date().isoformat()
    raw, feed = backtest.fetch_bars(broker, symbols, "2015-01-01T00:00:00Z", today + "T00:00:00Z")
    missing = [s for s in symbols if not raw.get(s)]
    if missing:
        raise SystemExit(f"No prices for {', '.join(missing)}: the search needs every symbol.")
    table = backtest.load_table(raw)
    out = run_search(table, round_)
    out = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "data": {"first_day": table.dates[0], "last_day": table.dates[-1], "days": len(table.dates),
                    "feed": feed, "adjusted": "Alpaca adjustment all", "symbols": symbols},
           "costs": {"fee_per_order_usd": config.FEE_PER_ORDER_USD, "fee_rate": config.FEE_RATE,
                     "slippage": backtest.SLIPPAGE, "min_trade_fraction": config.MIN_TRADE_FRACTION},
           **out}
    path = Path(output_path(round_))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(f"Round {round_}, {out['period'][0]} to {out['period'][1]}, {out['trials']['total']} rules tried in all; "
          f"best Sharpe of that many rules with no skill: about {out['luck_sharpe_yearly']}.")
    for k, p in out["portfolios"].items():
        m = p["metrics"]["1000"]
        tag = ("PASSES" if p["passes"] else "fails") if p["kind"] == "candidate" else "reference"
        print(f"- {p['label']}: Sharpe {m['sharpe']}, halves {p['halves']}, return {backtest._pct(m['total_return'])}, "
              f"worst fall {backtest._pct(-m['max_fall'])}, fees ${m['fees']}: {tag}")
    ceiling = out["hindsight_ceiling"]
    if ceiling:
        print(f"Hindsight ceiling (not a rule): Sharpe {ceiling['sharpe']} with {ceiling['weights']}")
    else:
        print("Hindsight ceiling: no fixed mix of the funds beat T-bills over these days.")
    print(f"Passed: {', '.join(out['passed']) or 'none'}")


if __name__ == "__main__":
    main()
