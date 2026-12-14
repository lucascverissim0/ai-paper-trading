"""Strategy search (since 2026-12-14): more rules without AI, tested like the strategy lab's, results apart.

Lucas asked (2026-12-14) for something profitable without AI where AI is not needed: swing trading, leverage or
machine learning. The candidates below were fixed on 2026-12-14, before any run. Each is a published rule with
its published settings, or a model whose settings are fixed here; nothing is tuned on results.

- Turn of the month: SPY from the open of the last trading day of each month to the open of the 4th trading day
  of the next month (the last day and the first 3 days), cash in between. Lakonishok and Smidt (1988); McConnell
  and Xu (2008), "Equity returns at the turn of the month": from 1926 to 2005 the whole US stock premium came on
  those 4 days. The papers measure close to close (from the close of the second-last day); trading at the open is
  the nearest the lab's simulator can do.
- Turn of the month x2: the same days in SSO (twice the daily move of the S&P 500).
- Machine learning x2: a logistic regression on 10 price figures of SPY, bonds (IEF) and gold (GLD) estimates
  each week the chance that SPY beats T-bills over the next 5 trading days. Above 50%: SSO; else T-bills (BIL).
  Decided on the first trading day of each week, from closes before that day. The model is fitted again on the
  first trading day of each year, only on weeks whose 5-day result was already known; it needs 40 such weeks.

Why there is no day-trading candidate: at $1,000, with $1 per order + 0.1% + 0.05% slippage, one round trip of
the whole account costs about $5, 0.5% of the account, so a round trip every trading day costs more than 100% a
year. The day-trading test of November 2026 lost 95% with these fees (README, "Day trading side").

Same prices, fees, simulator and test period as the strategy lab (bot/backtest.py). The design period starts on
the first day every candidate can decide (early 2018: the model needs 40 weeks of known results). Gate, test period
at $1,000: a worst fall within 50%, and a total return above both SPY's and T-bills' (BIL held).

The results go to docs/data/strategy_search.json, never to the lab's file: the orchestrator does not change. A
candidate that passes goes to the orchestrator only if Lucas decides so.

Honest limits: the test period (2022 to today) was already used for the lab's 10 rules; with these 3, 13 rules
have been tried on it, and the best of 13 always looks better than its future.

Run with:  python -m bot.search   (GitHub workflow strategy-search; writes docs/data/strategy_search.json)
"""
from __future__ import annotations

import json
import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import backtest, config
from .backtest import CAPITALS, MAX_FALL, TEST_START, Table
from .strategies import (BENCHMARKS, CASH_ETF, STRATEGIES, History, Strategy, Targets, realized_vol, ret, sma)

OUTPUT_PATH = os.environ.get("STRATEGY_SEARCH_PATH") or "docs/data/strategy_search.json"
TOM_AFTER = 3              # trading days held at the start of a month, after its previous month's last day

ML_HORIZON = 5             # the label: SPY beats T-bills over the next 5 trading days
ML_MIN_SAMPLES = 40        # weekly results needed before the first model (about 9 months)
ML_L2 = 1.0                # ridge penalty on the standardised weights (not on the intercept)
ML_STEPS = 500             # gradient-descent steps
ML_RATE = 0.5              # gradient-descent step size
ML_WARMUP = 253            # closes needed for the 12-month figure
ML_FEATURES = ("SPY 1 week", "SPY 1 month", "SPY 3 months", "SPY 6 months", "SPY 12 months",
               "SPY vs 50-day average", "SPY vs 200-day average", "SPY volatility 20 days",
               "bonds (IEF) 1 month", "gold (GLD) 1 month")
MONTHLY_TARGET = 0.05      # Lucas's wish (2026-12-14): 5% a month, shown for every candidate
REFERENCES = ("spy_hold", "qqq_hold", "bills_hold", "sp500_x2", "nasdaq_trend", "nasdaq_x2")


# --- turn of the month ----------------------------------------------------------------------------------
def _last_day_of_month(dates: list[str], i: int) -> bool:
    """Is trading day i the last of its month? From the trading calendar (published in advance, not a price);
    past the calendar's end, from the next weekday."""
    if i + 1 < len(dates):
        return dates[i + 1][:7] != dates[i][:7]
    d = date.fromisoformat(dates[i]) + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d.isoformat()[:7] != dates[i][:7]


