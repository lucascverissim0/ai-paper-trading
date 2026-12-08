"""Offline tests of the strategy lab: strategies, regime rule, simulator, gates. Made-up prices, no network.

Run with:  python3 -m unittest tests.test_strategies
"""
from __future__ import annotations

import json
import math
import random
import statistics
import unittest
from datetime import date, timedelta

from bot import backtest, config, regime, strategies
from bot.backtest import Run, Table
from bot.strategies import History


def business_days(start: str, n: int) -> list[str]:
    out, d = [], date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def growth(n: int, daily: float, start: float = 100.0) -> list[float]:
    return [start * (1 + daily) ** i for i in range(n)]


def then(series: list[float], daily: float, n: int) -> list[float]:
    out = list(series)
    for _ in range(n):
        out.append(out[-1] * (1 + daily))
    return out


def alternating(series: list[float], up: float, down: float, n: int) -> list[float]:
    out = list(series)
    for i in range(n):
        out.append(out[-1] * (1 + (up if i % 2 == 0 else down)))
    return out


def hist(series: dict[str, list[float]], upto: int | None = None) -> History:
    n = max(len(v) for v in series.values())
    dates = business_days("2018-01-01", n)
    closes = {s: [None] * (n - len(v)) + list(v) for s, v in series.items()}
    return History(dates, closes, n if upto is None else upto)


def table(series: dict[str, list[float]], start: str = "2018-01-01") -> Table:
    """Opens at the previous close (the first open at the first close)."""
    n = len(series["SPY"])
    return Table(business_days(start, n), {s: [v[0]] + v[:-1] for s, v in series.items()},
                 {s: list(v) for s, v in series.items()})


def random_walks(symbols, n: int, seed: int = 7) -> dict[str, list[float]]:
    rng = random.Random(seed)
    out = {}
    for s in symbols:
        price, rows = 50 + 100 * rng.random(), []
        drift = rng.uniform(-0.0004, 0.0009)
        for _ in range(n):
            price *= 1 + drift + rng.gauss(0, 0.012)
            rows.append(price)
        out[s] = rows
    return out


class IndicatorTest(unittest.TestCase):
    def test_sma_ret_trend(self):
        self.assertEqual(strategies.sma([1, 2, 3, 4], 2), 3.5)
        self.assertIsNone(strategies.sma([1, 2], 3))
        self.assertAlmostEqual(strategies.ret([100, 105, 110], 2), 0.10)
        self.assertIsNone(strategies.ret([100, 110], 2))
        self.assertTrue(strategies.above_trend([1, 2, 3], 3))
        self.assertFalse(strategies.above_trend([3, 2, 1], 3))
        self.assertIsNone(strategies.above_trend([1, 2], 3))

    def test_rsi(self):
        self.assertEqual(strategies.rsi([1, 2, 3, 4]), 100.0)
        self.assertEqual(strategies.rsi([4, 3, 2, 1]), 0.0)
        self.assertAlmostEqual(strategies.rsi([1, 2, 1]), 50.0)
        # seed gain (1 + 1) / 2 = 1, loss 0; then a fall of 1: gain 0.5, loss 0.5 -> 50
        self.assertAlmostEqual(strategies.rsi([10, 11, 12, 11]), 50.0)
        # seed gain 1, loss 0; a fall of 3: gain 0.5, loss 1.5 -> 100 - 100 / (1 + 1/3) = 25
        self.assertAlmostEqual(strategies.rsi([10, 11, 12, 9]), 25.0)
        self.assertIsNone(strategies.rsi([1, 2]))

    def test_realized_vol(self):
        closes = alternating([100.0], 0.01, -0.01, 20)
        rets = [b / a - 1 for a, b in zip(closes, closes[1:])]
        self.assertAlmostEqual(strategies.realized_vol(closes, 20), statistics.stdev(rets) * math.sqrt(252))
        self.assertAlmostEqual(strategies.realized_vol(growth(30, 0.001), 20), 0.0, places=9)
        self.assertIsNone(strategies.realized_vol([1, 2, 3], 20))

    def test_history_hides_today_and_later(self):
        h = hist({"AAA": [1.0, 2.0, 3.0, 4.0], "NEW": [5.0, 6.0]}, upto=3)
        self.assertEqual(h.closes("AAA"), [1.0, 2.0, 3.0])
        self.assertEqual(h.closes("NEW"), [5.0])          # listed later: nothing before its first bar
        self.assertEqual(h.closes("NONE"), [])
        self.assertEqual(h.last_date, h.dates[2])


