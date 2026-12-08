"""Strategy lab: replays the fixed-rule strategies (bot/strategies.py), the regime switcher and the benchmarks
on past daily prices, with Lucas's fees. Reads market data only: no order, no AI, no cost.

Protocol, fixed on 2026-12-08 before the first run (README, "Strategy lab"):
- Prices: Alpaca daily bars adjusted for splits and dividends, from the first day Alpaca serves (2016) to the
  last completed day. A decision uses closes up to the day before; its orders fill at that day's open.
- Design period: from the first day every strategy and the regime rule can decide, to 2021-12-31.
  Test period: 2022-01-03 to the last day. Each period starts with fresh money; no parameter is tuned.
- Costs: $1 per order + 0.1% of the amount (Lucas's fee model) + 0.05% slippage, at $1,000 and at $10,000.
  Changes under 3% of the portfolio are skipped, as in the live code. Cash earns nothing (BIL is the T-bill ETF).
- Regime switcher: in each regime, the strategy with the best design-period return in that regime; the
  regime is read on the first trading day of each week. Built from the design period only.
- Gates, for Lucas's goal (highest return after costs, falls up to 50% accepted), test period at $1,000:
  a strategy is kept if its total return beats SPY's and its worst fall stays within 50%, or if it beats SPY
  in one of the regimes it is meant for (a specialist, at least 20 days in that regime). The switcher passes
  if it beats the best kept strategy and an equal mix of the kept strategies (all strategies if fewer than 2
  are kept).

Run with:  python -m bot.backtest   (GitHub workflow strategy-backtest; writes docs/data/strategy_backtest.json)
"""
from __future__ import annotations

import json
import math
import os
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from . import accounting, config, regime
from .strategies import BENCHMARKS, CASH_ETF, STRATEGIES, History, Strategy, Targets, all_symbols

TEST_START = "2022-01-01"
DESIGN_END = "2021-12-31"
SLIPPAGE = 0.0005           # 0.05% of each order, on top of the fee
CAPITALS = (1000.0, 10000.0)
MAX_FALL = 0.50             # Lucas: falls up to about 50% accepted
MIN_REGIME_DAYS = 20        # a regime seen fewer days than this says nothing
CHECK_DAYS = ("2020-03-16", "2022-06-16", "2024-02-15")  # crash, bear market, calm rise: labels shown for checking
OUTPUT_PATH = os.environ.get("STRATEGY_BACKTEST_PATH") or "docs/data/strategy_backtest.json"
ORDERS_SHOWN = 12           # first and last orders of each test run, for checking by hand


# --- prices ----------------------------------------------------------------------------------------
@dataclass
class Table:
    """Daily opens and closes on SPY's calendar. A day a symbol did not trade repeats its last close as both
    its open and its close (a trade that day would use that stale price; with all-exchange data these ETFs
    trade every day); None before its first bar."""
    dates: list[str]
    opens: dict[str, list[float | None]]
    closes: dict[str, list[float | None]]

    def history(self, i: int) -> History:
        return History(self.dates, self.closes, i)


def load_table(raw: dict[str, list[dict]]) -> Table:
    """raw: symbol -> daily bars [{t, o, c, ...}] as Alpaca returns them."""
    dates = sorted({b["t"][:10] for b in raw.get("SPY", [])})
    opens, closes = {}, {}
    for symbol, bars in raw.items():
        by_day = {b["t"][:10]: (float(b["o"]), float(b["c"])) for b in bars}
        o_rows, c_rows, last = [], [], None
        for d in dates:
            if d in by_day:
                o, last = by_day[d]
                o_rows.append(o)
                c_rows.append(last)
            else:
                o_rows.append(last)
                c_rows.append(last)
        opens[symbol], closes[symbol] = o_rows, c_rows
    return Table(dates, opens, closes)


def month_start(dates: list[str], i: int) -> bool:
    return i == 0 or dates[i][:7] != dates[i - 1][:7]


