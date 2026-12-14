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
        series = {s: walk(n, 0.0003, 0.012, seed=i) for i, s in enumerate(every_symbol())}
        dates = business_days("2016-01-04", n)
        rng = random.Random(11)
        specs = {f"{r}.{k}": s for r in ss.ROUNDS for k, s in ss.candidates(r).items()}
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
        spec = ss.candidates(3)["gtaa5_vt"]
        rows = ss.neighbours(spec)
        self.assertIn({"trend_days": 160}, rows)
        self.assertIn({"trend_days": 240}, rows)
        self.assertIn({"vol_days": 50}, rows)
        self.assertIn({"vol_days": 76}, rows)
        self.assertIn({"target_vol": 0.08}, rows)
        self.assertIn({"target_vol": 0.12}, rows)
        self.assertEqual(len(rows), 6)


def every_symbol() -> list[str]:
    return sorted({s for r in ss.ROUNDS for s in ss.search_symbols(r)})


def world(n: int, drift: float, noise: float) -> dict[str, list[float]]:
    out = {s: walk(n, drift, noise, seed=i) for i, s in enumerate(every_symbol())}
    out[CASH_ETF] = line(n, 100, 0.01)
    return out


OTHER_CHECKS = ("sharpe", "deflated", "halves", "worst_fall", "growth_above_bills")


class RunSearchTest(unittest.TestCase):
    def test_random_prices_pass_nothing_and_skip_the_neighbours(self):
        out = ss.run_search(table(world(1300, 0.0002, 0.012)), 3)
        json.dumps(out)  # the output can be saved
        self.assertEqual(out["round"], 3)
        self.assertEqual(out["trials"], {"before": 19, "this_round": 7, "total": 26})
        self.assertEqual(out["passed"], [])
        cands = {k: p for k, p in out["portfolios"].items() if p["kind"] == "candidate"}
        self.assertEqual(set(cands), set(ss.candidates(3)))
        for k, p in cands.items():
            self.assertEqual(set(p["checks"]), {"sharpe", "deflated", "halves", "worst_fall", "growth_above_bills",
                                                "neighbours"})
            self.assertEqual(p["passes"], all(c["passes"] for c in p["checks"].values()))
            if not all(p["checks"][c]["passes"] for c in OTHER_CHECKS):
                self.assertIsNone(p["checks"]["neighbours"]["value"])
        self.assertEqual(out["passed"], [k for k, p in cands.items() if p["passes"]])
        self.assertEqual({k for k, p in out["portfolios"].items() if p["kind"] == "reference"}, set(ss.REFERENCES))

    def test_a_steady_rise_reaches_the_neighbour_check(self):
        out = ss.run_search(table(world(1300, 0.001, 0.002)), 3)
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
        self.saved = (ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_NEIGHBOUR_SHARPE, ss.MIN_EXCESS_GROWTH)
        self.prices = table(world(900, 0.001, 0.002))

    def tearDown(self):
        ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_NEIGHBOUR_SHARPE, ss.MIN_EXCESS_GROWTH = self.saved

    def gtaa5(self) -> dict:
        out = ss.run_search(self.prices, 3)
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

    def test_growth_above_bills(self):
        ss.MIN_EXCESS_GROWTH = 10.0
        g = self.gtaa5()
        self.assertFalse(g["checks"]["growth_above_bills"]["passes"])
        self.assertIsNone(g["checks"]["neighbours"]["value"])

    def test_neighbours(self):
        ss.MIN_NEIGHBOUR_SHARPE = 1000.0
        g = self.gtaa5()
        self.assertTrue(all(g["checks"][c]["passes"] for c in OTHER_CHECKS))
        self.assertFalse(g["checks"]["neighbours"]["passes"])


