"""Offline tests of the strategy search (bot/search.py). Made-up prices, no network.

Run with:  python3 -m unittest tests.test_search
"""
from __future__ import annotations

import json
import random
import unittest

from bot import backtest, search
from bot.backtest import Table
from bot.strategies import History


def business_days(start: str, n: int) -> list[str]:
    from datetime import date, timedelta
    out, d = [], date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def walks(symbols, n: int, seed: int = 11) -> dict[str, list[float]]:
    rng = random.Random(seed)
    out = {}
    for s in symbols:
        price, rows = 50 + 100 * rng.random(), []
        drift = rng.uniform(-0.0002, 0.0008)
        for _ in range(n):
            price *= 1 + drift + rng.gauss(0, 0.011)
            rows.append(price)
        out[s] = rows
    return out


def table(series: dict[str, list[float]], start: str) -> Table:
    n = len(series["SPY"])
    return Table(business_days(start, n), {s: [v[0]] + v[:-1] for s, v in series.items()},
                 {s: list(v) for s, v in series.items()})


class FastModel:
    """Fewer gradient steps: the tests check the plumbing, not the fit."""

    def setUp(self):
        self._steps = search.ML_STEPS
        search.ML_STEPS = 60

    def tearDown(self):
        search.ML_STEPS = self._steps


class TurnOfTheMonthTest(unittest.TestCase):
    def test_last_day_and_first_three_days(self):
        dates = business_days("2018-01-01", 60)               # 2018-01-01 to 2018-03-23
        held = [d for i, d in enumerate(dates) if search.tom_window(dates, i)]
        self.assertEqual(held, ["2018-01-01", "2018-01-02", "2018-01-03",       # first 3 of January
                                "2018-01-31", "2018-02-01", "2018-02-02", "2018-02-05",
                                "2018-02-28", "2018-03-01", "2018-03-02", "2018-03-05"])

    def test_past_the_calendar_end_uses_the_next_weekday(self):
        self.assertTrue(search.tom_window(["2018-02-27", "2018-02-28"], 1))   # Thursday 1 March follows
        late_feb = ["2018-02-21", "2018-02-22", "2018-02-23", "2018-02-26", "2018-02-27"]
        self.assertFalse(search.tom_window(late_feb, 4))                     # Wednesday 28 February follows

    def test_targets_and_trades(self):
        n = 70
        t = table({"SPY": [100.0 + i for i in range(n)], "SSO": [50.0 + i for i in range(n)]}, "2018-01-01")
        cands = search.candidates()
        spy = backtest.current_targets(cands["tom_spy"], t)
        sso = backtest.current_targets(cands["tom_x2"], t)
        i = t.dates.index("2018-01-31")
        self.assertEqual((spy[i], spy[i + 3], spy[i + 4]), ({"SPY": 1.0}, {"SPY": 1.0}, {}))
        self.assertEqual(sso[i], {"SSO": 1.0})
        run = backtest.simulate(t, spy, t.dates.index("2018-01-04"), n - 1, 1000.0)
        self.assertEqual([(o["date"], o["side"]) for o in run.orders[:4]],
                         [("2018-01-31", "buy"), ("2018-02-06", "sell"), ("2018-02-28", "buy"), ("2018-03-06", "sell")])


class RoundTwoTest(unittest.TestCase):
    def test_halloween_switches_on_the_first_trading_days_of_november_and_may(self):
        n = 300                                             # 2018-01-01 to about late February 2019
        t = table({"SPY": [100.0 + i for i in range(n)], "SSO": [50.0 + i for i in range(n)],
                   "BIL": [100.0 + i / 1000 for i in range(n)]}, "2018-01-01")
        cands = search.candidates()
        one = backtest.current_targets(cands["halloween"], t)
        two = backtest.current_targets(cands["halloween_x2"], t)
        day = {d: i for i, d in enumerate(t.dates)}
        self.assertEqual(one[day["2018-04-30"]], {"SPY": 1.0})
        self.assertEqual(one[day["2018-05-01"]], {"BIL": 1.0})
        self.assertEqual(one[day["2018-10-31"]], {"BIL": 1.0})
        self.assertEqual(one[day["2018-11-01"]], {"SPY": 1.0})
        self.assertEqual((two[day["2018-05-01"]], two[day["2018-11-01"]]), ({"SPY": 1.0}, {"SSO": 1.0}))
        run = backtest.simulate(t, one, day["2018-01-02"], n - 1, 1000.0)
        self.assertEqual([(o["date"], o["symbol"], o["side"]) for o in run.orders],
                         [("2018-01-02", "SPY", "buy"), ("2018-05-01", "SPY", "sell"), ("2018-05-01", "BIL", "buy"),
                          ("2018-11-01", "BIL", "sell"), ("2018-11-01", "SPY", "buy")])

    def _vol_hist(self, daily_move):
        closes = [100.0]
        for i in range(40):
            closes.append(closes[-1] * (1 + (daily_move if i % 2 == 0 else -daily_move)))
        return History(business_days("2018-01-01", len(closes)), {"SPY": closes}, len(closes))

    def test_volatility_managed_exposure(self):
        calm, wild = self._vol_hist(0.002), self._vol_hist(0.03)      # about 3% and 48% a year
        self.assertEqual(search.vm_exposure(calm), 2.0)
        self.assertEqual(search.vol_managed(calm), {"SSO": 1.0})
        self.assertEqual(search.vm_exposure(wild), 0.0)
        self.assertEqual(search.vol_managed(wild), {"BIL": 1.0})
        mid = self._vol_hist(0.0118)                                  # about 19.2% a year: (16/19.2)^2 = 0.70
        self.assertEqual(search.vm_exposure(mid), 0.5)
        self.assertEqual(search.vol_managed(mid), {"SPY": 0.5, "BIL": 0.5})
        low = self._vol_hist(0.0083)                                  # about 13.5% a year: 1.41 -> 1.25
        self.assertEqual(search.vm_exposure(low), 1.25)
        self.assertEqual(search.vol_managed(low), {"SSO": 0.25, "SPY": 0.75})
        self.assertIsNone(search.vm_exposure(History(["2018-01-01"], {"SPY": [100.0]}, 1)))

    def test_round_two_must_also_pass_in_the_design_period(self):
        ok, bad = {"passes": True, "why": ""}, {"passes": False, "why": ""}
        self.assertFalse(search.final_verdict("halloween", ok, bad)["passes"])
        self.assertTrue(search.final_verdict("halloween", ok, ok)["passes"])
        self.assertTrue(search.final_verdict("tom_spy", ok, bad)["passes"])      # round 1 rule, as published
        self.assertEqual(search.final_verdict("vol_managed_x2", ok, ok)["round"], 2)


