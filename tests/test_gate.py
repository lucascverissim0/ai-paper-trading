"""Offline tests of the February real-money checks (bot/gate.py): no network, no broker.

Run with:  python3 -m unittest tests.test_gate
"""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from bot import config, gate

# Trading days around the start: 2026-12-25 and 2027-01-01 are market holidays (not in the calendar).
DAYS = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22",
        "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04"]
REAL = {"broker": "Trade Republic", "capital_eur": 1000.0, "fee_per_order_eur": 1.0,
        "trend_twin": {"name": "Twin", "isin": "IE0000000001", "price_eur": 60.75, "price_date": "2026-10-27",
                       "listed": None, "fractional": None},
        "listed": {}, "fractional": {}}
RATE = {"date": "2026-12-11", "rate": 1.08, "stale": False, "source": "test"}


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def stock_day(day: str, at: str = "15:05", status: str = "ok", **extra) -> dict:
    d = {"date": day, "decision_status": status, "decided_at": f"{day}T{at}:00Z", "equity": 100000.0,
         "api_cost_usd": 0.0, "orders": [], "prices": {}, "weights": {}}
    d.update(extra)
    return d


def orch_day(day: str, at: str = "15:31", signal: str = "BIL", shadows: dict | None = None, **extra) -> dict:
    d = {"date": day, "status": "ok", "decided_at": f"{day}T{at}:00Z", "as_of": day,
         "strategy_targets": {"nasdaq_trend": {signal: 1.0}, "nasdaq_x2": {"BIL": 1.0}},
         "shadows": shadows or {}}
    d.update(extra)
    return d


class OnTime(unittest.TestCase):
    def test_counts_from_the_first_day_and_only_after_the_deadline(self):
        counted = gate.due_days(DAYS, utc("2026-12-17T16:59"))
        self.assertEqual(counted, ["2026-12-15", "2026-12-16"])   # 12-14 before the start; 12-17 not due yet
        self.assertIn("2026-12-17", gate.due_days(DAYS, utc("2026-12-17T17:00")))

    def test_holidays_are_not_counted(self):
        counted = gate.due_days(DAYS, utc("2027-01-05T00:00"))
        self.assertNotIn("2026-12-25", counted)
        self.assertNotIn("2027-01-01", counted)
        self.assertEqual(len(counted), 13)

    def test_nothing_after_the_decision_day(self):
        days = ["2027-02-16", "2027-02-17", "2027-02-18"]
        self.assertEqual(gate.due_days(days, utc("2027-03-01T00:00")), ["2027-02-16", "2027-02-17"])
        self.assertEqual(gate.passed_days(days, utc("2027-03-01T00:00")), days)   # the watchdog goes on

    def test_missing_late_unrecorded_and_failed_days_are_misses(self):
        ledger = {"days": [stock_day("2026-12-15"),
                           stock_day("2026-12-16", at="17:01"),
                           {"date": "2026-12-17", "decision_status": "ok"},
                           stock_day("2026-12-18", status="no_data"),
                           stock_day("2026-12-22", status="waiting")]}
        counted = ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"]
        c = gate.check_on_time(ledger, counted, "decision_status", gate.STOCK_OK)
        self.assertEqual(c["status"], gate.FAIL)
        whys = {m["date"]: m["why"] for m in c["misses"]}
        self.assertEqual(set(whys), {"2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"})
        self.assertIn("late, at 17:01", whys["2026-12-16"])
        self.assertIn("not recorded", whys["2026-12-17"])
        self.assertIn("no_data", whys["2026-12-18"])
        self.assertEqual(whys["2026-12-21"], "no decision saved")
        self.assertIn("2 of 6", c["detail"])

    def test_all_on_time_passes_and_nothing_counted_waits(self):
        ledger = {"days": [stock_day("2026-12-15"), stock_day("2026-12-16", status="waiting")]}
        self.assertEqual(gate.check_on_time(ledger, ["2026-12-15", "2026-12-16"], "decision_status",
                                            gate.STOCK_OK)["status"], gate.PASS)
        self.assertEqual(gate.check_on_time(ledger, [], "decision_status", gate.STOCK_OK)["status"], gate.WAIT)