class RoundFourRulesTest(unittest.TestCase):
    def test_three_fund_trend(self):
        n = 260
        series = {"SPY": line(n, 100, 0.1), "IEF": line(n, 200, -0.1), "GLD": line(n, 100, 0.1),
                  CASH_ETF: line(n, 100, 0.001)}
        self.assertEqual(ss.trend3({"trend_days": 200})(history(series)),
                         {"SPY": 0.3333, "GLD": 0.3333, CASH_ETF: 0.3333})

    def test_permanent_portfolio(self):
        h = history({"SPY": line(5, 100, 1)})
        self.assertEqual(ss.permanent({"stocks": 0.25})(h), {"SPY": 0.25, "TLT": 0.25, "GLD": 0.25, CASH_ETF: 0.25})
        self.assertEqual(ss.permanent({"stocks": 0.4})(h), {"SPY": 0.4, "TLT": 0.2, "GLD": 0.2, CASH_ETF: 0.2})

    def test_volatility_managed_trend(self):
        rule = ss.vol_managed_trend("SPY")(dict(ss.VMT_PARAMS))
        calm_then_wild = [100 * 1.001 ** i for i in range(280)]
        for i in range(21):  # the last month swings much more than the year before
            calm_then_wild.append(calm_then_wild[-1] * (1.03 if i % 2 else 0.98))
        h = history({"SPY": calm_then_wild, CASH_ETF: line(len(calm_then_wild), 100, 0.001)})
        closes = h.closes("SPY")
        expected = min(1.0, ss.realized_vol(closes, 252) / ss.realized_vol(closes, 21))
        expected = math.floor(expected / 0.25 + 1e-9) * 0.25
        got = rule(h)
        self.assertLess(expected, 1.0)
        self.assertEqual(got.get("SPY", 0.0), expected)
        self.assertAlmostEqual(sum(got.values()), 1.0)
        wild_then_calm = [100.0]
        for i in range(299):  # rising; the last month swings much less than the year before
            swing = 0.0005 if i >= 278 else 0.01
            wild_then_calm.append(wild_then_calm[-1] * 1.001 * (1 + swing if i % 2 else 1 - swing))
        h2 = history({"SPY": wild_then_calm, CASH_ETF: line(300, 100, 0.001)})
        self.assertEqual(rule(h2), {"SPY": 1.0})
        falling = [300 - 0.5 * i for i in range(300)]
        h3 = history({"SPY": falling, CASH_ETF: line(300, 100, 0.001)})
        self.assertEqual(rule(h3), {CASH_ETF: 1.0})

    def test_trend_mix_is_half_and_half(self):
        n = 260
        series = {"QQQ": line(n, 100, 0.1), "SPY": line(n, 100, 0.1), "IEF": line(n, 100, 0.1),
                  "GLD": line(n, 100, 0.1), CASH_ETF: line(n, 100, 0.001)}
        got = ss.trend_mix({"nasdaq.trend_days": 200, "three.trend_days": 200})(history(series))
        self.assertEqual(got, {"QQQ": 0.5, "SPY": 0.1667, "IEF": 0.1667, "GLD": 0.1667})

    def test_trials_count_every_earlier_round(self):
        self.assertEqual(ss.trials_before(3), 19)
        self.assertEqual(ss.trials_before(4), 26)


def geo(n: int, growth: float) -> list[float]:
    return [100 * growth ** i for i in range(n)]