def week_start(dates: list[str], i: int) -> bool:
    return i == 0 or (date.fromisoformat(dates[i]).isocalendar()[:2]
                      != date.fromisoformat(dates[i - 1]).isocalendar()[:2])


# --- decisions over time -----------------------------------------------------------------------------
def current_targets(strategy: Strategy, table: Table) -> list[Targets | None]:
    """The targets each strategy holds on each day: decided every day (daily) or on the first trading day of
    each month (monthly), from the closes before that day. None until it can decide."""
    out: list[Targets | None] = []
    last = None
    for i in range(len(table.dates)):
        if strategy.rebalance == "daily" or last is None or month_start(table.dates, i):
            decided = strategy.targets(table.history(i))
            if decided is not None:
                last = decided
        out.append(last)
    return out


def regime_labels(table: Table) -> list[str | None]:
    return [regime.label(table.history(i)) for i in range(len(table.dates))]


def mix_series(series: list[list[Targets | None]]) -> list[Targets | None]:
    """Equal mix of several strategies: the average of their targets, each day."""
    out = []
    for day in zip(*series):
        if any(t is None for t in day):
            out.append(None)
            continue
        mix: Targets = {}
        for t in day:
            for s, w in t.items():
                mix[s] = mix.get(s, 0.0) + w / len(day)
        out.append(mix)
    return out


def switcher_choices(labels: list[str | None], dates: list[str], mapping: dict[str, str]) -> list[str | None]:
    """The strategy the regime switcher follows each day: the one mapped to the regime read on the first
    trading day of each week (or on the first day a regime is known)."""
    out, chosen = [], None
    for i in range(len(dates)):
        if chosen is None or week_start(dates, i):
            chosen = mapping.get(labels[i]) if labels[i] else None
        out.append(chosen)
    return out


def switcher_series(current: dict[str, list[Targets | None]], labels: list[str | None], dates: list[str],
                    mapping: dict[str, str]) -> list[Targets | None]:
    """The regime switcher's targets: those of the strategy it follows that day."""
    return [current[k][i] if k else None for i, k in enumerate(switcher_choices(labels, dates, mapping))]


# --- the simulator --------------------------------------------------------------------------------
@dataclass
class Run:
    values: list[float]           # value at each close, start..end
    orders: list[dict] = field(default_factory=list)
    fees: float = 0.0


def fee(amount: float) -> float:
    return config.FEE_PER_ORDER_USD + (config.FEE_RATE + SLIPPAGE) * amount if amount > 0 else 0.0


def simulate(table: Table, targets: list[Targets | None], start: int, end: int, capital: float) -> Run:
    """Trade `targets` from day `start` to day `end` (included) starting with `capital` in cash. Orders fill at
    the day's open, sells first, never borrowing; a day is traded when its targets differ from the last ones
    traded, and on the first trading day of each month (drift back to the targets)."""
    cash, shares = capital, {}
    run = Run([])
    traded: Targets | None = None
    for i in range(start, end + 1):
        target = targets[i]
        if target is not None and (traded is None or target != traded or month_start(table.dates, i)):
            prices = {s: table.opens[s][i] for s in set(shares) | set(target) if table.opens.get(s)}
            value = cash + sum(q * prices[s] for s, q in shares.items())
            cash = _rebalance(run, table.dates[i], cash, shares, target, prices, value)
            traded = target
        run.values.append(cash + sum(q * table.closes[s][i] for s, q in shares.items()))
    return run