class Budget(unittest.TestCase):
    def test_projection_from_recent_runs(self):
        ledger = {"api_cost_usd": 10.0, "days": [{"api_cost_usd": 1.0}, {"api_cost_usd": 0.0}]}
        c = gate.check_budget_stock(ledger, DAYS, "2026-12-30")   # 2 trading days left in DAYS
        self.assertEqual(c["projected_usd"], 11.0)
        self.assertEqual(c["status"], gate.PASS)

    def test_over_budget_fails(self):
        ledger = {"api_cost_usd": config.API_BUDGET_USD - 1, "days": [{"api_cost_usd": 1.0}]}
        self.assertEqual(gate.check_budget_stock(ledger, DAYS, "2026-12-15")["status"], gate.FAIL)


class Result(unittest.TestCase):
    def test_stock_needs_ahead_and_smaller_fall(self):
        s = {"strat_net_usd": -38.38, "bench_net_usd": -60.43, "strat_drawdown": 0.0187, "bench_drawdown": 0.0612,
             "today": "2026-12-11"}
        self.assertEqual(gate.check_result_stock(s)["status"], gate.PASS)
        self.assertEqual(gate.check_result_stock({**s, "strat_drawdown": 0.07})["status"], gate.FAIL)
        self.assertEqual(gate.check_result_stock({**s, "strat_net_usd": -70})["status"], gate.FAIL)
        self.assertEqual(gate.check_result_stock(None)["status"], gate.WAIT)

    def test_trend_line_and_worst_fall(self):
        orch = {"days": [orch_day("2026-12-08"),
                         orch_day("2026-12-09", shadows={"nasdaq_trend": 997.5, "spy_hold": 999.67}),
                         orch_day("2026-12-10", shadows={"nasdaq_trend": 997.6, "spy_hold": 1000.21}),
                         orch_day("2026-12-11", shadows={"nasdaq_trend": 997.7, "spy_hold": 970.88})]}
        line = gate.trend_line(orch)
        self.assertEqual(len(line), 3)                      # the first day has no line yet
        c = gate.check_result_trend(line)
        self.assertEqual(c["status"], gate.PASS)
        self.assertAlmostEqual(c["spy_fall"], 1 - 970.88 / 1000.21, places=4)
        self.assertAlmostEqual(c["fall"], 1 - 997.5 / 1000.0, places=4)
        self.assertEqual(gate.check_result_trend([])["status"], gate.WAIT)


class RealSize(unittest.TestCase):
    def test_whole_share_gap(self):
        self.assertAlmostEqual(gate.whole_share_gap(1000, 60.75), 1 - 16 * 60.75 / 1000)
        self.assertEqual(gate.whole_share_gap(100, 115), 1.0)       # not even one share
        self.assertEqual(gate.whole_share_gap(100, 50), 0.0)

    def test_stock_positions_too_big_without_fractions(self):
        ledger = {"days": [stock_day("2026-12-15", weights={"HAE": 0.10, "XYZ": 0.20},
                                     prices={"HAE": 125.0, "XYZ": 10.8})]}
        ok = {"status": gate.PASS}
        c = gate.check_real_stock(ledger, ok, REAL, 1.08)
        self.assertEqual(c["status"], gate.FAIL)
        self.assertEqual(c["too_big"], 1)
        self.assertEqual(c["worst"][0]["symbol"], "HAE")
        frac = {**REAL, "fractional": {"HAE": True}}
        self.assertEqual(gate.check_real_stock(ledger, ok, frac, 1.08)["status"], gate.PASS)

    def test_real_size_follows_the_result(self):
        ledger = {"days": [stock_day("2026-12-15", weights={"XYZ": 0.20}, prices={"XYZ": 10.8})]}
        self.assertEqual(gate.check_real_stock(ledger, {"status": gate.FAIL}, REAL, 1.08)["status"], gate.FAIL)
        self.assertEqual(gate.check_real_stock(ledger, {"status": gate.WAIT}, REAL, 1.08)["status"], gate.WAIT)

    def test_one_euro_on_1000_is_the_modelled_fee(self):
        self.assertIn("the same share", gate._fees_note(REAL))
        self.assertIn("not the same", gate._fees_note({**REAL, "fee_per_order_eur": 2.0}))

    def test_trend_twin(self):
        c = gate.check_real_trend({"status": gate.PASS}, REAL)
        self.assertEqual(c["status"], gate.PASS)
        self.assertEqual(c["shares"], 16)
        dear = {**REAL, "trend_twin": {**REAL["trend_twin"], "price_eur": 1100.0}}
        self.assertEqual(gate.check_real_trend({"status": gate.PASS}, dear)["status"], gate.FAIL)
        dear["trend_twin"]["fractional"] = True
        self.assertEqual(gate.check_real_trend({"status": gate.PASS}, dear)["status"], gate.PASS)


