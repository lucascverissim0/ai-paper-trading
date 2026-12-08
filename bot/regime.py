"""Market condition ("regime") from prices known before today. One fixed rule, written on 2026-12-08 before
any test on past prices. Pure functions, no network.

From SPY (S&P 500) closes, first match wins:
- crisis:        SPY's daily moves over the last 20 days are wild (annualised volatility above 30%, the level
                 seen in 2008, March 2020 and April 2025);
- bear:          SPY closes below its 200-day average;
- correction:    above its 200-day average but below its 50-day average;
- bull_volatile: above both averages, volatility above 15% a year (the S&P 500's long-run volatility is
                 about 15-20% a year);
- bull_calm:     above both averages, volatility at most 15%.
"""
from __future__ import annotations

from .strategies import History, realized_vol, ret, sma

REGIMES = ("bull_calm", "bull_volatile", "correction", "bear", "crisis")
LABELS = {
    "bull_calm": "Calm uptrend",
    "bull_volatile": "Nervous uptrend",
    "correction": "Pullback in an uptrend",
    "bear": "Downtrend",
    "crisis": "Crisis (wild daily moves)",
}
CRISIS_VOL = 0.30
CALM_VOL = 0.15
VOL_DAYS = 20


def label(hist: History) -> str | None:
    """The regime after the last completed day; None with under 201 days of SPY history."""
    closes = hist.closes("SPY")
    if len(closes) < 201:
        return None
    vol = realized_vol(closes, VOL_DAYS)
    last, ma50, ma200 = closes[-1], sma(closes, 50), sma(closes, 200)
    if vol > CRISIS_VOL:
        return "crisis"
    if last < ma200:
        return "bear"
    if last < ma50:
        return "correction"
    return "bull_volatile" if vol > CALM_VOL else "bull_calm"


def features(hist: History) -> dict:
    """The figures behind the label, and a few more for the orchestrator's prompt (None when unknown)."""
    def rel(symbol: str, n: int):
        closes = hist.closes(symbol)
        avg = sma(closes, n)
        return round(closes[-1] / avg - 1, 4) if avg else None

    def r(symbol: str, n: int):
        x = ret(hist.closes(symbol), n)
        return None if x is None else round(x, 4)

    spy = hist.closes("SPY")
    vol = realized_vol(spy, VOL_DAYS)
    high = max(spy[-252:]) if spy else None
    return {
        "date": hist.last_date,
        "regime": label(hist),
        "spy_vs_50d": rel("SPY", 50),
        "spy_vs_200d": rel("SPY", 200),
        "spy_vol_20d": None if vol is None else round(vol, 4),
        "spy_from_52w_high": round(spy[-1] / high - 1, 4) if high else None,
        "spy_3m": r("SPY", 63),
        "qqq_vs_200d": rel("QQQ", 200),
        "bonds_3m": r("IEF", 63),   # stocks and bonds falling together (2022) hurt the usual hiding places
        "gold_3m": r("GLD", 63),
    }
