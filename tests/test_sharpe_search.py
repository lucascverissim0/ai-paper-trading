"""Offline tests of the Sharpe search (bot/sharpe_search.py). Made-up prices, no network.

Run with:  python3 -m unittest tests.test_sharpe_search
"""
from __future__ import annotations

import json
import math
import random
import statistics
import unittest
from datetime import date, timedelta

from bot import sharpe_search as ss
from bot.backtest import Table
from bot.strategies import CASH_ETF, History


def business_days(start: str, n: int) -> list[str]:
    out, d = [], date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def walk(n: int, drift: float, noise: float, seed: int, start: float = 100.0) -> list[float]:
    rng, price, rows = random.Random(seed), start, []
    for _ in range(n):
        price *= 1 + drift + rng.gauss(0, noise)
        rows.append(price)
    return rows


def line(n: int, start: float, step: float) -> list[float]:
    return [start + step * i for i in range(n)]


def table(series: dict[str, list[float]], start: str = "2016-01-04") -> Table:
    n = len(series["SPY"])
    return Table(business_days(start, n), {s: [v[0]] + v[:-1] for s, v in series.items()},
                 {s: list(v) for s, v in series.items()})


def history(series: dict[str, list[float]], start: str = "2016-01-04", upto: int | None = None) -> History:
    t = table(series, start)
    return History(t.dates, t.closes, len(t.dates) if upto is None else upto)


class QuarterStartTest(unittest.TestCase):
    def test_first_trading_day_of_the_quarter(self):
        dates = business_days("2018-01-01", 200)
        may = dates.index("2018-05-15")
        self.assertEqual(dates[ss.quarter_start(dates, may)], "2018-04-02")
        self.assertEqual(dates[ss.quarter_start(dates, dates.index("2018-04-02"))], "2018-04-02")
        self.assertEqual(ss.quarter_start(dates, dates.index("2018-02-20")), 0)


class WeightsTest(unittest.TestCase):
    def test_inverse_volatility(self):
        a = [0.01, -0.01] * 20
        b = [0.02, -0.02] * 20
        w = ss.inverse_vol({"A": a, "B": b})
        self.assertAlmostEqual(w["A"], 2 / 3)
        self.assertAlmostEqual(w["B"], 1 / 3)
        self.assertIsNone(ss.inverse_vol({"A": a, "Z": [0.0] * 40}))

    def test_portfolio_volatility_of_one_fund_is_its_own(self):
        r = [0.01, -0.005, 0.007, -0.012, 0.003] * 10
        self.assertAlmostEqual(ss.portfolio_vol({"A": 1.0}, {"A": r}), statistics.stdev(r) * math.sqrt(252))
        # two funds that move together: the same volatility as one
        self.assertAlmostEqual(ss.portfolio_vol({"A": 0.5, "B": 0.5}, {"A": r, "B": r}),
                               statistics.stdev(r) * math.sqrt(252))
        # two funds that move against each other: no volatility
        self.assertAlmostEqual(ss.portfolio_vol({"A": 0.5, "B": 0.5}, {"A": r, "B": [-x for x in r]}), 0.0)


class GtaaTest(unittest.TestCase):
    def series(self, falling: str | None = None) -> dict:
        n = 260
        out = {s: line(n, 100, 0.1) for s in ss.GTAA}
        if falling:
            out[falling] = line(n, 200, -0.1)
        out[CASH_ETF] = line(n, 100, 0.001)
        return out

    def test_a_fifth_each_while_above_trend(self):
        t = ss.gtaa({"trend_days": 200})(history(self.series()))
        self.assertEqual(t, {s: 0.2 for s in ss.GTAA})

    def test_a_fund_below_trend_goes_to_bills(self):
        t = ss.gtaa({"trend_days": 200})(history(self.series(falling="DBC")))
        self.assertNotIn("DBC", t)
        self.assertEqual(t[CASH_ETF], 0.2)

    def test_not_enough_history(self):
        h = history({s: line(150, 100, 0.1) for s in ss.GTAA + ("SPY",)})
        self.assertIsNone(ss.gtaa({"trend_days": 200})(h))


class VolTargetTest(unittest.TestCase):
    def test_risky_part_scaled_to_the_target(self):
        n = 300
        series = {s: walk(n, 0.003, 0.02, seed=i) for i, s in enumerate(ss.GTAA)}  # rising, about 32% a year
        series[CASH_ETF] = line(n, 100, 0.001)
        h = history(series)
        p = dict(ss.VT_PARAMS)
        t = ss.gtaa_vol_target(p)(h)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(sum(t.values()), 1.0, places=3)
        risky = {s: w for s, w in t.items() if s != CASH_ETF}
        rets = {s: ss.daily_rets(h.closes(s), p["vol_days"]) for s in risky}
        self.assertAlmostEqual(ss.portfolio_vol(risky, rets), 0.10, places=3)
        self.assertGreater(t[CASH_ETF], 0.0)

    def test_all_below_trend_is_all_bills(self):
        n = 300
        series = {s: line(n, 300, -0.5) for s in ss.GTAA}
        series[CASH_ETF] = line(n, 100, 0.001)
        self.assertEqual(ss.gtaa_vol_target(dict(ss.VT_PARAMS))(history(series)), {CASH_ETF: 1.0})