class Buyable(unittest.TestCase):
    def test_states(self):
        self.assertEqual(gate.check_buyable(["A", "B"], {"A": True}, "x")["status"], gate.WAIT)
        self.assertEqual(gate.check_buyable(["A", "B"], {"A": True, "B": False}, "x")["status"], gate.FAIL)
        self.assertEqual(gate.check_buyable(["A", "B"], {"A": True, "B": True}, "x")["status"], gate.PASS)

    def test_stock_symbols_from_decisions_only(self):
        ledger = {"days": [stock_day("2026-12-15", weights={"A": 0.1, "B": 0.0}),
                           stock_day("2026-12-16", status="waiting", weights_before={"C": 0.1})]}
        self.assertEqual(gate.stock_symbols(ledger), ["A"])


class Orders(unittest.TestCase):
    def test_stock_orders_at_real_size(self):
        day = stock_day("2026-12-15", weights={"HAE": 0.10}, prices={"HAE": 108.0},
                        orders=[{"symbol": "HAE", "side": "buy", "filled_usd": 10000.0, "status": "filled"}],
                        stop_orders=[{"symbol": "HAE", "stop_price": 97.2}])
        lines = gate.order_lines("2026-12-15", {"days": [day]}, None, REAL, 1.08)
        self.assertIn("AI stock picker: buy HAE for about 100 EUR.", lines)
        self.assertTrue(any("stop-loss for HAE at $97.20 (about 90.00 EUR" in x for x in lines))
        view = gate.stock_orders({"days": [day], "stops": {"HAE": 97.2}}, REAL, 1.08)
        self.assertEqual(view["holdings"][0]["amount_eur"], 100.0)
        self.assertEqual(view["holdings"][0]["whole_shares"], 1)

    def test_holdings_survive_a_day_that_ended_early(self):
        ok = stock_day("2026-12-15", weights={"HAE": 0.1, "XYZ": 0.2}, prices={"HAE": 108.0, "XYZ": 10.8})
        stopped = stock_day("2026-12-16", status="no_data", stop_fills=[{"symbol": "XYZ"}])
        view = gate.stock_orders({"days": [ok, stopped]}, REAL, 1.08)
        self.assertEqual([h["symbol"] for h in view["holdings"]], ["HAE"])   # XYZ was sold by its stop-loss
        self.assertEqual(view["holdings"][0]["price_eur"], 100.0)

    def test_order_lines_for_one_candidate(self):
        day = stock_day("2027-01-04", orders=[{"symbol": "HAE", "side": "buy", "filled_usd": 10000.0,
                                               "status": "filled"}])
        orch = {"days": [orch_day("2026-12-31"), orch_day("2027-01-04", signal="QQQ")]}
        both = gate.order_lines("2027-01-04", {"days": [day]}, orch, REAL, 1.08)
        self.assertEqual(len(both), 2)
        only_trend = gate.order_lines("2027-01-04", {"days": [day]}, orch, REAL, 1.08, (gate.TREND,))
        self.assertEqual(only_trend, ["Trend rule: buy Twin (IE0000000001) with all the money."])
        only_stock = gate.order_lines("2027-01-04", {"days": [day]}, orch, REAL, 1.08, (gate.STOCK,))
        self.assertEqual(only_stock, ["AI stock picker: buy HAE for about 100 EUR."])

    def test_quiet_day_has_no_orders(self):
        day = stock_day("2026-12-16", status="waiting", weights_before={"HAE": 0.1})
        self.assertEqual(gate.order_lines("2026-12-16", {"days": [day]}, None, REAL, 1.08), [])
        view = gate.stock_orders({"days": [day]}, REAL, 1.08)
        self.assertEqual([h["symbol"] for h in view["holdings"]], ["HAE"])

    def test_trend_switch_makes_an_order(self):
        orch = {"days": [orch_day("2026-12-15"), orch_day("2026-12-16"), orch_day("2027-01-04", signal="QQQ")]}
        self.assertEqual(gate.order_lines("2026-12-16", None, orch, REAL, 1.08), [])
        lines = gate.order_lines("2027-01-04", None, orch, REAL, 1.08)
        self.assertEqual(lines, ["Trend rule: buy Twin (IE0000000001) with all the money."])
        view = gate.trend_orders(orch, REAL)
        self.assertEqual((view["signal"], view["order"]), ("QQQ", "buy"))
        self.assertIn("about 16 shares", view["hold"])

    def test_no_signal_recorded_before_the_field(self):
        orch = {"days": [{"date": "2026-12-11", "status": "ok"}, orch_day("2026-12-15", signal="QQQ")]}
        self.assertEqual(gate.order_lines("2026-12-15", None, orch, REAL, 1.08), [])   # no earlier signal known