def _rebalance(run: Run, day: str, cash: float, shares: dict, target: Targets, prices: dict, value: float) -> float:
    threshold = max(config.MIN_TRADE_FRACTION * value, 1.0)
    diffs = {}
    for s in sorted(set(shares) | set(target)):
        p = prices.get(s)
        if not p or p <= 0:
            continue  # no price that day: nothing traded in it (a missing target stays cash)
        diffs[s] = target.get(s, 0.0) * value - shares.get(s, 0.0) * p
    for s, diff in sorted(diffs.items(), key=lambda x: x[1]):  # sells first, biggest first
        if diff >= 0:
            continue
        exit_all = target.get(s, 0.0) <= 0
        if not exit_all and -diff < threshold:
            continue
        amount = shares[s] * prices[s] if exit_all else -diff
        cost = fee(amount)
        cash += amount - cost
        run.fees += cost
        run.orders.append({"date": day, "symbol": s, "side": "sell", "amount": round(amount, 2),
                           "price": round(prices[s], 4), "fee": round(cost, 4)})
        if exit_all:
            del shares[s]
        else:
            shares[s] -= amount / prices[s]
    for s, diff in sorted(diffs.items(), key=lambda x: -x[1]):
        if diff <= 0 or diff < threshold:
            continue
        room = (cash - config.FEE_PER_ORDER_USD) / (1 + config.FEE_RATE + SLIPPAGE)
        amount = min(diff, room)
        if amount < 1.0:
            continue
        cost = fee(amount)
        cash -= amount + cost
        run.fees += cost
        shares[s] = shares.get(s, 0.0) + amount / prices[s]
        run.orders.append({"date": day, "symbol": s, "side": "buy", "amount": round(amount, 2),
                           "price": round(prices[s], 4), "fee": round(cost, 4)})
    return cash


# --- figures ----------------------------------------------------------------------------------------
def daily_returns(values: list[float], capital: float) -> list[float]:
    prev = [capital] + values[:-1]
    return [v / p - 1 if p > 0 else 0.0 for v, p in zip(values, prev)]


def metrics(run: Run, capital: float, rf: list[float]) -> dict:
    """rf: the T-bill ETF's daily return on the same days (for the Sharpe ratio)."""
    days = len(run.values)
    end = run.values[-1]
    rets = daily_returns(run.values, capital)
    excess = [r - f for r, f in zip(rets, rf)]
    sd = statistics.stdev(excess) if len(excess) > 1 else 0.0
    return {
        "days": days,
        "end_value": round(end, 2),
        "total_return": round(end / capital - 1, 4),
        "cagr": round((end / capital) ** (252 / days) - 1, 4) if end > 0 and days else None,
        "max_fall": round(accounting.max_drawdown([capital] + run.values), 4),
        "volatility": round(statistics.stdev(rets) * math.sqrt(252), 4) if days > 1 else None,
        "sharpe": round(statistics.mean(excess) / sd * math.sqrt(252), 2) if sd > 0 else None,
        "orders": len(run.orders),
        "fees": round(run.fees, 2),
    }


def by_regime(run: Run, capital: float, labels: list[str | None]) -> dict:
    """Return compounded over the days of each regime (labels: the regime known before each day)."""
    out = {}
    for r, lab in zip(daily_returns(run.values, capital), labels):
        if lab is None:
            continue
        row = out.setdefault(lab, {"days": 0, "growth": 1.0})
        row["days"] += 1
        row["growth"] *= 1 + r
    return {k: {"days": v["days"], "return": round(v["growth"] - 1, 4)} for k, v in out.items()}


def yearly(run: Run, capital: float, dates: list[str]) -> dict:
    """Return of each calendar year (the first and last years are partial)."""
    out, prev = {}, capital
    for i, (d, v) in enumerate(zip(dates, run.values)):
        if i == len(dates) - 1 or dates[i + 1][:4] != d[:4]:
            out[d[:4]] = round(v / prev - 1, 4)
            prev = v
    return out


def weekly_curve(run: Run, dates: list[str]) -> list:
    """Value at the last trading day of each week, for the dashboard's chart."""
    return [[d, round(v, 2)] for i, (d, v) in enumerate(zip(dates, run.values))
            if i == len(dates) - 1 or week_start(dates, i + 1)]