class StrategyTest(unittest.TestCase):
    def test_trend_strategies(self):
        up, down = growth(250, 0.002), then(growth(250, 0.002), -0.01, 60)
        for fn, signal, hold in ((strategies.sp500_trend, "SPY", "SPY"), (strategies.sp500_x2, "SPY", "SSO"),
                                 (strategies.sp500_x3, "SPY", "UPRO"), (strategies.nasdaq_trend, "QQQ", "QQQ"),
                                 (strategies.nasdaq_x2, "QQQ", "QLD"), (strategies.nasdaq_x3, "QQQ", "TQQQ")):
            other = "QQQ" if signal == "SPY" else "SPY"   # the other index never matters
            self.assertEqual(fn(hist({signal: up, other: down})), {hold: 1.0})
            self.assertEqual(fn(hist({signal: down, other: up})), {"BIL": 1.0})
            self.assertIsNone(fn(hist({signal: up[:199], other: up})))

    def test_dual_momentum(self):
        bills = growth(260, 0.0001)
        self.assertEqual(strategies.dual_momentum(hist({"SPY": growth(260, 0.001), "EFA": growth(260, 0.0005),
                                                        "BIL": bills})), {"SPY": 1.0})
        self.assertEqual(strategies.dual_momentum(hist({"SPY": growth(260, 0.001), "EFA": growth(260, 0.002),
                                                        "BIL": bills})), {"EFA": 1.0})
        self.assertEqual(strategies.dual_momentum(hist({"SPY": growth(260, -0.001), "EFA": growth(260, 0.002),
                                                        "BIL": bills})), {"AGG": 1.0})   # US below T-bills
        self.assertIsNone(strategies.dual_momentum(hist({"SPY": growth(252, 0.001), "EFA": growth(260, 0.001),
                                                         "BIL": bills})))

    def test_sector_rotation(self):
        series = {s: growth(250, 0.0001 * (i + 1)) for i, s in enumerate(strategies.ROTATION)}
        top3 = sorted(strategies.ROTATION, key=lambda s: strategies.ROTATION.index(s))[-3:]
        self.assertEqual(strategies.sector_rotation(hist(series)), {s: 1 / 3 for s in top3})
        for s in top3[1:]:   # two of the three strongest fall below their 200-day average
            series[s] = then(growth(220, 0.003), -0.02, 30)
        self.assertEqual(strategies.sector_rotation(hist(series)),   # the next strongest fill the slots
                         {"XLY": 1 / 3, "XLV": 1 / 3, "XLU": 1 / 3})
        for s in strategies.ROTATION:
            series[s] = then(growth(220, 0.003), -0.02, 30)
        self.assertEqual(strategies.sector_rotation(hist(series)), {"BIL": 1.0})
        series["XLB"] = growth(150, 0.001)
        self.assertIsNone(strategies.sector_rotation(hist(series)))   # one candidate without its history

    def test_sector_rotation_ranks_first_then_filters(self):
        series = {s: growth(250, 0.0001 * (i + 1)) for i, s in enumerate(strategies.ROTATION)}
        # XLB: the best 6 months (+87%) after a crash, still below its 200-day average: its third goes to T-bills
        series["XLB"] = [400.0] * 100 + [100.0] * 24 + growth(126, 0.005)
        closes = series["XLB"]
        self.assertGreater(strategies.ret(closes, 126), 0.8)
        self.assertFalse(strategies.above_trend(closes))
        self.assertEqual(strategies.sector_rotation(hist(series)), {"BIL": 1 / 3, "TLT": 1 / 3, "GLD": 1 / 3})

    def test_sector_rotation_fills_empty_slots_with_bills(self):
        series = {s: then(growth(220, 0.003), -0.02, 30) for s in strategies.ROTATION}
        series["GLD"] = growth(250, 0.001)
        self.assertEqual(strategies.sector_rotation(hist(series)), {"GLD": 1 / 3, "BIL": 2 / 3})

    def test_mean_reversion_entry_hold_exit(self):
        base = growth(250, 0.001)
        dip = then(base, -0.02, 1)
        self.assertTrue(strategies._mr_in_position(dip))          # 2-day RSI under 10, above the 200-day average
        self.assertFalse(strategies._mr_in_position(base))        # no dip, no position
        deeper = then(dip, -0.01, 1)
        self.assertTrue(strategies._mr_in_position(deeper))       # still under the 5-day average: held
        rebound = deeper + [max(deeper[-5:]) * 1.01]
        self.assertFalse(strategies._mr_in_position(rebound))     # first close above the 5-day average: sold
        self.assertEqual(strategies.mean_reversion(hist({"SPY": dip, "QQQ": then(base, 0.001, 1)})), {"SPY": 0.5})
        self.assertEqual(strategies.mean_reversion(hist({"SPY": dip, "QQQ": dip})), {"SPY": 0.5, "QQQ": 0.5})
        self.assertEqual(strategies.mean_reversion(hist({"SPY": base, "QQQ": base})), {})
        self.assertIsNone(strategies.mean_reversion(hist({"SPY": base[:200], "QQQ": base[:200]})))

    def test_mean_reversion_needs_the_uptrend(self):
        falling = then(growth(250, 0.001), -0.004, 120)   # long below the 200-day average
        self.assertFalse(strategies._mr_in_position(then(falling, -0.02, 1)))

    def test_defensive(self):
        up, down = growth(250, 0.001), then(growth(200, 0.001), -0.01, 50)
        self.assertEqual(strategies.defensive(hist({"IEF": up, "GLD": down})), {"IEF": 0.5, "BIL": 0.5})
        self.assertEqual(strategies.defensive(hist({"IEF": down, "GLD": down})), {"BIL": 1.0})
        self.assertEqual(strategies.defensive(hist({"IEF": up, "GLD": up})), {"IEF": 0.5, "GLD": 0.5})

    def test_catalogue(self):
        for k, s in strategies.STRATEGIES.items():
            self.assertEqual(k, s.key)
            self.assertIn(s.rebalance, ("daily", "monthly"))
            self.assertTrue(set(s.regimes) <= set(regime.REGIMES), k)
            self.assertTrue(s.rule and s.source and s.label)
        self.assertIn("BIL", strategies.all_symbols())
        self.assertEqual(len(strategies.all_symbols()), len(set(strategies.all_symbols())))