class Build(unittest.TestCase):
    def _inputs(self):
        ledger = {"start_date": "2026-11-13", "api_cost_usd": 6.0, "stops": {},
                  "days": [stock_day(d, api_cost_usd=0.1, weights={"XYZ": 0.2}, prices={"XYZ": 10.8})
                           for d in DAYS[1:]]}
        orch = {"start_date": "2026-12-08",
                "days": [orch_day(d, shadows={"nasdaq_trend": 1001.0, "spy_hold": 990.0}) for d in DAYS[1:]]}
        summary = {"strat_net_usd": 10.0, "bench_net_usd": -5.0, "strat_drawdown": 0.01, "bench_drawdown": 0.05,
                   "today": "2027-01-04"}
        real = json.loads(json.dumps(REAL))
        real["listed"] = {"XYZ": True}
        real["trend_twin"]["listed"] = True
        return ledger, orch, summary, real

    def test_open_before_the_decision_day(self):
        ledger, orch, summary, real = self._inputs()
        page = gate.build(ledger, orch, summary, real, DAYS, utc("2027-01-05T00:00"), RATE)
        self.assertFalse(page["final"])
        self.assertEqual([c["verdict"] for c in page["candidates"]], [gate.OPEN, gate.OPEN])
        self.assertEqual([c["passed"] for c in page["candidates"]], [5, 5])
        self.assertIn("Decision on 2027-02-17", page["outcome"])
        self.assertEqual([x["name"] for x in page["candidates"][0]["checks"]], list(gate.CHECK_NAMES))

    def test_final_outcomes(self):
        ledger, orch, summary, real = self._inputs()
        days = DAYS + ["2027-02-17"]
        ledger["days"].append(stock_day("2027-02-17", weights={"XYZ": 0.2}, prices={"XYZ": 10.8}))
        orch["days"].append(orch_day("2027-02-17", shadows={"nasdaq_trend": 1001.0, "spy_hold": 990.0}))
        after = utc("2027-02-17T17:45")
        # Days between 2027-01-04 and the decision day are missing from this short calendar: none is counted.
        page = gate.build(ledger, orch, summary, real, days, after, RATE)
        self.assertTrue(page["final"])
        self.assertEqual([c["verdict"] for c in page["candidates"]], [gate.PASS, gate.PASS])
        self.assertIn("Both pass", page["outcome"])
        self.assertEqual(page["decision"]["winner"], gate.TREND)
        ledger["days"].pop()                                  # the stock picker misses the decision day
        page = gate.build(ledger, orch, summary, real, days, after, RATE)
        self.assertEqual([c["verdict"] for c in page["candidates"]], [gate.FAIL, gate.PASS])
        self.assertIn("the trend rule gets the 1,000 EUR", page["outcome"])
        real["trend_twin"]["listed"] = False                  # neither passes
        page = gate.build(ledger, orch, summary, real, days, after, RATE)
        self.assertIsNone(page["decision"]["winner"])
        self.assertIn("Neither passes", page["outcome"])

    def test_decision_is_kept_once_made(self):
        ledger, orch, summary, real = self._inputs()
        days = DAYS + ["2027-02-17"]
        ledger["days"].append(stock_day("2027-02-17", weights={"XYZ": 0.2}, prices={"XYZ": 10.8}))
        orch["days"].append(orch_day("2027-02-17", shadows={"nasdaq_trend": 1001.0, "spy_hold": 990.0}))
        early = gate.build(ledger, orch, summary, real, days, utc("2027-02-17T17:44"), RATE)
        self.assertIsNone(early["decision"])                  # within the grace: not taken yet
        first = gate.build(ledger, orch, summary, real, days, utc("2027-02-17T17:45"), RATE)
        self.assertEqual(first["decision"]["verdicts"], {gate.STOCK: gate.PASS, gate.TREND: gate.PASS})
        worse = {**summary, "strat_net_usd": -50.0}           # later data: the stock picker falls behind SPY
        later = gate.build(ledger, orch, worse, real, days, utc("2027-02-20T12:00"), RATE, previous=first)
        self.assertEqual(later["decision"], first["decision"])
        self.assertEqual([c["verdict"] for c in later["candidates"]], [gate.PASS, gate.PASS])
        self.assertEqual(later["candidates"][0]["checks"][2]["status"], gate.FAIL)   # the check itself is current
        self.assertEqual(later["outcome"], first["outcome"])