class RoundFiveRulesTest(unittest.TestCase):
    N = 300

    def test_13612w(self):
        c = geo(self.N, 1.001)
        r = [1.001 ** (21 * m) - 1 for m in (1, 3, 6, 12)]
        self.assertAlmostEqual(ss.momentum_13612w(c, 21), (12 * r[0] + 4 * r[1] + 2 * r[2] + r[3]) / 4)
        self.assertIsNone(ss.momentum_13612w(c[:252], 21))  # 12 months need 253 closes
        self.assertIsNotNone(ss.momentum_13612w(c[:253], 21))

    def series(self, rates: dict[str, float]) -> History:
        return history({s: geo(self.N, g) for s, g in {"SPY": 1.0, CASH_ETF: 1.0001, **rates}.items()})

    def test_vaa_g4(self):
        rule = ss.vaa(ss.VAA_G4, ss.KELLER_CASH)({"month_days": 21, "top": 2, "breadth": 1})
        cash = {"SHY": 1.0001, "IEF": 1.0003, "LQD": 1.0002}
        up = {"VOO": 1.002, "VEA": 1.001, "VWO": 1.0015, "BND": 1.0005, **cash}
        self.assertEqual(rule(self.series(up)), {"VOO": 0.5, "VWO": 0.5})
        self.assertEqual(rule(self.series({**up, "VEA": 0.999})), {"IEF": 1.0})  # one fund down: all to cash

    def g12(self, down: tuple) -> dict[str, float]:
        rates = {s: 1.0016 - 0.0001 * i for i, s in enumerate(ss.KELLER_G12)}  # SPY rises most, LQD least
        rates.update({"SHY": 1.0001, "IEF": 1.0010, "BND": 1.0002})  # IEF is the best cash fund
        rates.update({s: 0.999 for s in down})
        return rates

    def test_vaa_g12_breadth(self):
        rule = ss.vaa(ss.KELLER_G12, ss.KELLER_CASH)({"month_days": 21, "top": 2, "breadth": 4})
        self.assertEqual(rule(self.series(self.g12(()))), self.best_two())
        self.assertEqual(rule(self.series(self.g12(("SPY",)))), {"IWM": 0.5, "QQQ": 0.5})  # b=1: fully risky
        half = rule(self.series(self.g12(("SPY", "IWM"))))  # b=2: one slot to the best cash fund
        self.assertEqual(half, {"QQQ": 0.5, "IEF": 0.5})
        self.assertEqual(rule(self.series(self.g12(("SPY", "IWM", "QQQ")))), {"VGK": 0.5, "IEF": 0.5})  # b=3
        self.assertEqual(rule(self.series(self.g12(("SPY", "IWM", "QQQ", "VGK")))), {"IEF": 1.0})

    def ranked(self) -> list[str]:
        rates = self.g12(())
        return sorted(ss.KELLER_G12, key=lambda s: -rates[s])

    def best_two(self) -> dict[str, float]:
        return {s: 0.5 for s in self.ranked()[:2]}

    def test_daa_g12_canaries(self):
        rule = ss.daa(ss.KELLER_G12, ss.KELLER_CASH, ss.DAA_CANARY)({"month_days": 21, "top": 6})
        best = self.ranked()
        self.assertEqual(rule(self.series(self.g12(()))), {s: 0.1667 for s in best[:6]})
        one = rule(self.series(self.g12(("BND",))))
        self.assertEqual(one, {**{s: 0.1667 for s in best[:3]}, "IEF": 0.5})
        self.assertEqual(rule(self.series(self.g12(("BND", "VWO")))), {"IEF": 1.0})
        odd = ss.daa(ss.KELLER_G12, ss.KELLER_CASH, ss.DAA_CANARY)({"month_days": 21, "top": 5})
        self.assertEqual(odd(self.series(self.g12(("BND",)))), {**{s: 0.2 for s in best[:3]}, "IEF": 0.4})

    def test_small_counts_move_by_one(self):
        g4 = ss.candidates(5)["vaa_g4"]
        self.assertEqual(ss.neighbours(g4), [{"month_days": 17}, {"month_days": 25}, {"top": 1}, {"top": 3},
                                             {"breadth": 2}])
        for r in (3, 4):  # earlier rounds keep their neighbours: none of their whole numbers is that small
            for spec in ss.candidates(r).values():
                for change in ss.neighbours(spec):
                    (k, nv), = change.items()
                    v = spec.params[k]
                    if isinstance(v, int):
                        self.assertEqual(nv, round(v * 0.8) if nv < v else round(v * 1.2))

    def test_nasdaq_vm_gold(self):
        p = {**{f"nasdaq.{k}": v for k, v in ss.VMT_PARAMS.items()}, "gold.trend_days": 200}
        rule = ss.nasdaq_vm_gold(p)
        steady = [100.0]
        for i in range(self.N - 1):  # rising, calmer in the last month than in the year before
            swing = 0.0005 if i >= self.N - 22 else 0.01
            steady.append(steady[-1] * 1.001 * (1 + swing if i % 2 else 1 - swing))
        h = history({"SPY": steady, "QQQ": steady, "GLD": line(self.N, 300, -0.5), CASH_ETF: line(self.N, 100, 0.001)})
        self.assertEqual(rule(h), {"QQQ": 0.5, CASH_ETF: 0.5})

    def test_trials(self):
        self.assertEqual(ss.trials_before(5), 31)
        out = ss.run_search(table(world(700, 0.0003, 0.01)), 5)
        json.dumps(out)
        self.assertEqual(out["trials"], {"before": 31, "this_round": 4, "total": 35})
        cands = {k: p for k, p in out["portfolios"].items() if p["kind"] == "candidate"}
        self.assertEqual(set(cands), set(ss.candidates(5)))


