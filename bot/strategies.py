"""Fixed-rule strategies for the strategy lab and the orchestrator. Pure functions: no network, no AI.

Each strategy turns the prices known before today into target weights (symbol -> share of the portfolio,
total at most 1, the rest cash). The history it gets never holds today's bar, so it cannot see the future:
the lab trades its targets at today's open, and the tests check that changing any later bar never changes
a decision.

The rules and parameters are the published defaults of the sources named, fixed on 2026-12-08 before any
test on past prices; nothing is tuned on results. ETFs only: their past prices are complete, while a test on
individual stocks would miss every company delisted since (it would look better than it was).
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Callable

CASH_ETF = "BIL"  # 1-3 month US Treasury bills: "cash" that earns the T-bill rate
SECTORS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")  # the nine original SPDR sectors


# --- history known before today ---------------------------------------------------------------
class History:
    """Daily closes (adjusted for splits and dividends) of every symbol, on a shared calendar of trading
    days, cut just before day `upto`: index `upto` (today) and later are invisible."""

    def __init__(self, dates: list[str], closes: dict[str, list[float | None]], upto: int):
        self.dates = dates
        self._closes = closes
        self.upto = upto

    @property
    def last_date(self) -> str | None:
        """The last completed trading day this history knows."""
        return self.dates[self.upto - 1] if self.upto > 0 else None

    def closes(self, symbol: str) -> list[float]:
        """Closes of `symbol` up to the last completed day, oldest first; empty before it was listed."""
        rows = self._closes.get(symbol)
        if not rows:
            return []
        known = rows[:self.upto]
        first = next((i for i, v in enumerate(known) if v is not None), len(known))
        return [float(v) for v in known[first:]]


# --- indicators (pure, on closes oldest first) --------------------------------------------------
def sma(closes: list[float], n: int) -> float | None:
    return sum(closes[-n:]) / n if len(closes) >= n else None


def ret(closes: list[float], n: int) -> float | None:
    """Return over the last n trading days."""
    return closes[-1] / closes[-1 - n] - 1 if len(closes) > n and closes[-1 - n] > 0 else None


def rsi(closes: list[float], n: int = 2, window: int = 100) -> float | None:
    """Wilder's relative strength index over the last `window` closes (0-100). Wilder's smoothing forgets
    the start quickly: with n = 2, the first of 100 closes weighs less than 1e-29 in the result."""
    if len(closes) < n + 1:
        return None
    rows = closes[-window:]
    changes = [b - a for a, b in zip(rows, rows[1:])]
    gain = sum(max(c, 0.0) for c in changes[:n]) / n
    loss = sum(max(-c, 0.0) for c in changes[:n]) / n
    for c in changes[n:]:
        gain = (gain * (n - 1) + max(c, 0.0)) / n
        loss = (loss * (n - 1) + max(-c, 0.0)) / n
    if loss == 0:
        return 100.0 if gain > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + gain / loss)


def realized_vol(closes: list[float], n: int = 20) -> float | None:
    """Annualised standard deviation of the last n daily returns."""
    if len(closes) < n + 1:
        return None
    rows = closes[-(n + 1):]
    rets = [b / a - 1 for a, b in zip(rows, rows[1:]) if a > 0]
    return statistics.stdev(rets) * math.sqrt(252) if len(rets) >= 2 else None


def above_trend(closes: list[float], n: int = 200) -> bool | None:
    """Last close above its n-day average? None when the history is too short."""
    avg = sma(closes, n)
    return None if avg is None else closes[-1] > avg


# --- the strategies -------------------------------------------------------------------------------
Targets = dict[str, float]


@dataclass(frozen=True)
class Strategy:
    key: str
    label: str
    rule: str             # the rule in one or two plain sentences
    source: str           # where it comes from
    regimes: tuple        # market conditions it is meant for (see bot/regime.py)
    rebalance: str        # "monthly": decided on the first trading day of each month; "daily": every day
    symbols: tuple        # every symbol it may hold or read
    decide: Callable[[History], Targets | None] = field(repr=False)
    warmup: int = 253     # completed days it needs before its first decision

    def targets(self, hist: History) -> Targets | None:
        """Target weights from the history before today; None while the history is too short."""
        return self.decide(hist)


def _trend_or_cash(hist: History, signal: str, hold: str) -> Targets | None:
    up = above_trend(hist.closes(signal))
    if up is None:
        return None
    return {hold: 1.0} if up else {CASH_ETF: 1.0}


def sp500_trend(hist: History) -> Targets | None:
    return _trend_or_cash(hist, "SPY", "SPY")


def sp500_x2(hist: History) -> Targets | None:
    return _trend_or_cash(hist, "SPY", "SSO")


def sp500_x3(hist: History) -> Targets | None:
    return _trend_or_cash(hist, "SPY", "UPRO")


def nasdaq_trend(hist: History) -> Targets | None:
    return _trend_or_cash(hist, "QQQ", "QQQ")


def nasdaq_x2(hist: History) -> Targets | None:
    return _trend_or_cash(hist, "QQQ", "QLD")


def nasdaq_x3(hist: History) -> Targets | None:
    return _trend_or_cash(hist, "QQQ", "TQQQ")


def dual_momentum(hist: History) -> Targets | None:
    """Antonacci's Global Equities Momentum: US stocks if they beat T-bills over 12 months, then whichever of
    US or non-US stocks did better over those 12 months; otherwise bonds."""
    us, intl, bills = (ret(hist.closes(s), 252) for s in ("SPY", "EFA", CASH_ETF))
    if us is None or intl is None or bills is None:
        return None
    if us <= bills:
        return {"AGG": 1.0}
    return {"SPY": 1.0} if us >= intl else {"EFA": 1.0}


ROTATION = SECTORS + ("GLD", "TLT")


def sector_rotation(hist: History) -> Targets | None:
    """The 3 strongest of 11 sector, gold and bond ETFs over 6 months, a third each; a third whose ETF is
    below its 200-day average goes to T-bills instead (ranked first, then filtered, as in Faber 2010)."""
    ranked = []
    for s in ROTATION:
        closes = hist.closes(s)
        r6, up = ret(closes, 126), above_trend(closes)
        if r6 is None or up is None:
            return None  # every candidate needs its full history: the choice is never made among a few
        ranked.append((r6, s, up))
    ranked.sort(reverse=True)
    out: Targets = {}
    for _, s, up in ranked[:3]:
        key = s if up else CASH_ETF
        out[key] = out.get(key, 0.0) + 1 / 3
    return out


MR_ENTRY_RSI = 10.0       # Connors: buy when the 2-day RSI closes under 10, above the 200-day average
MR_LOOKBACK_DAYS = 60     # a dip older than this is no longer followed (a position is not held forever)


def _mr_in_position(closes: list[float]) -> bool:
    """Is a Connors RSI(2) position open after the last close? Rebuilt from the closes alone: entry signal at
    a close (above the 200-day average, RSI(2) under 10), exit signal at a later close above the 5-day
    average. Signals act at the next open."""
    n = len(closes)
    for e in range(n - 1, max(n - 1 - MR_LOOKBACK_DAYS, 199) - 1, -1):
        upto = closes[e - 199:e + 1]  # the 200 closes ending at day e (RSI reads its last 100)
        r, trend = rsi(upto, 2), above_trend(upto)
        if r is not None and trend and r < MR_ENTRY_RSI:
            # the latest entry signal: still in, unless a later close was above its 5-day average
            return not any(closes[x] > sma(closes[x - 4:x + 1], 5) for x in range(e + 1, n))
    return False


def mean_reversion(hist: History) -> Targets | None:
    """Connors' RSI(2) on SPY and QQQ, half the portfolio each: buy a short dip in an uptrend, sell on the
    first close above the 5-day average. Cash in between."""
    out = {}
    for s in ("SPY", "QQQ"):
        closes = hist.closes(s)
        if len(closes) < 201:
            return None
        if _mr_in_position(closes):
            out[s] = 0.5
    return out


def defensive(hist: History) -> Targets | None:
    """Half in 7-10 year Treasuries, half in gold, each only while above its 200-day average, else T-bills."""
    out: Targets = {}
    for s in ("IEF", "GLD"):
        up = above_trend(hist.closes(s))
        if up is None:
            return None
        key = s if up else CASH_ETF
        out[key] = out.get(key, 0.0) + 0.5
    return out


FABER = "Faber, A Quantitative Approach to Tactical Asset Allocation (2007): hold while above the 10-month (about 200-day) average, else T-bills"
GAYED = "Gayed and Bilello, Leverage for the Long Run (2016): leveraged S&P 500 while the index is above its 200-day average, checked daily"
HINDSIGHT = (" The Nasdaq-100 version was chosen in 2026, after a decade in which the Nasdaq-100 led: its results may be"
             " flattered by that choice; the S&P 500 version is the published one.")
STRATEGIES: dict[str, Strategy] = {s.key: s for s in (
    Strategy("sp500_trend", "S&P 500 trend", "SPY while it closes above its 200-day average, else T-bills (BIL). "
             "Checked monthly.", FABER, ("bull_calm", "bull_volatile"), "monthly", ("SPY", CASH_ETF), sp500_trend, 201),
    Strategy("nasdaq_trend", "Nasdaq-100 trend", "QQQ while it closes above its 200-day average, else T-bills (BIL). "
             "Checked monthly.", FABER + "." + HINDSIGHT, ("bull_calm", "bull_volatile"), "monthly", ("QQQ", CASH_ETF),
             nasdaq_trend, 201),
    Strategy("dual_momentum", "Dual momentum", "SPY or EFA, whichever rose more over 12 months, if SPY beat T-bills "
             "over 12 months; else US bonds (AGG). Checked monthly.",
             "Antonacci, Dual Momentum Investing (2014), Global Equities Momentum",
             ("bull_calm", "bull_volatile", "bear"), "monthly", ("SPY", "EFA", "AGG", CASH_ETF), dual_momentum, 253),
    Strategy("sector_rotation", "Sector rotation", "The 3 strongest over 6 months of 9 sector ETFs, gold (GLD) and "
             "long bonds (TLT), a third each; a third whose ETF is below its 200-day average goes to T-bills. Monthly.",
             "Faber, Relative Strength Strategies for Investing (2010), top 3 sectors with his 10-month trend filter; "
             "gold and long bonds added to the sectors (not in the paper)",
             ("bull_volatile", "correction"), "monthly", ROTATION + (CASH_ETF,), sector_rotation, 201),
    Strategy("mean_reversion", "Short dips (RSI 2)", "Half in SPY and half in QQQ, each bought after a close with a "
             "2-day RSI under 10 above its 200-day average, sold after the first close above its 5-day average.",
             "Connors and Alvarez, Short Term Trading Strategies That Work (2008)",
             ("correction", "bull_volatile"), "daily", ("SPY", "QQQ"), mean_reversion, 201),
    Strategy("defensive", "Defensive", "Half in 7-10 year Treasuries (IEF), half in gold (GLD), each only while above "
             "its 200-day average, else T-bills. Monthly.", FABER, ("bear", "crisis"), "monthly",
             ("IEF", "GLD", CASH_ETF), defensive, 201),
    Strategy("sp500_x2", "S&P 500 x2 trend", "SSO (twice the daily move of the S&P 500) while SPY closes above "
             "its 200-day average, else T-bills. Checked daily.", GAYED, ("bull_calm",), "daily",
             ("SPY", "SSO", CASH_ETF), sp500_x2, 201),
    Strategy("sp500_x3", "S&P 500 x3 trend", "UPRO (three times the daily move of the S&P 500) while SPY closes above "
             "its 200-day average, else T-bills. Checked daily.", GAYED, ("bull_calm",), "daily",
             ("SPY", "UPRO", CASH_ETF), sp500_x3, 201),
    Strategy("nasdaq_x2", "Nasdaq-100 x2 trend", "QLD (twice the daily move of the Nasdaq-100) while QQQ closes above "
             "its 200-day average, else T-bills. Checked daily.",
             GAYED + "." + HINDSIGHT,
             ("bull_calm",), "daily", ("QQQ", "QLD", CASH_ETF), nasdaq_x2, 201),
    Strategy("nasdaq_x3", "Nasdaq-100 x3 trend", "TQQQ (three times the daily move of the Nasdaq-100) while QQQ closes "
             "above its 200-day average, else T-bills. Checked daily.",
             GAYED + "." + HINDSIGHT,
             ("bull_calm",), "daily", ("QQQ", "TQQQ", CASH_ETF), nasdaq_x3, 201),
)}

# Benchmarks shown next to the strategies, never chosen by the orchestrator.
BENCHMARKS: dict[str, Strategy] = {s.key: s for s in (
    Strategy("spy_hold", "Buy and hold SPY", "SPY bought on the first day and held.", "Benchmark",
             (), "monthly", ("SPY",), lambda hist: {"SPY": 1.0}, 0),
    Strategy("qqq_hold", "Buy and hold QQQ", "QQQ bought on the first day and held.", "Reference",
             (), "monthly", ("QQQ",), lambda hist: {"QQQ": 1.0}, 0),
    Strategy("bills_hold", "T-bills (BIL) held", "BIL bought on the first day and held: what cash earned.", "Reference",
             (), "monthly", (CASH_ETF,), lambda hist: {CASH_ETF: 1.0}, 0),
)}


def all_symbols() -> list[str]:
    out = {"SPY", "QQQ", "IEF", CASH_ETF}  # the regime rule reads SPY; IEF and QQQ are shown to the AI
    for s in list(STRATEGIES.values()) + list(BENCHMARKS.values()):
        out.update(s.symbols)
    return sorted(out)