class RiskParityTest(unittest.TestCase):
    def test_calmer_fund_gets_more(self):
        n = 300
        series = {"SPY": walk(n, 0.0005, 0.02, 1), "TLT": walk(n, 0.0005, 0.01, 2),
                  "GLD": walk(n, 0.0005, 0.01, 3), "DBC": walk(n, 0.0005, 0.02, 4), CASH_ETF: line(n, 100, 0.001)}
        t = ss.risk_parity({"vol_days": 63})(history(series))
        self.assertAlmostEqual(sum(t.values()), 1.0, places=3)
        self.assertGreater(t["TLT"], t["SPY"])
        self.assertNotIn(CASH_ETF, t)


class StockRulesTest(unittest.TestCase):
    def series(self, spy_up: bool = True) -> dict:
        n = 600
        out = {}
        for i, s in enumerate(ss.DOW_2016):
            out[s] = walk(n, 0.0002 * i, 0.004 + 0.003 * i, seed=100 + i)  # later stocks: more swings, more drift
        out["SPY"] = line(n, 100, 0.1 if spy_up else -0.1)
        out[CASH_ETF] = line(n, 100, 0.001)
        return out

    def test_low_volatility_picks_the_calmest_and_keeps_them_for_the_quarter(self):
        series = self.series()
        t = table(series)
        rule = ss.low_vol_stocks(dict(ss.LV_PARAMS))
        quarter = t.dates.index("2017-04-03")
        picked = rule(History(t.dates, t.closes, quarter))
        self.assertEqual(sorted(picked), sorted(ss.DOW_2016[:10]))
        self.assertTrue(all(abs(w - 0.1) < 1e-9 for w in picked.values()))
        self.assertEqual(rule(History(t.dates, t.closes, t.dates.index("2017-05-01"))), picked)

    def test_momentum_cash_when_the_market_is_below_trend(self):
        t = table(self.series(spy_up=False))
        rule = ss.momentum_stocks({"lookback": 252, "skip": 21, "count": 10, "trend_days": 200})
        self.assertEqual(rule(History(t.dates, t.closes, t.dates.index("2017-07-03"))), {CASH_ETF: 1.0})

    def test_momentum_picks_the_best_twelve_minus_one_month(self):
        t = table(self.series())
        q = t.dates.index("2017-07-03")
        p = {"lookback": 252, "skip": 21, "count": 10, "trend_days": 200}
        got = ss.momentum_stocks(p)(History(t.dates, t.closes, q))
        h = History(t.dates, t.closes, q)
        scores = sorted(((h.closes(s)[-22] / h.closes(s)[-253] - 1, s) for s in ss.DOW_2016), reverse=True)
        self.assertEqual(sorted(got), sorted(s for _, s in scores[:10]))
        # in the middle of the quarter: the same stocks, chosen on the quarter's first day
        self.assertEqual(ss.momentum_stocks(p)(History(t.dates, t.closes, t.dates.index("2017-08-15"))), got)


class NoLookAheadTest(unittest.TestCase):
    def test_changing_later_bars_never_changes_a_decision(self):
        n = 700
        series = {s: walk(n, 0.0003, 0.012, seed=i) for i, s in enumerate(ss.search_symbols())}
        dates = business_days("2016-01-04", n)
        rng = random.Random(11)
        specs = ss.candidates()
        for k in (400, 455, 600, 699):  # inside quarters, and day 455 is a quarter's first day (2017-10-02)
            before = {key: s.strategy().targets(History(dates, series, k)) for key, s in specs.items()}
            shaken = {s: v[:k] + [x * rng.uniform(0.5, 1.5) for x in v[k:]] for s, v in series.items()}
            after = {key: s.strategy().targets(History(dates, shaken, k)) for key, s in specs.items()}
            self.assertEqual(before, after, f"day {k}")
            self.assertTrue(all(v is not None for v in before.values()), f"day {k}")


