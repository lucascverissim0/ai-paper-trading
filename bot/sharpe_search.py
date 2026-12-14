"""Sharpe search (since 2026-12-14): rules sought for a Sharpe ratio of at least 2, after all costs.

Lucas (2026-12-14): "I want to look and keep looking and doing research until you find at least a sharpe of 2", with
funds and stocks (no crypto). This ends the freeze of 2026-12-14 for strategy searches only: the February decision
(README) and the code that decides on the two paper accounts do not change. Results go to
docs/data/sharpe_search.json; no rule goes on paper or real money unless Lucas decides so.

The bar, fixed on 2026-12-14 before any run. A rule passes only if all 5 checks hold, at $1,000, after all costs:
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
   that passes 1-4.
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

Honest limits: this is about 10 years of prices (Alpaca serves from 2016), with one big crash (2020) and one bear
market (2022). A Sharpe of 2 means a yearly return 2 times its yearly swings: the US stock market's long-run Sharpe is
about 0.3-0.5. At $1,000, each order costs at least $1, so rules with many funds pay much in fees; the output shows
$10,000 too.

Run with:  python -m bot.sharpe_search   (GitHub workflow sharpe-search; writes docs/data/sharpe_search.json)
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
from .strategies import (BENCHMARKS, CASH_ETF, STRATEGIES, History, Strategy, Targets, above_trend, realized_vol)

OUTPUT_PATH = os.environ.get("SHARPE_SEARCH_PATH") or "docs/data/sharpe_search.json"
ROUND = 3

# --- the bar (fixed on 2026-12-14 before any run) ---------------------------------------------------------
MIN_SHARPE = 2.0
MIN_DEFLATED = 0.95
MIN_HALF_SHARPE = 1.0
MAX_FALL = 0.25
MIN_NEIGHBOUR_SHARPE = 1.5
NEIGHBOUR_FACTORS = (0.8, 1.2)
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
def gtaa(p: dict) -> Callable[[History], Targets | None]:
    def decide(hist: History) -> Targets | None:
        out: Targets = {}
        for s in GTAA:
            up = above_trend(hist.closes(s), p["trend_days"])
            if up is None:
                return None
            key = s if up else CASH_ETF
            out[key] = out.get(key, 0.0) + 1.0 / len(GTAA)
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

    def strategy(self, params: dict | None = None) -> Strategy:
        p = {**self.params, **(params or {})}
        return Strategy(self.key, self.label, self.rule, self.source, (), "monthly", self.symbols, self.build(p), 0)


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


def candidates() -> dict[str, Spec]:
    every = (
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
    return {s.key: s for s in every}


def search_symbols() -> list[str]:
    out = {"SPY", CASH_ETF}
    for s in candidates().values():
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
    """Each numeric setting at NEIGHBOUR_FACTORS times its value, one at a time (whole numbers stay whole)."""
    out = []
    for k, v in spec.params.items():
        for f in NEIGHBOUR_FACTORS:
            nv = round(v * f) if isinstance(v, int) else round(v * f, 6)
            if nv != v:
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


def run_search(table: Table) -> dict:
    """Every candidate and reference over the same days. Pure: no network."""
    specs = candidates()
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

    trials = TRIALS_BEFORE + len(specs)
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
            checks = {
                "sharpe": {"value": m["sharpe"], "passes": full is not None and full >= MIN_SHARPE},
                "deflated": {"value": None if deflated is None else round(deflated, 4),
                             "passes": deflated is not None and deflated >= MIN_DEFLATED},
                "halves": {"value": row["halves"],
                           "passes": all(h is not None and h >= MIN_HALF_SHARPE for h in sc["halves"])},
                "worst_fall": {"value": m["max_fall"], "passes": fall <= MAX_FALL},
            }
            first_four = all(c["passes"] for c in checks.values())
            if first_four:
                rows = check_neighbours(table, specs[k], small, rf, start)
                checks["neighbours"] = {"value": rows, "passes": bool(rows) and all(r["passes"] for r in rows)}
            else:
                checks["neighbours"] = {"value": None, "passes": False, "why": "not checked: fails an earlier check"}
            row["checks"] = checks
            row["passes"] = all(c["passes"] for c in checks.values())
            row["orders_sample"] = backtest._sample(sc["run"].orders)
        portfolios[k] = row

    return {
        "round": ROUND,
        "period": [table.dates[start], table.dates[-1]],
        "days": days,
        "bar": {"min_sharpe": MIN_SHARPE, "min_deflated": MIN_DEFLATED, "min_half_sharpe": MIN_HALF_SHARPE,
                "max_fall": MAX_FALL, "min_neighbour_sharpe": MIN_NEIGHBOUR_SHARPE,
                "neighbour_factors": list(NEIGHBOUR_FACTORS), "capital_usd": small},
        "trials": {"before": TRIALS_BEFORE, "this_search": len(specs), "total": trials},
        "luck_sharpe_yearly": round(benchmark * math.sqrt(252), 2),
        "passed": [k for k in specs if portfolios[k]["passes"]],
        "portfolios": portfolios,
    }


def main() -> None:
    from .alpaca import AlpacaPaper

    broker = AlpacaPaper(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
    symbols = search_symbols()
    today = datetime.now(timezone.utc).date().isoformat()
    raw, feed = backtest.fetch_bars(broker, symbols, "2015-01-01T00:00:00Z", today + "T00:00:00Z")
    missing = [s for s in symbols if not raw.get(s)]
    if missing:
        raise SystemExit(f"No prices for {', '.join(missing)}: the search needs every symbol.")
    table = backtest.load_table(raw)
    out = run_search(table)
    out = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "data": {"first_day": table.dates[0], "last_day": table.dates[-1], "days": len(table.dates),
                    "feed": feed, "adjusted": "Alpaca adjustment all", "symbols": symbols},
           "costs": {"fee_per_order_usd": config.FEE_PER_ORDER_USD, "fee_rate": config.FEE_RATE,
                     "slippage": backtest.SLIPPAGE, "min_trade_fraction": config.MIN_TRADE_FRACTION},
           **out}
    path = Path(OUTPUT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(f"Round {ROUND}, {out['period'][0]} to {out['period'][1]}, {out['trials']['total']} rules tried in all; "
          f"best Sharpe of that many rules with no skill: about {out['luck_sharpe_yearly']}.")
    for k, p in out["portfolios"].items():
        m = p["metrics"]["1000"]
        tag = ("PASSES" if p["passes"] else "fails") if p["kind"] == "candidate" else "reference"
        print(f"- {p['label']}: Sharpe {m['sharpe']}, halves {p['halves']}, return {backtest._pct(m['total_return'])}, "
              f"worst fall {backtest._pct(-m['max_fall'])}, fees ${m['fees']}: {tag}")
    print(f"Passed: {', '.join(out['passed']) or 'none'}")


if __name__ == "__main__":
    main()