# --- the lab ----------------------------------------------------------------------------------------
def periods(table: Table, labels: list, current: dict) -> tuple[tuple[int, int], tuple[int, int]]:
    """(start, end) indexes of the design and test periods."""
    n = len(table.dates)
    ready = next((i for i in range(n) if labels[i] is not None
                  and all(current[k][i] is not None for k in STRATEGIES)), None)
    test_i = next((i for i in range(n) if table.dates[i] >= TEST_START), None)
    if ready is None or test_i is None or ready >= test_i:
        raise SystemExit("Not enough price history: every strategy must be able to decide before the test period.")
    return (ready, test_i - 1), (test_i, n - 1)


def tbill_returns(table: Table) -> list[float]:
    c = table.closes.get(CASH_ETF) or []
    return [c[i] / c[i - 1] - 1 if i and c[i] and c[i - 1] else 0.0 for i in range(len(table.dates))]


def evaluate(table: Table, series: list, bounds: tuple[int, int], capital: float, labels: list, rf: list) -> dict:
    start, end = bounds
    run = simulate(table, series, start, end, capital)
    dates = table.dates[start:end + 1]
    return {"run": run, "dates": dates, "metrics": metrics(run, capital, rf[start:end + 1]),
            "by_regime": by_regime(run, capital, labels[start:end + 1]), "yearly": yearly(run, capital, dates)}


def switcher_map(design: dict[str, dict]) -> dict[str, str]:
    """Regime -> the strategy of `design` (key -> design-period result) with the best return in that regime
    (seen at least MIN_REGIME_DAYS); the best design-period strategy overall for a regime seen less."""
    keys = sorted(design)
    overall = max(keys, key=lambda k: design[k]["metrics"]["total_return"])
    mapping = {}
    for r in regime.REGIMES:
        rows = [(design[k]["by_regime"][r]["return"], k) for k in keys
                if design[k]["by_regime"].get(r, {}).get("days", 0) >= MIN_REGIME_DAYS]
        mapping[r] = max(rows)[1] if rows else overall
    return mapping


def _pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def verdict(key: str, test: dict, spy: dict, bills: dict) -> dict:
    """The gate for one strategy, on the test period at $1,000: a worst fall within 50%, and a total return
    above both SPY's and T-bills' (all-round), or above both in a market condition it is meant for, seen at
    least MIN_REGIME_DAYS days (specialist). Beating SPY alone in a downtrend is no merit: T-bills do."""
    m = test["metrics"]
    if m["max_fall"] > MAX_FALL:
        return {"kept": False, "as": None, "why": f"worst fall {_pct(-m['max_fall'])}, beyond the 50% accepted"}
    spy_total, bills_total = spy["metrics"]["total_return"], bills["metrics"]["total_return"]
    if m["total_return"] > max(spy_total, bills_total):
        return {"kept": True, "as": "all-round",
                "why": f"{_pct(m['total_return'])} against SPY {_pct(spy_total)} and T-bills {_pct(bills_total)} "
                       f"after fees, worst fall {_pct(-m['max_fall'])}"}

    def in_regime(result: dict, r: str) -> float:
        return result["by_regime"].get(r, {}).get("return", -math.inf)

    wins = [r for r in STRATEGIES[key].regimes
            if test["by_regime"].get(r, {}).get("days", 0) >= MIN_REGIME_DAYS
            and in_regime(test, r) > max(in_regime(spy, r), in_regime(bills, r))]
    if wins:
        return {"kept": True, "as": "specialist", "regimes": wins,
                "why": "beats SPY and T-bills in " + ", ".join(
                    f"{regime.LABELS[r].lower()} ({_pct(in_regime(test, r))} against SPY "
                    f"{_pct(in_regime(spy, r))}, T-bills {_pct(in_regime(bills, r))})" for r in wins)}
    return {"kept": False, "as": None,
            "why": f"{_pct(m['total_return'])} against SPY {_pct(spy_total)} and T-bills {_pct(bills_total)}, "
                   "and not above both in the conditions it is meant for"}