class NoLookAheadTest(unittest.TestCase):
    def test_changing_later_bars_never_changes_a_decision(self):
        n = 700
        series = random_walks(strategies.all_symbols(), n)
        dates = business_days("2018-01-01", n)
        rng = random.Random(11)
        for k in (260, 333, 500, 699):
            before = {key: s.targets(History(dates, series, k)) for key, s in strategies.STRATEGIES.items()}
            label = regime.label(History(dates, series, k))
            shaken = {s: v[:k] + [x * rng.uniform(0.5, 1.5) for x in v[k:]] for s, v in series.items()}
            after = {key: s.targets(History(dates, shaken, k)) for key, s in strategies.STRATEGIES.items()}
            self.assertEqual(before, after, f"day {k}")
            self.assertEqual(label, regime.label(History(dates, shaken, k)))
            self.assertTrue(all(v is not None for v in before.values()), f"day {k}")

    def test_series_up_to_a_day_ignore_later_bars(self):
        n = 400
        series = random_walks(strategies.all_symbols(), n)
        t1 = table(series)
        shaken = {s: v[:300] + [x * 1.7 for x in v[300:]] for s, v in series.items()}
        t2 = table(shaken)
        for key, s in strategies.STRATEGIES.items():
            self.assertEqual(backtest.current_targets(s, t1)[:300], backtest.current_targets(s, t2)[:300], key)
        self.assertEqual(backtest.regime_labels(t1)[:300], backtest.regime_labels(t2)[:300])