class RoundSixRulesTest(unittest.TestCase):
    N = 300

    def test_momentum_with_inverse_fund(self):
        rule = ss.tsmom_inverse("SPY", "SH")({"lookback": 252})
        up = history({"SPY": geo(self.N, 1.001), "SH": geo(self.N, 0.999), CASH_ETF: geo(self.N, 1.0001)})
        self.assertEqual(rule(up), {"SPY": 1.0})
        slow = history({"SPY": geo(self.N, 1.00005), "SH": geo(self.N, 0.999), CASH_ETF: geo(self.N, 1.0001)})
        self.assertEqual(rule(slow), {"SH": 1.0})  # rose, but less than T-bills
        self.assertIsNone(rule(history({"SPY": geo(252, 1.001), CASH_ETF: geo(252, 1.0001)})))

    def test_short_vol_trend(self):
        rule = ss.short_vol_trend({"trend_days": 200})
        self.assertEqual(rule(history({"SPY": geo(260, 1.0), "SVXY": geo(260, 1.001)})), {"SVXY": 1.0})
        self.assertEqual(rule(history({"SPY": geo(260, 1.0), "SVXY": geo(260, 0.999)})), {CASH_ETF: 1.0})

    def test_short_vol_curve(self):
        rule = ss.short_vol_curve({"days": 10})
        calm = {"SPY": geo(40, 1.0), "SVXY": geo(40, 1.001), "VIXY": geo(40, 0.995), "VIXM": geo(40, 0.999)}
        self.assertEqual(rule(history(calm)), {"SVXY": 1.0})
        fear = {**calm, "VIXY": geo(40, 1.01)}
        self.assertEqual(rule(history(fear)), {CASH_ETF: 1.0})
        self.assertEqual(rule(history({**calm, "VIXM": geo(40, 0.995)})), {CASH_ETF: 1.0})  # equal: not below

    def test_curve_rule_decides_every_day(self):
        n = 60
        vixy = geo(n, 0.995)[:40] + [geo(n, 0.995)[39] * 1.03 ** (i + 1) for i in range(20)]  # fear from day 40
        series = {"SPY": geo(n, 1.0), "SVXY": geo(n, 1.001), "VIXY": vixy, "VIXM": geo(n, 0.999),
                  CASH_ETF: geo(n, 1.0001)}
        spec = ss.candidates(6)["short_vol_curve"]
        targets = ss.backtest.current_targets(spec.strategy(), table(series))
        self.assertEqual(targets[39], {"SVXY": 1.0})
        self.assertEqual(targets[40], {"SVXY": 1.0})  # day 40 decides from closes before it: no fear seen yet
        switched = next(i for i in range(40, n) if targets[i] == {CASH_ETF: 1.0})
        self.assertEqual(switched, 42)  # day 41's 10-day VIXY return is still below VIXM's; day 42 sees the fear
        self.assertEqual([s.rebalance for s in ss.candidates(6).values()], ["monthly"] * 3 + ["daily"])

    def test_trials(self):
        self.assertEqual(ss.trials_before(6), 35)
        out = ss.run_search(table(world(700, 0.0003, 0.01)), 6)
        json.dumps(out)
        self.assertEqual(out["trials"], {"before": 35, "this_round": 4, "total": 39})
        for k in ("short_vol_trend", "short_vol_curve"):
            self.assertIn("same_fund_since", out["portfolios"][k]["checks"])
        self.assertNotIn("same_fund_since", out["portfolios"]["tsmom_sp500"]["checks"])

    def test_same_fund_check_can_fail_a_rule(self):
        saved = (ss.MIN_SHARPE, ss.MIN_DEFLATED, ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_EXCESS_GROWTH)
        try:  # checks 1-6 made easy: check 7 still holds the rule to MIN_SHARPE from 2018-03-01
            ss.MIN_DEFLATED, ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_EXCESS_GROWTH = 0.0, -100.0, 1.0, -100.0
            ss.MIN_SHARPE = -100.0
            out = ss.run_search(table(world(900, 0.0003, 0.01)), 6)
            c = out["portfolios"]["short_vol_trend"]["checks"]
            self.assertTrue(all(c[k]["passes"] for k in ("sharpe", "halves", "worst_fall", "growth_above_bills")))
            self.assertEqual(c["same_fund_since"]["from"], "2018-03-01")
            self.assertTrue(c["same_fund_since"]["passes"])  # with the easy bar
            ss.MIN_SHARPE = 1000.0
            out = ss.run_search(table(world(900, 0.0003, 0.01)), 6)
            self.assertFalse(out["portfolios"]["short_vol_trend"]["checks"]["same_fund_since"]["passes"])
            self.assertFalse(out["portfolios"]["short_vol_trend"]["passes"])
        finally:
            ss.MIN_SHARPE, ss.MIN_DEFLATED, ss.MIN_HALF_SHARPE, ss.MAX_FALL, ss.MIN_EXCESS_GROWTH = saved