class DeflatedSharpeTest(unittest.TestCase):
    def test_expected_best_of_many_matches_a_simulation(self):
        rng = random.Random(3)
        sd, trials, draws = 0.02, 26, 20000
        best = statistics.mean(max(rng.gauss(0, sd) for _ in range(trials)) for _ in range(draws))
        self.assertAlmostEqual(ss.expected_max_sharpe(trials, sd ** 2) / best, 1.0, delta=0.03)

    def test_luck_grows_with_the_number_of_tries(self):
        self.assertEqual(ss.expected_max_sharpe(1, 0.01), 0.0)
        self.assertEqual(ss.expected_max_sharpe(10, 0.0), 0.0)
        a, b = ss.expected_max_sharpe(10, 0.0001), ss.expected_max_sharpe(100, 0.0001)
        self.assertGreater(b, a)
        self.assertGreater(a, 0.0)

    def test_probabilistic_sharpe_is_one_half_at_its_own_sharpe(self):
        rng = random.Random(5)
        excess = [rng.gauss(0.0005, 0.01) for _ in range(1000)]
        own = ss.daily_sharpe(excess)
        self.assertAlmostEqual(ss.probabilistic_sharpe(excess, own), 0.5, places=6)
        self.assertGreater(ss.probabilistic_sharpe(excess, 0.0), ss.probabilistic_sharpe(excess, own))
        self.assertLess(ss.probabilistic_sharpe(excess, own + 0.05), 0.5)

    def test_yearly_sharpe_matches_the_lab(self):
        excess = [0.001, -0.0005, 0.002, 0.0, -0.001]
        self.assertAlmostEqual(ss.sharpe(excess),
                               statistics.mean(excess) / statistics.stdev(excess) * math.sqrt(252))


class NeighboursTest(unittest.TestCase):
    def test_each_setting_moves_alone(self):
        spec = ss.candidates()["gtaa5_vt"]
        rows = ss.neighbours(spec)
        self.assertIn({"trend_days": 160}, rows)
        self.assertIn({"trend_days": 240}, rows)
        self.assertIn({"vol_days": 50}, rows)
        self.assertIn({"vol_days": 76}, rows)
        self.assertIn({"target_vol": 0.08}, rows)
        self.assertIn({"target_vol": 0.12}, rows)
        self.assertEqual(len(rows), 6)


def world(n: int, drift: float, noise: float) -> dict[str, list[float]]:
    out = {s: walk(n, drift, noise, seed=i) for i, s in enumerate(ss.search_symbols())}
    out[CASH_ETF] = line(n, 100, 0.01)
    return out


class RunSearchTest(unittest.TestCase):
    def test_random_prices_pass_nothing_and_skip_the_neighbours(self):
        out = ss.run_search(table(world(1300, 0.0002, 0.012)))
        json.dumps(out)  # the output can be saved
        self.assertEqual(out["round"], 3)
        self.assertEqual(out["trials"], {"before": 19, "this_search": 7, "total": 26})
        self.assertEqual(out["passed"], [])
        cands = {k: p for k, p in out["portfolios"].items() if p["kind"] == "candidate"}
        self.assertEqual(set(cands), set(ss.candidates()))
        for k, p in cands.items():
            self.assertEqual(set(p["checks"]), {"sharpe", "deflated", "halves", "worst_fall", "neighbours"})
            self.assertEqual(p["passes"], all(c["passes"] for c in p["checks"].values()))
            if not all(p["checks"][c]["passes"] for c in ("sharpe", "deflated", "halves", "worst_fall")):
                self.assertIsNone(p["checks"]["neighbours"]["value"])
        self.assertEqual(out["passed"], [k for k, p in cands.items() if p["passes"]])
        self.assertEqual({k for k, p in out["portfolios"].items() if p["kind"] == "reference"}, set(ss.REFERENCES))

    def test_a_steady_rise_reaches_the_neighbour_check(self):
        out = ss.run_search(table(world(1300, 0.001, 0.002)))
        g = out["portfolios"]["gtaa5"]
        self.assertTrue(g["checks"]["sharpe"]["passes"])
        rows = g["checks"]["neighbours"]["value"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["sharpe"] is not None for r in rows))
        self.assertTrue(all(r["from"] >= out["period"][0] for r in rows))  # the same days as the rule
        self.assertIn("gtaa5", out["passed"])


class EachCheckCanFailTest(unittest.TestCase):
    """In a steady rise GTAA 5 passes everything (above); moving one bar must fail it."""

    def setUp(self):
        self.saved = (ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_NEIGHBOUR_SHARPE)
        self.prices = table(world(900, 0.001, 0.002))

    def tearDown(self):
        ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_NEIGHBOUR_SHARPE = self.saved

    def gtaa5(self) -> dict:
        out = ss.run_search(self.prices)
        self.assertNotIn("gtaa5", out["passed"])
        return out["portfolios"]["gtaa5"]

    def test_halves(self):
        ss.MIN_HALF_SHARPE = 1000.0
        g = self.gtaa5()
        self.assertFalse(g["checks"]["halves"]["passes"])
        self.assertIsNone(g["checks"]["neighbours"]["value"])

    def test_worst_fall(self):
        ss.MAX_FALL = 0.0
        g = self.gtaa5()
        self.assertFalse(g["checks"]["worst_fall"]["passes"])
        self.assertIsNone(g["checks"]["neighbours"]["value"])

    def test_neighbours(self):
        ss.MIN_NEIGHBOUR_SHARPE = 1000.0
        g = self.gtaa5()
        self.assertTrue(all(g["checks"][c]["passes"] for c in ("sharpe", "deflated", "halves", "worst_fall")))
        self.assertFalse(g["checks"]["neighbours"]["passes"])


if __name__ == "__main__":
    unittest.main()