class RegimeTest(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(regime.label(hist({"SPY": growth(260, 0.001)})), "bull_calm")
        self.assertEqual(regime.label(hist({"SPY": alternating(growth(240, 0.001), 0.012, -0.010, 30)})),
                         "bull_volatile")
        self.assertEqual(regime.label(hist({"SPY": then(then(growth(240, 0.002), 0.002, 10), -0.01, 10)})),
                         "correction")
        self.assertEqual(regime.label(hist({"SPY": then(growth(250, 0.001), -0.003, 150)})), "bear")
        self.assertEqual(regime.label(hist({"SPY": alternating(growth(250, 0.001), 0.04, -0.04, 20)})), "crisis")
        self.assertIsNone(regime.label(hist({"SPY": growth(200, 0.001)})))

    def test_features(self):
        f = regime.features(hist({s: growth(300, 0.001) for s in ("SPY", "QQQ", "IEF", "GLD")}))
        self.assertEqual(f["regime"], "bull_calm")
        self.assertGreater(f["spy_vs_200d"], 0)
        self.assertAlmostEqual(f["spy_from_52w_high"], 0.0)
        self.assertAlmostEqual(f["spy_3m"], 1.001 ** 63 - 1, places=4)
        self.assertEqual(set(regime.LABELS), set(regime.REGIMES))


class SimulatorTest(unittest.TestCase):
    def setUp(self):
        n = 5
        self.t = Table(business_days("2024-01-29", n),   # Mon 29 Jan to Fri 2 Feb: 1 Feb starts a month
                       {"SPY": [100.0] * n, "AAA": [10.0, 12.0, 12.0, 12.0, 12.0]},
                       {"SPY": [100.0] * n, "AAA": [11.0, 12.0, 12.0, 12.0, 12.0]})

    def test_buy_then_sell_with_fees(self):
        run = backtest.simulate(self.t, [{"AAA": 1.0}, {}, {}, {}, {}], 0, 4, 1000.0)
        rate = config.FEE_RATE + backtest.SLIPPAGE
        bought = (1000.0 - config.FEE_PER_ORDER_USD) / (1 + rate)       # all the cash, fee included
        shares = bought / 10.0
        self.assertAlmostEqual(run.values[0], shares * 11.0, places=6)
        proceeds = shares * 12.0
        cash = proceeds - (config.FEE_PER_ORDER_USD + rate * proceeds)
        self.assertAlmostEqual(run.values[1], cash, places=6)
        self.assertEqual([o["side"] for o in run.orders], ["buy", "sell"])
        self.assertAlmostEqual(run.fees, (config.FEE_PER_ORDER_USD + rate * bought)
                               + (config.FEE_PER_ORDER_USD + rate * proceeds), places=6)

    def test_small_changes_are_skipped(self):
        flat = Table(self.t.dates, {"SPY": [100.0] * 5, "AAA": [10.0] * 5}, {"SPY": [100.0] * 5, "AAA": [10.0] * 5})
        targets = [{"AAA": 0.50}, {"AAA": 0.52}, {"AAA": 0.48}, {"AAA": 0.48}, {"AAA": 0.55}]
        run = backtest.simulate(flat, targets, 0, 4, 1000.0)
        # +2% (buy) and -2% (sell) are under the 3% threshold, also on 1 February; +5% is traded
        self.assertEqual([(o["date"], o["side"]) for o in run.orders],
                         [("2024-01-29", "buy"), ("2024-02-02", "buy")])

    def test_unchanged_targets_do_not_trade(self):
        run = backtest.simulate(self.t, [{"AAA": 1.0}] * 5, 0, 4, 1000.0)
        self.assertEqual(len(run.orders), 1)

    def test_month_start_brings_weights_back(self):
        t = Table(business_days("2024-01-29", 5), {"SPY": [100.0] * 5, "AAA": [10.0, 10.0, 10.0, 20.0, 20.0],
                                                    "BBB": [10.0] * 5},
                  {"SPY": [100.0] * 5, "AAA": [10.0, 10.0, 20.0, 20.0, 20.0], "BBB": [10.0] * 5})
        run = backtest.simulate(t, [{"AAA": 0.5, "BBB": 0.5}] * 5, 0, 4, 1000.0)
        days = sorted({o["date"] for o in run.orders})
        self.assertEqual(days, ["2024-01-29", "2024-02-01"])    # first day, then the month's first day
        self.assertEqual({o["side"] for o in run.orders if o["date"] == "2024-02-01"}, {"sell", "buy"})

    def test_never_borrows_and_skips_unpriced(self):
        t = Table(self.t.dates, {"SPY": [100.0] * 5, "AAA": [10.0] * 5, "BBB": [20.0] * 5},
                  {"SPY": [100.0] * 5, "AAA": [10.0] * 5, "BBB": [20.0] * 5})
        run = backtest.simulate(t, [{"AAA": 0.7, "BBB": 0.7, "ZZZ": 0.7}] * 5, 0, 4, 1000.0)
        self.assertEqual({o["symbol"] for o in run.orders}, {"AAA", "BBB"})   # ZZZ has no price: stays cash
        spent = sum(o["amount"] + o["fee"] for o in run.orders if o["side"] == "buy")
        self.assertLessEqual(spent, 1000.0 + 0.01)                              # 140% asked, 100% at most
        self.assertGreater(spent, 990.0)
        self.assertAlmostEqual(run.values[0], 1000.0 - run.fees, places=6)      # prices flat: value = cash - fees

    def test_fee(self):
        self.assertAlmostEqual(backtest.fee(100.0), config.FEE_PER_ORDER_USD
                               + (config.FEE_RATE + backtest.SLIPPAGE) * 100.0)
        self.assertEqual(backtest.fee(0.0), 0.0)


class FiguresTest(unittest.TestCase):
    def test_metrics_and_regimes(self):
        run = Run([1100.0, 990.0])
        m = backtest.metrics(run, 1000.0, [0.0, 0.0])
        self.assertAlmostEqual(m["total_return"], -0.01)
        self.assertAlmostEqual(m["max_fall"], 0.1)
        r = backtest.by_regime(run, 1000.0, ["bull_calm", "bear"])
        self.assertEqual(r, {"bull_calm": {"days": 1, "return": 0.1}, "bear": {"days": 1, "return": -0.1}})

    def test_yearly_and_weekly(self):
        dates = ["2021-12-30", "2021-12-31", "2022-01-03", "2022-01-04"]
        run = Run([1010.0, 1020.0, 1030.0, 1040.0])
        self.assertEqual(backtest.yearly(run, 1000.0, dates), {"2021": 0.02, "2022": round(1040 / 1020 - 1, 4)})
        self.assertEqual(backtest.weekly_curve(run, dates), [["2021-12-31", 1020.0], ["2022-01-04", 1040.0]])

    def test_switcher_reads_the_regime_weekly(self):
        dates = business_days("2024-01-01", 10)       # Mon 1 Jan to Fri 12 Jan
        current = {"a": [{"A": 1.0}] * 10, "b": [{"B": 1.0}] * 10}
        labels = ["bull_calm", "bear", "bear", "bear", "bear", "bear", "bull_calm", "bull_calm", "bull_calm", "bear"]
        out = backtest.switcher_series(current, labels, dates, {"bull_calm": "a", "bear": "b"})
        self.assertEqual(out[:5], [{"A": 1.0}] * 5)      # the regime read on Monday holds all week
        self.assertEqual(out[5:], [{"B": 1.0}] * 5)      # next Monday: bear
        choices = backtest.switcher_choices([None, None] + labels[2:], dates, {"bull_calm": "a", "bear": "b"})
        self.assertEqual(choices[:5], [None, None, "b", "b", "b"])   # first known on Wednesday, kept that week

    def test_switcher_map(self):
        def design(total, regimes):
            return {"metrics": {"total_return": total}, "by_regime": regimes}
        rows = {k: design(0.1, {}) for k in strategies.STRATEGIES}
        rows["defensive"] = design(0.05, {"bear": {"days": 50, "return": 0.02}, "crisis": {"days": 5, "return": 0.5}})
        rows["nasdaq_trend"] = design(0.9, {"bear": {"days": 50, "return": -0.01},
                                           "bull_calm": {"days": 300, "return": 0.4}})
        m = backtest.switcher_map(rows)
        self.assertEqual(m["bear"], "defensive")
        self.assertEqual(m["bull_calm"], "nasdaq_trend")
        self.assertEqual(m["crisis"], "nasdaq_trend")     # 5 days say nothing: the best overall instead
        self.assertEqual(set(m), set(regime.REGIMES))

    def test_mix(self):
        out = backtest.mix_series([[{"A": 1.0}, None], [{"B": 1.0}, {"B": 1.0}]])
        self.assertEqual(out, [{"A": 0.5, "B": 0.5}, None])


class GateTest(unittest.TestCase):
    @staticmethod
    def result(total, fall, regimes=None):
        return {"metrics": {"total_return": total, "max_fall": fall}, "by_regime": regimes or {}}

    def test_gates(self):
        spy = self.result(0.30, 0.25, {"bear": {"days": 100, "return": -0.2}})
        bills = self.result(0.08, 0.0, {"bear": {"days": 100, "return": 0.015}})
        self.assertEqual(backtest.verdict("nasdaq_x3", self.result(0.9, 0.45), spy, bills)["as"], "all-round")
        self.assertFalse(backtest.verdict("nasdaq_x3", self.result(2.0, 0.60), spy, bills)["kept"])  # fall over 50%
        v = backtest.verdict("defensive", self.result(0.05, 0.10, {"bear": {"days": 100, "return": 0.03}}), spy, bills)
        self.assertEqual((v["kept"], v["as"], v["regimes"]), (True, "specialist", ["bear"]))
        v = backtest.verdict("defensive", self.result(0.05, 0.10, {"bear": {"days": 100, "return": 0.01}}), spy, bills)
        self.assertFalse(v["kept"])                       # beats SPY in a downtrend, but not T-bills
        v = backtest.verdict("defensive", self.result(0.05, 0.10, {"bear": {"days": 10, "return": 0.05}}), spy, bills)
        self.assertFalse(v["kept"])                       # 10 days in its regime say nothing
        self.assertFalse(backtest.verdict("nasdaq_trend", self.result(0.2, 0.1), spy, bills)["kept"])
        low_spy = self.result(0.02, 0.30)                  # a test period where T-bills beat SPY
        self.assertFalse(backtest.verdict("sp500_trend", self.result(0.05, 0.1), low_spy, bills)["kept"])


class LabTest(unittest.TestCase):
    def test_whole_lab_on_made_up_prices(self):
        n = len(business_days("2020-01-01", 1000))
        lab = backtest.run_lab(table(random_walks(strategies.all_symbols(), n, seed=3), start="2020-01-01"))
        self.assertEqual(lab["periods"]["test"][0], "2022-01-03")
        self.assertLess(lab["periods"]["design"][0], "2021-03-01")
        expected = set(strategies.STRATEGIES) | set(strategies.BENCHMARKS) | {"mix", "switcher"}
        self.assertEqual(set(lab["portfolios"]), expected)
        self.assertTrue(set(lab["kept"]) <= set(strategies.STRATEGIES))
        self.assertEqual(set(lab["switcher_map"]), set(regime.REGIMES))
        self.assertTrue(set(lab["switcher_map"].values()) <= set(strategies.STRATEGIES))
        for k, p in lab["portfolios"].items():
            for period in ("design", "test"):
                self.assertGreater(p[period]["1000"]["days"], 100, k)
                self.assertLessEqual(p[period]["1000"]["max_fall"], 1.0, k)
        self.assertEqual(lab["variants_tried"], len(strategies.STRATEGIES))
        self.assertEqual(lab["last_day"], lab["periods"]["test"][1])
        self.assertIn(lab["switcher_now"], set(strategies.STRATEGIES) | {None})
        json.dumps(lab)   # the dashboard file must be plain JSON


if __name__ == "__main__":
    unittest.main()