def run_lab(table: Table) -> dict:
    """Every strategy, benchmark, the equal mix and the regime switcher on both periods. Pure: no network."""
    labels = regime_labels(table)
    candidates = {**STRATEGIES, **BENCHMARKS}
    current = {k: current_targets(s, table) for k, s in candidates.items()}
    design_b, test_b = periods(table, labels, current)
    rf = tbill_returns(table)
    small = CAPITALS[0]

    results: dict[str, dict] = {}
    for k in candidates:
        results[k] = {p: {c: evaluate(table, current[k], b, c, labels, rf) for c in CAPITALS}
                      for p, b in (("design", design_b), ("test", test_b))}

    verdicts = {k: verdict(k, results[k]["test"][small], results["spy_hold"]["test"][small],
                           results["bills_hold"]["test"][small]) for k in STRATEGIES}
    kept = [k for k in STRATEGIES if verdicts[k]["kept"]]
    mix_keys = kept if len(kept) >= 2 else sorted(STRATEGIES)
    current["mix"] = mix_series([current[k] for k in mix_keys])
    mapping = switcher_map({k: results[k]["design"][small] for k in STRATEGIES})
    choices = switcher_choices(labels, table.dates, mapping)
    current["switcher"] = [current[k][i] if k else None for i, k in enumerate(choices)]
    for k in ("mix", "switcher"):
        results[k] = {p: {c: evaluate(table, current[k], b, c, labels, rf) for c in CAPITALS}
                      for p, b in (("design", design_b), ("test", test_b))}

    def total(k: str) -> float:
        return results[k]["test"][small]["metrics"]["total_return"]

    sw = results["switcher"]["test"][small]["metrics"]
    bar_keys = [max(kept, key=total)] if kept else ["spy_hold"]
    bar_keys.append("mix")
    passes = sw["max_fall"] <= MAX_FALL and all(sw["total_return"] > total(k) for k in bar_keys)
    switcher_verdict = {
        "passes": passes,
        "why": f"switcher {_pct(sw['total_return'])} (worst fall {_pct(-sw['max_fall'])}) against "
               + ", ".join(f"{_label(k)} {_pct(total(k))}" for k in bar_keys),
    }

    n = len(table.dates)
    last = table.history(n)
    portfolios = {}
    for k, per in results.items():
        meta = candidates.get(k)
        portfolios[k] = {
            "label": _label(k),
            "kind": "strategy" if k in STRATEGIES else "benchmark" if k in BENCHMARKS else k,
            "rule": meta.rule if meta else (
                "Equal mix of: " + ", ".join(_label(x) for x in mix_keys) if k == "mix" else
                "In each market condition, the strategy that did best in it in the design period; the condition "
                "is read on the first trading day of each week."),
            "source": meta.source if meta else "",
            "regimes": list(meta.regimes) if meta else [],
            "design": {str(int(c)): per["design"][c]["metrics"] for c in CAPITALS},
            "test": {str(int(c)): per["test"][c]["metrics"] for c in CAPITALS},
            "by_regime": {p: per[p][small]["by_regime"] for p in ("design", "test")},
            "yearly": {**per["design"][small]["yearly"], **{f"{y} (test)": v for y, v in per["test"][small]["yearly"].items()}},
            "curve": {p: weekly_curve(per[p][small]["run"], per[p][small]["dates"]) for p in ("design", "test")},
            "orders_test": _sample(per["test"][small]["run"].orders),
            "verdict": verdicts.get(k),
            "holds": {s: round(w, 4) for s, w in (current[k][-1] or {}).items()},  # on the last day
        }
    return {
        "periods": {"design": [table.dates[design_b[0]], table.dates[design_b[1]]],
                    "test": [table.dates[test_b[0]], table.dates[test_b[1]]]},
        "regime_days": {p: _count(labels[b[0]:b[1] + 1]) for p, b in (("design", design_b), ("test", test_b))},
        "regime_checks": [{"date": d, "regime": labels[table.dates.index(d)]} for d in CHECK_DAYS if d in table.dates],
        "last_day": table.dates[-1],
        "regime_now": regime.features(last),   # after the last close
        "switcher_map": mapping,
        "switcher_now": choices[-1],           # the strategy it followed on the last day, as "holds"
        "kept": kept,
        "switcher_verdict": switcher_verdict,
        "variants_tried": len(STRATEGIES),
        "portfolios": portfolios,
    }