def tom_window(dates: list[str], i: int) -> bool:
    """Is trading day i one of the turn-of-the-month days (the last of a month or the first 3 of a month)?"""
    if _last_day_of_month(dates, i):
        return True
    earlier = 0
    j = i - 1
    while j >= 0 and dates[j][:7] == dates[i][:7]:
        earlier += 1
        j -= 1
    return earlier < TOM_AFTER


def _tom(hold: str):
    def decide(hist: History) -> Targets | None:
        if hist.upto >= len(hist.dates):
            return None  # today's date is unknown
        return {hold: 1.0} if tom_window(hist.dates, hist.upto) else {}
    return decide


# --- machine learning ---------------------------------------------------------------------------------
def _known(hist: History, symbol: str) -> list[float | None]:
    """Closes of `symbol` up to the last completed day, on the shared calendar (None before its first bar)."""
    return list((hist._closes.get(symbol) or [])[:hist.upto])


def ml_features(hist: History) -> list[float] | None:
    """The model's 10 figures from the closes before today; None when one is unknown."""
    spy, ief, gld = hist.closes("SPY"), hist.closes("IEF"), hist.closes("GLD")
    if len(spy) < ML_WARMUP or len(ief) < 22 or len(gld) < 22:
        return None
    ma50, ma200 = sma(spy, 50), sma(spy, 200)
    row = [ret(spy, 5), ret(spy, 21), ret(spy, 63), ret(spy, 126), ret(spy, 252),
           spy[-1] / ma50 - 1 if ma50 else None, spy[-1] / ma200 - 1 if ma200 else None,
           realized_vol(spy, 20), ret(ief, 21), ret(gld, 21)]
    return None if any(x is None for x in row) else [float(x) for x in row]


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z)) if z >= 0 else math.exp(z) / (1.0 + math.exp(z))


def fit_logistic(rows: list[list[float]], labels: list[int]) -> dict:
    """Ridge logistic regression by plain gradient descent on standardised figures. Deterministic."""
    k, n = len(rows[0]), len(rows)
    mean = [sum(r[j] for r in rows) / n for j in range(k)]
    std = [math.sqrt(sum((r[j] - mean[j]) ** 2 for r in rows) / n) or 1.0 for j in range(k)]
    z = [[(r[j] - mean[j]) / std[j] for j in range(k)] for r in rows]
    w, b = [0.0] * k, 0.0
    for _ in range(ML_STEPS):
        gw, gb = [0.0] * k, 0.0
        for x, y in zip(z, labels):
            err = _sigmoid(b + sum(wj * xj for wj, xj in zip(w, x))) - y
            gb += err
            for j in range(k):
                gw[j] += err * x[j]
        w = [wj - ML_RATE * (g + ML_L2 * wj) / n for wj, g in zip(w, gw)]
        b -= ML_RATE * gb / n
    return {"mean": mean, "std": std, "w": w, "b": b, "samples": n}


def predict(model: dict, row: list[float]) -> float:
    z = [(x - m) / s for x, m, s in zip(row, model["mean"], model["std"])]
    return _sigmoid(model["b"] + sum(w * x for w, x in zip(model["w"], z)))


def _week_first(dates: list[str], i: int) -> int:
    while i > 0 and not backtest.week_start(dates, i):
        i -= 1
    return i


def _year_first(dates: list[str], i: int) -> int:
    while i > 0 and dates[i - 1][:4] == dates[i][:4]:
        i -= 1
    return i