class Inputs(unittest.TestCase):
    CSV = ("KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n"
           "EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-12-11,1.082,A\n")

    def test_ecb_rate(self):
        self.assertEqual(gate.parse_ecb_csv(self.CSV), ("2026-12-11", 1.082))
        r = gate.eur_usd(lambda url: self.CSV, None)
        self.assertEqual((r["rate"], r["stale"]), (1.082, False))

    def test_ecb_failure_keeps_the_last_rate(self):
        def broken(url):
            raise OSError("down")
        r = gate.eur_usd(broken, {"date": "2026-12-10", "rate": 1.0855, "stale": False, "source": "ECB"})
        self.assertEqual((r["rate"], r["stale"]), (1.0855, True))
        r = gate.eur_usd(lambda url: "garbage", None)
        self.assertEqual((r["rate"], r["stale"]), (config.GATE_FALLBACK_EUR_USD, True))

    def test_saved_only_when_more_than_the_time_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "gate.json")
            self.assertTrue(gate.save_if_changed(path, {"updated_at": "a", "x": 1}))
            self.assertFalse(gate.save_if_changed(path, {"updated_at": "b", "x": 1}))
            self.assertTrue(gate.save_if_changed(path, {"updated_at": "c", "x": 2}))

    def test_real_money_file_is_valid(self):
        real = json.loads(Path(config.REAL_MONEY_PATH).read_text())
        self.assertEqual(real["broker"], "Trade Republic")
        self.assertEqual(real["capital_eur"], 1000.0)
        self.assertGreater(real["trend_twin"]["price_eur"], 0)


if __name__ == "__main__":
    unittest.main()