class CeilingTest(unittest.TestCase):
    def test_solve(self):
        self.assertEqual([round(x, 9) for x in ss.solve([[2.0, 1.0], [1.0, 3.0]], [3.0, 5.0])], [0.8, 1.4])
        self.assertIsNone(ss.solve([[1.0, 2.0], [2.0, 4.0]], [1.0, 2.0]))

    def test_best_mix_matches_the_two_fund_formula(self):
        rng = random.Random(9)
        a = [rng.gauss(0.0006, 0.010) for _ in range(800)]
        b = [rng.gauss(0.0004, 0.005) for _ in range(800)]
        bad = [rng.gauss(-0.0005, 0.010) for _ in range(800)]
        got = ss.best_fixed_mix({"A": a, "B": b, "BAD": bad})
        self.assertNotIn("BAD", got["weights"])
        ma, mb = statistics.mean(a), statistics.mean(b)
        cab = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (len(a) - 1)
        cov = [[statistics.variance(a), cab], [cab, statistics.variance(b)]]
        z = ss.solve(cov, [ma, mb])
        self.assertAlmostEqual(got["weights"]["A"], round(z[0] / sum(z), 4))
        self.assertAlmostEqual(got["sharpe"], round(math.sqrt((ma * z[0] + mb * z[1]) * 252), 2))
        alone = max(ss.sharpe(a), ss.sharpe(b))
        self.assertGreaterEqual(got["sharpe"], round(alone, 2))

    def test_a_fund_with_a_positive_mean_can_drop_out(self):
        rng = random.Random(4)
        a = [rng.gauss(0.001, 0.01) for _ in range(800)]
        b = [x + rng.gauss(-0.0008, 0.002) for x in a]  # A plus a losing drift: positive mean, but worse than A
        c = [rng.gauss(0.0004, 0.01) for _ in range(800)]
        self.assertGreater(statistics.mean(b), 0)
        got = ss.best_fixed_mix({"A": a, "B": b, "C": c})
        self.assertNotIn("B", got["weights"])
        grid = 0.0
        for i in range(101):
            for j in range(101 - i):
                w = (i / 100, j / 100, 1 - i / 100 - j / 100)
                mix = [w[0] * x + w[1] * y + w[2] * z for x, y, z in zip(a, b, c)]
                grid = max(grid, ss.sharpe(mix))
        self.assertGreaterEqual(got["sharpe"], round(grid, 2) - 0.005)
        self.assertLessEqual(got["sharpe"], round(grid, 2) + 0.02)

    def test_round_four_run_shows_the_ceiling(self):
        out = ss.run_search(table(world(900, 0.0003, 0.01)), 4)
        json.dumps(out)
        self.assertEqual(out["trials"], {"before": 26, "this_round": 5, "total": 31})
        cands = {k: p for k, p in out["portfolios"].items() if p["kind"] == "candidate"}
        self.assertEqual(set(cands), set(ss.candidates(4)))
        self.assertTrue(all("growth_above_bills" in p["checks"] for p in cands.values()))
        c = out["hindsight_ceiling"]
        self.assertEqual(c["funds"], sorted(ss.CEILING_FUNDS))
        self.assertAlmostEqual(sum(c["weights"].values()), 1.0, places=3)
        self.assertGreaterEqual(c["sharpe"], out["portfolios"]["spy_hold"]["metrics"]["1000"]["sharpe"] - 0.05)


class GrowthTest(unittest.TestCase):
    def test_bills_only_grow_like_bills_less_fees(self):
        from bot import backtest
        t = table(world(600, 0.0003, 0.01))
        rf = backtest.tbill_returns(t)
        start = 300
        ev = backtest.evaluate(t, [{CASH_ETF: 1.0}] * len(t.dates), (start, len(t.dates) - 1), 1000.0,
                               [None] * len(t.dates), rf)
        g = ss.excess_growth(ev["run"].values, 1000.0, rf[start:])
        # one order costs $1 + 0.15% = 0.25% of $1,000, spread over 300 days: about -0.21% a year
        self.assertLess(g, -0.001)
        self.assertGreater(g, -0.003)


    def test_growth_above_bills(self):
        values = [1000 * 1.0004 ** (i + 1) for i in range(252)]
        rf = [0.0001] * 252
        self.assertAlmostEqual(ss.excess_growth(values, 1000, rf), 1.0004 ** 252 - 1.0001 ** 252)


if __name__ == "__main__":
    unittest.main()