class WeeklyModel:
    """The machine-learning rule. Pure and deterministic: the decision of day i depends only on closes before
    the first trading day of i's week; the model of a year only on weeks whose result was known before that
    year's first trading day. Caches figures and models: one object per price table."""

    def __init__(self, hold: str):
        self.hold = hold
        self._features: dict[tuple, list[float] | None] = {}
        self._models: dict[tuple, dict | None] = {}

    def _row(self, hist: History, i: int) -> list[float] | None:
        key = (id(hist._closes), i)
        if key not in self._features:
            self._features[key] = ml_features(History(hist.dates, hist._closes, i))
        return self._features[key]

    def _label(self, hist: History, j: int) -> int | None:
        """1 if SPY beat T-bills from the close before week start j to ML_HORIZON trading days later."""
        spy, bills = _known(hist, "SPY"), _known(hist, CASH_ETF)
        a, z = j - 1, j - 1 + ML_HORIZON
        if a < 0 or z >= len(spy) or z >= len(bills) or None in (spy[a], spy[z], bills[a], bills[z]):
            return None
        if spy[a] <= 0 or bills[a] <= 0:
            return None
        return int(spy[z] / spy[a] > bills[z] / bills[a])

    def model(self, hist: History, y0: int) -> dict | None:
        """The model used from trading day y0 (a year's first trading day), fitted on what was known before."""
        key = (id(hist._closes), y0)
        if key not in self._models:
            known = History(hist.dates, hist._closes, y0)
            rows, labels = [], []
            for j in range(1, y0):
                if not backtest.week_start(hist.dates, j) or j - 1 + ML_HORIZON > y0 - 1:
                    continue
                row, label = self._row(hist, j), self._label(known, j)
                if row is not None and label is not None:
                    rows.append(row)
                    labels.append(label)
            ok = len(rows) >= ML_MIN_SAMPLES and 0 < sum(labels) < len(labels)
            self._models[key] = fit_logistic(rows, labels) if ok else None
        return self._models[key]

    def __call__(self, hist: History) -> Targets | None:
        if hist.upto >= len(hist.dates):
            return None
        w = _week_first(hist.dates, hist.upto)
        row = self._row(hist, w)
        model = self.model(hist, _year_first(hist.dates, w))
        if row is None or model is None:
            return None
        return {self.hold: 1.0} if predict(model, row) > 0.5 else {CASH_ETF: 1.0}


# --- the candidates -------------------------------------------------------------------------------------
TOM_SOURCE = ("Lakonishok and Smidt (1988); McConnell and Xu, Equity Returns at the Turn of the Month (2008): "
              "the last trading day of a month and the first 3 of the next")
ML_SOURCE = ("Logistic regression with settings fixed on 2026-12-14 before any run (10 price figures, ridge 1.0, "
             "refitted each January on known weeks only)")


def candidates() -> dict[str, Strategy]:
    """New objects each time: the model caches belong to one run."""
    return {s.key: s for s in (
        Strategy("tom_spy", "Turn of the month", "SPY on the last trading day of each month and the first 3 of the "
                 "next (bought at the open of the last day, sold at the open of the 4th), cash on the other days.",
                 TOM_SOURCE, (), "daily", ("SPY",), _tom("SPY"), 0),
        Strategy("tom_x2", "Turn of the month x2", "SSO (twice the daily move of the S&P 500) on the same days, "
                 "cash on the other days.", TOM_SOURCE + "; with a 2x fund (not in the papers)", (), "daily",
                 ("SSO",), _tom("SSO"), 0),
        Strategy("ml_x2", "Machine learning x2", "Each week a logistic regression on 10 price figures of SPY, bonds "
                 "and gold estimates the chance that SPY beats T-bills over the next 5 days: above 50%, SSO; "
                 "else T-bills (BIL).", ML_SOURCE, (), "daily", ("SPY", "IEF", "GLD", "SSO", CASH_ETF),
                 WeeklyModel("SSO"), ML_WARMUP),
    )}


def search_symbols() -> list[str]:
    out = {"SPY", "IEF", "GLD", "QQQ", CASH_ETF}
    for s in candidates().values():
        out.update(s.symbols)
    for k in REFERENCES:
        out.update({**STRATEGIES, **BENCHMARKS}[k].symbols)
    return sorted(out)


# --- the search ------------------------------------------------------------------------------------------
def monthly(run, capital: float, dates: list[str]) -> dict:
    """Each calendar month's return (the first and last months are partial), and Lucas's 5% target."""
    rets, prev = [], capital
    for i, (d, v) in enumerate(zip(dates, run.values)):
        if i == len(dates) - 1 or dates[i + 1][:7] != d[:7]:
            rets.append(v / prev - 1)
            prev = v
    n = len(rets)
    return {"months": n,
            "average": round(sum(rets) / n, 4) if n else None,
            "up": sum(1 for r in rets if r > 0),
            "at_least_5pct": sum(1 for r in rets if r >= MONTHLY_TARGET),
            "worst": round(min(rets), 4) if n else None,
            "best": round(max(rets), 4) if n else None}