def _label(k: str) -> str:
    if k in STRATEGIES:
        return STRATEGIES[k].label
    if k in BENCHMARKS:
        return BENCHMARKS[k].label
    return {"mix": "Equal mix", "switcher": "Regime switcher"}.get(k, k)


def _sample(orders: list[dict]) -> list[dict]:
    return orders if len(orders) <= 2 * ORDERS_SHOWN else orders[:ORDERS_SHOWN] + orders[-ORDERS_SHOWN:]


def _count(labels: list) -> dict:
    out = {}
    for lab in labels:
        if lab:
            out[lab] = out.get(lab, 0) + 1
    return out


# --- running it on GitHub --------------------------------------------------------------------------------
def fetch_bars(broker, symbols: list[str], start: str, end: str, adjustment: str = "all") -> tuple[dict, str]:
    """Daily bars; adjustment "all" (splits and dividends, as an investor earns) or "split" (no dividends)."""
    from .alpaca import AlpacaError

    feed = config.BARS_FEED
    try:
        return broker.bars(symbols, "1Day", start, end, feed, adjustment=adjustment), feed
    except AlpacaError as e:
        if feed == "iex" or not any(k in str(e) for k in ("403", "subscription", "permit")):
            raise
        return broker.bars(symbols, "1Day", start, end, "iex", adjustment=adjustment), "iex"


def main() -> None:
    from .alpaca import AlpacaPaper

    broker = AlpacaPaper(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
    symbols = all_symbols()
    today = datetime.now(timezone.utc).date().isoformat()
    raw, feed = fetch_bars(broker, symbols, "2015-01-01T00:00:00Z", today + "T00:00:00Z")
    missing = [s for s in symbols if not raw.get(s)]
    if missing:
        raise SystemExit(f"No prices for {', '.join(missing)}: the lab needs every symbol.")
    table = load_table(raw)
    lab = run_lab(table)
    lab = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "data": {"first_day": table.dates[0], "last_day": table.dates[-1], "days": len(table.dates),
                    "feed": feed, "adjusted": "splits and dividends",
                    "first_bar": {s: raw[s][0]["t"][:10] for s in symbols}},
           "costs": {"fee_per_order_usd": config.FEE_PER_ORDER_USD, "fee_rate": config.FEE_RATE,
                     "slippage": SLIPPAGE, "min_trade_fraction": config.MIN_TRADE_FRACTION,
                     "capitals": list(CAPITALS)},
           **lab}
    path = Path(OUTPUT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(lab, separators=(",", ":")))
    print(f"Prices {table.dates[0]} to {table.dates[-1]} ({feed}). Design {lab['periods']['design']}, "
          f"test {lab['periods']['test']}.")
    for k, p in lab["portfolios"].items():
        t = p["test"]["1000"]
        v = p["verdict"]
        print(f"- {p['label']}: test {_pct(t['total_return'])}, worst fall {_pct(-t['max_fall'])}, "
              f"{t['orders']} orders, fees ${t['fees']:.2f}" + (f" -> {'KEPT' if v['kept'] else 'dropped'}: {v['why']}"
                                                                  if v else ""))
    print(f"Switcher map: {lab['switcher_map']}. {'PASSES' if lab['switcher_verdict']['passes'] else 'FAILS'}: "
          f"{lab['switcher_verdict']['why']}")


if __name__ == "__main__":
    main()