class ModelTest(FastModel, unittest.TestCase):
    def test_logistic_regression_learns_a_clear_rule(self):
        search.ML_STEPS = 300
        rows = [[x / 10] for x in range(-20, 21) if x]
        model = search.fit_logistic(rows, [int(r[0] > 0) for r in rows])
        self.assertGreater(search.predict(model, [1.0]), 0.8)
        self.assertLess(search.predict(model, [-1.0]), 0.2)

    def _table(self, n=1000, seed=5):                         # 2016-01-04 to about 2019-10
        return table(walks(("SPY", "IEF", "GLD", "SSO", "BIL"), n, seed), "2016-01-04")

    def test_needs_a_year_of_known_weeks(self):
        t = self._table()
        rule = search.WeeklyModel("SSO")
        self.assertIsNone(rule(t.history(300)))             # features known, but no year of results yet
        self.assertIn(rule(t.history(900)), ({"SSO": 1.0}, {"BIL": 1.0}))

    def test_changing_later_prices_never_changes_a_decision(self):
        t = self._table()
        i = 960
        before = search.WeeklyModel("SSO")(t.history(i))
        rng = random.Random(1)
        for s in t.closes:
            for k in range(i, len(t.dates)):
                t.closes[s][k] *= 1 + rng.uniform(-0.3, 0.3)
                t.opens[s][k] *= 1 + rng.uniform(-0.3, 0.3)
        self.assertEqual(search.WeeklyModel("SSO")(t.history(i)), before)

    def test_the_model_of_a_year_uses_only_weeks_known_before_it(self):
        t = self._table()
        y0 = next(i for i, d in enumerate(t.dates) if d.startswith("2018"))
        rule = search.WeeklyModel("SSO")
        model = rule.model(t.history(y0), y0)
        self.assertIsNotNone(model)
        rng = random.Random(2)
        for k in range(y0, len(t.dates)):                   # change everything from that year on
            t.closes["SPY"][k] *= 1 + rng.uniform(-0.3, 0.3)
        again = search.WeeklyModel("SSO").model(t.history(y0), y0)
        self.assertEqual(model, again)

    def test_one_decision_per_week(self):
        t = self._table()
        rule = search.WeeklyModel("SSO")
        targets = backtest.current_targets(search.candidates()["ml_x2"], t)
        for i in range(800, 990):
            if not backtest.week_start(t.dates, i):
                self.assertEqual(targets[i], targets[i - 1], t.dates[i])
        self.assertEqual(rule(t.history(905)), targets[905])


class SearchTest(FastModel, unittest.TestCase):
    def test_gate(self):
        def res(total, fall):
            return {"metrics": {"total_return": total, "max_fall": fall}}
        spy, bills = res(0.30, 0.25), res(0.10, 0.0)
        self.assertTrue(search.verdict(res(0.40, 0.30), spy, bills)["passes"])
        self.assertFalse(search.verdict(res(0.25, 0.10), spy, bills)["passes"])
        self.assertFalse(search.verdict(res(0.90, 0.55), spy, bills)["passes"])

    def test_monthly(self):
        run = backtest.Run([1000.0, 1100.0, 1100.0, 1045.0])
        m = search.monthly(run, 1000.0, ["2022-01-30", "2022-01-31", "2022-02-01", "2022-02-02"])
        self.assertEqual((m["months"], m["up"], m["at_least_5pct"]), (2, 1, 1))
        self.assertAlmostEqual(m["worst"], -0.05)

    def test_whole_search_on_made_up_prices(self):
        n = 1900                                            # 2016-01-04 to about mid-2023
        t = table(walks(search.search_symbols(), n, seed=3), "2016-01-04")
        out = search.run_search(t)
        json.dumps(out)
        self.assertEqual(out["periods"]["test"][0], "2022-01-03")
        self.assertLess(out["periods"]["design"][0], "2019-01-01")
        self.assertEqual(out["variants_tried_total"], 16)
        keys = ("tom_spy", "tom_x2", "ml_x2", "halloween", "halloween_x2", "vol_managed_x2")
        for k in keys:
            p = out["portfolios"][k]
            self.assertEqual(p["kind"], "candidate")
            self.assertIn("passes", p["verdict"])
            self.assertIn("passes", p["verdict"]["design"])
            self.assertGreater(p["monthly_test"]["months"], 12)
        self.assertIsNone(out["portfolios"]["spy_hold"]["verdict"])
        self.assertTrue(set(out["passed"]) <= set(keys))


if __name__ == "__main__":
    unittest.main()