def verdict(test: dict, spy: dict, bills: dict) -> dict:
    """The gate, test period at $1,000: a worst fall within 50%, and a total return above SPY's and T-bills'."""
    m = test["metrics"]
    spy_total, bills_total = spy["metrics"]["total_return"], bills["metrics"]["total_return"]
    text = (f"{backtest._pct(m['total_return'])} against SPY {backtest._pct(spy_total)} and T-bills "
            f"{backtest._pct(bills_total)} after fees, worst fall {backtest._pct(-m['max_fall'])}")
    if m["max_fall"] > MAX_FALL:
        return {"passes": False, "why": text + ", beyond the 50% accepted"}
    return {"passes": m["total_return"] > max(spy_total, bills_total), "why": text}


def run_search(table: Table) -> dict:
    """Every candidate and reference on the design and test periods. Pure: no network."""
    new = candidates()
    every = {**new, **{k: {**STRATEGIES, **BENCHMARKS}[k] for k in REFERENCES}}
    labels = backtest.regime_labels(table)
    current = {k: backtest.current_targets(s, table) for k, s in every.items()}
    n = len(table.dates)
    ready = next((i for i in range(n) if all(current[k][i] is not None for k in every)), None)
    test_i = next((i for i in range(n) if table.dates[i] >= TEST_START), None)
    if ready is None or test_i is None or ready >= test_i:
        raise SystemExit("Not enough price history: every candidate must be able to decide before the test period.")
    bounds = {"design": (ready, test_i - 1), "test": (test_i, n - 1)}
    rf = backtest.tbill_returns(table)
    small = CAPITALS[0]
    results = {k: {p: {c: backtest.evaluate(table, current[k], b, c, labels, rf) for c in CAPITALS}
                   for p, b in bounds.items()} for k in every}
    portfolios = {}
    for k, s in every.items():
        per = results[k]
        portfolios[k] = {
            "label": s.label,
            "kind": "candidate" if k in new else "reference",
            "rule": s.rule,
            "source": s.source,
            "design": {str(int(c)): per["design"][c]["metrics"] for c in CAPITALS},
            "test": {str(int(c)): per["test"][c]["metrics"] for c in CAPITALS},
            "yearly": {**per["design"][small]["yearly"],
                       **{f"{y} (test)": v for y, v in per["test"][small]["yearly"].items()}},
            "monthly_test": monthly(per["test"][small]["run"], small, per["test"][small]["dates"]),
            "curve": {p: backtest.weekly_curve(per[p][small]["run"], per[p][small]["dates"]) for p in bounds},
            "orders_test": backtest._sample(per["test"][small]["run"].orders),
            "verdict": verdict(per["test"][small], results["spy_hold"]["test"][small],
                               results["bills_hold"]["test"][small]) if k in new else None,
            "holds": {sym: round(w, 4) for sym, w in (current[k][-1] or {}).items()},
        }
    return {
        "periods": {p: [table.dates[b[0]], table.dates[b[1]]] for p, b in bounds.items()},
        "last_day": table.dates[-1],
        "passed": [k for k in new if portfolios[k]["verdict"]["passes"]],
        "variants_tried_total": len(STRATEGIES) + len(new),
        "ml_features": list(ML_FEATURES),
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
                    "feed": feed, "adjusted": "splits and dividends"},
           "costs": {"fee_per_order_usd": config.FEE_PER_ORDER_USD, "fee_rate": config.FEE_RATE,
                     "slippage": backtest.SLIPPAGE, "min_trade_fraction": config.MIN_TRADE_FRACTION,
                     "capitals": list(CAPITALS)},
           **out}
    path = Path(OUTPUT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, separators=(",", ":")))
    print(f"Prices {table.dates[0]} to {table.dates[-1]} ({feed}). Design {out['periods']['design']}, "
          f"test {out['periods']['test']}. Rules tried on this test period: {out['variants_tried_total']}.")
    for k, p in out["portfolios"].items():
        t, t10, mo = p["test"]["1000"], p["test"]["10000"], p["monthly_test"]
        v = p["verdict"]
        print(f"- {p['label']}: test {backtest._pct(t['total_return'])} at $1,000 "
              f"({backtest._pct(t10['total_return'])} at $10,000), worst fall {backtest._pct(-t['max_fall'])}, "
              f"{t['orders']} orders, fees ${t['fees']:.2f}; average month {backtest._pct(mo['average'])}, "
              f"{mo['up']} of {mo['months']} months up, {mo['at_least_5pct']} at +5% or more; yearly "
              + ", ".join(f"{y} {backtest._pct(r)}" for y, r in p["yearly"].items())
              + (f" -> {'PASSES' if v['passes'] else 'fails'}: {v['why']}" if v else ""))


if __name__ == "__main__":
    main()
