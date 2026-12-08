"""Offline tests of the strategy orchestrator (bot/orchestrator.py): made-up prices, a fake broker and a fake
Claude. No network, no AI.

Run with:  python3 -m unittest tests.test_orchestrator
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from bot import backtest, brain, config, regime, strategies
from bot import orchestrator as orch
from bot.backtest import Table
from tests.test_strategies import business_days, random_walks

DAYS = business_days("2024-06-03", 640)                       # Monday 3 June 2024 to November 2026
CLOSES = random_walks(strategies.all_symbols(), len(DAYS), seed=11)
RAW = {s: [{"t": f"{d}T05:00:00Z", "o": rows[i - 1] if i else rows[0], "c": rows[i]} for i, d in enumerate(DAYS)]
       for s, rows in CLOSES.items()}
MONDAY = next(i for i, d in enumerate(DAYS) if d >= "2026-03-02")   # Monday 2 March 2026, a month's first day
KEPT = ["nasdaq_trend", "defensive"]


def fake_lab(kept=KEPT) -> dict:
    """The fields of docs/data/strategy_backtest.json the orchestrator reads. Defensive did best in downtrends
    and crises in the design period, the Nasdaq-100 trend elsewhere."""
    flat = {r: {"days": 40, "return": 0.01} for r in regime.REGIMES}
    portfolios = {}
    for i, k in enumerate(strategies.STRATEGIES):
        metrics = {"total_return": 0.05 * i, "max_fall": 0.2, "days": 1000}
        portfolios[k] = {"design": {"1000": metrics}, "test": {"1000": metrics},
                         "by_regime": {"design": flat, "test": flat},
                         "verdict": {"kept": k in kept, "why": "made up"}}
    portfolios["defensive"]["by_regime"] = {
        "design": {**flat, "bear": {"days": 40, "return": 0.2}, "crisis": {"days": 40, "return": 0.3}}, "test": flat}
    return {"periods": {"design": ["2017-01-04", "2021-12-31"], "test": ["2022-01-03", "2026-12-07"]},
            "kept": list(kept), "switcher_map": {r: "nasdaq_x3" for r in regime.REGIMES}, "portfolios": portfolios}


class FakeBroker:
    """Paper account 2 on the made-up prices: market orders fill at the day's open."""

    def __init__(self, day: int, cash: float = 100_000.0, positions: dict | None = None, is_open: bool = True):
        self.i, self.cash_, self.pos, self.is_open = day, cash, dict(positions or {}), is_open
        self.placed: list[dict] = []
        self.cancels = 0

    def price(self, symbol: str) -> float:
        return RAW[symbol][self.i]["o"]

    def clock(self) -> dict:
        return {"is_open": self.is_open, "timestamp": f"{DAYS[self.i]}T10:30:00-05:00"}

    def equity(self) -> float:
        return self.cash_ + sum(q * self.price(s) for s, q in self.pos.items())

    def cash(self) -> float:
        return self.cash_

    def account(self) -> dict:
        return {"id": "account-2", "equity": str(self.equity()), "last_equity": str(self.equity()),
                "cash": str(self.cash_)}

    def positions_detail(self) -> list[dict]:
        return [{"symbol": s, "qty": str(q), "market_value": str(q * self.price(s)), "avg_entry_price": "1",
                 "current_price": str(self.price(s))} for s, q in self.pos.items() if q > 0]

    def bars(self, symbols, timeframe, start, end, feed, adjustment="raw"):
        assert timeframe == "1Day" and adjustment == "all"
        return {s: [b for b in RAW[s] if start <= b["t"] < end] for s in symbols if s in RAW}

    def latest_prices(self, symbols) -> dict:
        return {s: self.price(s) for s in symbols if s in RAW}

    def cancel_open_orders(self) -> None:
        self.cancels += 1

    def _fill(self, symbol: str, side: str, qty: float) -> dict:
        p = self.price(symbol)
        self.cash_ += qty * p if side == "sell" else -qty * p
        self.pos[symbol] = self.pos.get(symbol, 0) + (qty if side == "buy" else -qty)
        if self.pos[symbol] <= 0:
            del self.pos[symbol]
        self.placed.append({"id": f"o{len(self.placed)}", "symbol": symbol, "side": side, "qty": qty, "price": p})
        return {"id": self.placed[-1]["id"]}

    def market_order(self, symbol: str, side: str, qty: int) -> dict:
        return self._fill(symbol, side, qty)

    def close_position(self, symbol: str) -> dict:
        return self._fill(symbol, "sell", self.pos[symbol])

    def wait_final(self, order_id: str) -> dict:
        o = next(o for o in self.placed if o["id"] == order_id)
        return {"id": order_id, "status": "filled", "filled_qty": str(o["qty"]), "filled_avg_price": str(o["price"])}


class FakeAI:
    def __init__(self, *answers: brain.Decision):
        self.answers = list(answers)
        self.calls: list[tuple[str, str, set]] = []

    def decide(self, system: str, prompt: str, allowed: set) -> brain.Decision:
        self.calls.append((system, prompt, set(allowed)))
        return self.answers.pop(0)


def ok(weights: dict, cost: float = 0.10) -> brain.Decision:
    return brain.Decision("ok", weights, "made-up reason", cost)


def bad(cost: float = 0.05) -> brain.Decision:
    return brain.Decision("bad_output", None, "", cost)


def run(day: int, state, ai, lab=None, broker=None, saves=None):
    broker = broker or FakeBroker(day)
    save = (lambda s: saves.append(copy.deepcopy(s))) if saves is not None else (lambda s: None)
    return orch.run_once(broker, ai, copy.deepcopy(state), lab or fake_lab(), save,
                         lambda today: ("briefing text", "economy text"))


class PureTest(unittest.TestCase):
    def test_snap(self):
        self.assertEqual(orch.snap({"a": 0.33, "b": 0.33, "c": 0.34}), {"a": 0.3, "b": 0.3, "c": 0.3})
        self.assertEqual(orch.snap({"a": 0.8, "b": 0.5}), {"a": 0.5, "b": 0.5})       # over 100%: largest trimmed
        self.assertEqual(orch.snap({"a": 0.04, "b": -1, "c": float("nan"), "d": 0.26}), {"d": 0.3})
        self.assertEqual(orch.snap({}), {})

    def test_etf_targets(self):
        out = orch.etf_targets({"x": 0.5, "y": 0.3, "z": 0.2},
                               {"x": {"SPY": 1.0}, "y": {"SPY": 0.5, "BIL": 0.5}, "z": None})
        self.assertEqual(out, {"BIL": 0.15, "SPY": 0.65})   # z cannot decide: its 20% stays cash

    def test_ask_due(self):
        self.assertEqual(orch.ask_due({}, "2026-03-03", "bull_calm", KEPT), "first split")
        state = {"last_choice": {"date": "2026-03-02", "regime": "bull_calm", "mix": {"defensive": 1.0}}}
        self.assertIsNone(orch.ask_due(state, "2026-03-06", "bull_calm", KEPT))       # same week, same condition
        self.assertEqual(orch.ask_due(state, "2026-03-09", "bull_calm", KEPT), "new week")
        self.assertIn("market condition changed", orch.ask_due(state, "2026-03-03", "bear", KEPT))
        self.assertIn("no longer kept", orch.ask_due(state, "2026-03-03", "bull_calm", ["nasdaq_trend"]))

    def test_asks_this_week(self):
        state = {"days": [{"date": "2026-02-27", "asked": True}, {"date": "2026-03-02", "asked": True},
                          {"date": "2026-03-03", "asked": False}, {"date": "2026-03-04", "asked": True}]}
        self.assertEqual(orch.asks_this_week(state, "2026-03-05"), 2)

    def test_fallback(self):
        self.assertEqual(orch.fallback({}, KEPT, "defensive")[0], {"defensive": 1.0})
        self.assertEqual(orch.fallback({}, [], None)[0], {})
        last = {"last_choice": {"mix": {"defensive": 0.5, "sp500_x2": 0.5}}}
        self.assertEqual(orch.fallback(last, KEPT, "nasdaq_trend"), ({"defensive": 0.5}, "Claude's last split"))

    def test_kept_switcher_map(self):
        m = orch.kept_switcher_map(fake_lab(), KEPT)
        self.assertEqual((m["bear"], m["crisis"], m["bull_calm"]), ("defensive", "defensive", "nasdaq_trend"))
        self.assertEqual(set(m), set(regime.REGIMES))
        self.assertEqual(orch.kept_switcher_map(fake_lab([]), []), {})

    def test_parse_mix_and_schema(self):
        raw = [{"strategy": "defensive", "weight": 0.4}, {"strategy": "defensive", "weight": 0.1},
               {"strategy": "unknown", "weight": 0.5}, {"strategy": "nasdaq_trend", "weight": "x"},
               {"strategy": "nasdaq_trend", "weight": -0.2}, "junk"]
        self.assertEqual(orch.parse_mix(raw, set(KEPT)), {"defensive": 0.5})
        self.assertEqual(orch.parse_mix("junk", set(KEPT)), {})
        schema = orch.output_schema(KEPT)
        self.assertEqual(schema["properties"]["mix"]["items"]["properties"]["strategy"]["enum"], sorted(KEPT))
        json.dumps(schema)

    def test_lab_problem(self):
        self.assertIsNone(orch.lab_problem(fake_lab()))
        old = fake_lab()
        old["kept"] = ["index_trend"]             # a key from older code
        self.assertIn("index_trend", orch.lab_problem(old))
        broken = fake_lab()
        del broken["portfolios"]["defensive"]["test"]
        self.assertEqual(orch.lab_problem(broken), "it is incomplete")
        self.assertEqual(orch.lab_problem({}), "it is incomplete")

    def test_targets_today_matches_the_lab(self):
        lo, hi = MONDAY - 300, MONDAY + 17
        full = backtest.load_table({s: rows[lo:hi] for s, rows in RAW.items()})
        for key, strategy in strategies.STRATEGIES.items():
            series = backtest.current_targets(strategy, full)
            for n in (MONDAY - 1, MONDAY, MONDAY + 1, MONDAY + 16):   # Friday 27 Feb, month start, mid-month
                k = n - lo
                prefix = Table(full.dates[:k], {s: v[:k] for s, v in full.opens.items()},
                               {s: v[:k] for s, v in full.closes.items()})
                self.assertEqual(orch.targets_today(strategy, prefix, series[:k], DAYS[n]), series[k], (key, n))


@mock.patch.object(regime, "label", return_value="bull_calm")
class RunTest(unittest.TestCase):
    def first_day(self, *answers):
        ai = FakeAI(*answers)
        broker = FakeBroker(MONDAY)
        state, message = run(MONDAY, None, ai, broker=broker)
        return state, message, ai, broker

    def test_first_day_asks_claude_and_trades(self, _label):
        state, message, ai, broker = self.first_day(*[ok({"nasdaq_trend": 0.62, "defensive": 0.41})] * 3)
        day = state["days"][-1]
        self.assertEqual(len(ai.calls), 3)
        system, prompt, allowed = ai.calls[0]
        self.assertEqual(allowed, set(KEPT))
        self.assertIn("- nasdaq_trend (", prompt)
        self.assertIn("- defensive (", prompt)
        self.assertNotIn("- sp500_x3 (", prompt)                       # only kept strategies are offered
        self.assertIn("briefing text", prompt)
        self.assertIn("{", orch.SYSTEM_PROMPT)                         # formatted: no placeholder left
        self.assertNotIn("{", system)
        self.assertEqual(state["last_choice"]["mix"], {"defensive": 0.4, "nasdaq_trend": 0.6})  # 103%, then snapped
        self.assertEqual((day["asked"], day["decision_status"], day["mix_source"]), (True, "ok", "Claude"))
        self.assertAlmostEqual(sum(day["targets"].values()), 1.0)
        self.assertEqual({o["symbol"] for o in broker.placed}, set(day["targets"]))
        self.assertEqual(state["own_symbols"], sorted(day["targets"]))
        self.assertGreaterEqual(broker.cash_, 0)
        self.assertAlmostEqual(state["api_cost_usd"], 0.30)
        self.assertEqual(state["start_date"], DAYS[MONDAY])
        self.assertEqual(day["shadows"], {})                           # the first day is not completed yet
        self.assertIn("Claude", message)

    def test_costs_are_saved_as_they_are_spent(self, _label):
        saves = []
        run(MONDAY, None, FakeAI(*[ok({"defensive": 1.0}, cost=0.2)] * 3), saves=saves)
        self.assertEqual([round(s["api_cost_usd"], 2) for s in saves][:3], [0.2, 0.4, 0.6])
        self.assertTrue(any(s["last_choice"] for s in saves))         # saved before any order is placed

    def test_same_week_keeps_the_split(self, _label):
        state, *_ = self.first_day(*[ok({"defensive": 1.0})] * 3)
        ai = FakeAI()
        state, _ = run(MONDAY + 1, state, ai)
        day = state["days"][-1]
        self.assertEqual(ai.calls, [])
        self.assertEqual((day["asked"], day["mix"], day["mix_source"]), (False, {"defensive": 1.0}, "Claude's last split"))
        self.assertIn("defensive", day["shadows"])                     # day 1 is now a completed day
        self.assertEqual(set(day["shadows"]), set(KEPT) | {"spy_hold", "switcher"})
        self.assertGreater(day["account_value"], 900)

    def test_a_new_week_or_condition_asks_again(self, label):
        state, *_ = self.first_day(*[ok({"defensive": 1.0})] * 3)
        label.return_value = "bear"
        ai = FakeAI(*[ok({"defensive": 0.5})] * 3)
        state, _ = run(MONDAY + 1, state, ai)
        self.assertIn("market condition changed", state["days"][-1]["why"])
        self.assertEqual(state["last_choice"], {"date": DAYS[MONDAY + 1], "regime": "bear",
                                                "mix": {"defensive": 0.5}, "rationale": "made-up reason"})
        ai = FakeAI(*[ok({"nasdaq_trend": 1.0})] * 3)
        state, _ = run(MONDAY + 5, state, ai)
        self.assertEqual(state["days"][-1]["why"], "new week")
        self.assertEqual(len(ai.calls), 3)

    def test_at_most_three_asks_a_week(self, label):
        state, *_ = self.first_day(*[ok({"defensive": 1.0})] * 3)
        for i, lab_label in ((1, "bear"), (2, "bull_calm"), (3, "bear")):
            label.return_value = lab_label
            ai = FakeAI(*[ok({"defensive": 1.0})] * 3)
            state, _ = run(MONDAY + i, state, ai)
        day = state["days"][-1]
        self.assertEqual(ai.calls, [])                                  # Monday, Tuesday, Wednesday asked
        self.assertIn("3 asks already this week", day["why"])
        self.assertEqual(day["mix"], {"defensive": 1.0})

    def test_no_usable_answer_on_the_first_day_follows_the_switcher(self, _label):
        state, message, ai, _ = self.first_day(bad(), bad())
        day = state["days"][-1]
        self.assertEqual(len(ai.calls), 2)                              # a third answer could not make a majority
        self.assertEqual(day["decision_status"], "no_consensus")
        self.assertEqual(day["mix"], {"nasdaq_trend": 1.0})            # calm uptrend -> the switcher's choice
        self.assertIsNone(state["last_choice"])
        ai = FakeAI(*[ok({"defensive": 1.0})] * 3)
        state, _ = run(MONDAY + 1, state, ai)
        self.assertEqual(state["days"][-1]["why"], "first split")      # asked again the next day

    def test_budget_reached(self, _label):
        state, *_ = self.first_day(*[ok({"defensive": 1.0})] * 3)
        state["api_cost_usd"] = config.ORCH_API_BUDGET_USD - 0.01
        ai = FakeAI()
        state, _ = run(MONDAY + 5, state, ai)
        self.assertEqual(ai.calls, [])
        self.assertEqual(state["days"][-1]["decision_status"], "budget_reached")
        self.assertEqual(state["days"][-1]["mix"], {"defensive": 1.0})

    def test_a_dropped_strategy_is_sold_and_claude_asked(self, _label):
        state, *_ = self.first_day(*[ok({"defensive": 0.5, "nasdaq_trend": 0.5})] * 3)
        ai = FakeAI(*[ok({"nasdaq_trend": 1.0})] * 3)
        state, _ = run(MONDAY + 1, state, ai, lab=fake_lab(["nasdaq_trend"]))
        self.assertIn("no longer kept", state["days"][-1]["why"])
        self.assertEqual(ai.calls[0][2], {"nasdaq_trend"})

    def test_nothing_kept_goes_to_cash(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        held = dict(broker.pos)
        broker.i = MONDAY + 1
        ai = FakeAI()
        state, _ = run(MONDAY + 1, state, ai, lab=fake_lab([]), broker=broker)
        self.assertEqual(ai.calls, [])
        self.assertEqual(state["days"][-1]["mix"], {})
        self.assertEqual(broker.pos, {})
        self.assertEqual({o["symbol"] for o in broker.placed if o["side"] == "sell"}, set(held))

    def test_refuses_shares_it_did_not_buy(self, _label):
        broker = FakeBroker(MONDAY, positions={"SPY": 3})
        with self.assertRaises(SystemExit):
            run(MONDAY, None, FakeAI(), broker=broker)
        self.assertEqual(broker.placed, [])
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        broker.i = MONDAY + 1
        broker.pos["XLE"] = 1                                            # bought by hand on account 2
        with self.assertRaises(SystemExit):
            run(MONDAY + 1, state, FakeAI(), broker=broker)

    def test_closed_market_and_second_run(self, _label):
        state, message = orch.run_once(FakeBroker(MONDAY, is_open=False), FakeAI(), None, fake_lab())
        self.assertIsNone(state)
        self.assertIn("closed", message)
        state, *_ = self.first_day(*[ok({"defensive": 1.0})] * 3)
        again, message = run(MONDAY, state, FakeAI())
        self.assertEqual(len(again["days"]), 1)
        self.assertIn("Already ran", message)


class ViewTest(unittest.TestCase):
    @mock.patch.object(regime, "label", return_value="bull_calm")
    def test_view(self, _label):
        self.assertFalse(orch.view(None, fake_lab(), None, "now")["started"])
        state, _ = run(MONDAY, None, FakeAI(*[ok({"defensive": 1.0})] * 3))
        state, _ = run(MONDAY + 1, state, FakeAI())
        v = orch.view(state, fake_lab(), 100_500.0, "now")
        json.dumps(v)
        self.assertEqual(len(v["curve"]), 1)
        self.assertEqual(v["curve"][0]["date"], DAYS[MONDAY])
        self.assertEqual(v["last_ask"]["date"], DAYS[MONDAY])
        self.assertEqual(v["mix"], {"defensive": 1.0})
        self.assertIsNotNone(v["account"]["value_now"])


class PromptOnRealLabTest(unittest.TestCase):
    def test_prompt_on_a_whole_lab_run(self):
        n = 1000
        walks = random_walks(strategies.all_symbols(), n, seed=3)
        t = Table(business_days("2020-01-01", n), {s: [v[0]] + v[:-1] for s, v in walks.items()},
                  {s: list(v) for s, v in walks.items()})
        lab = json.loads(json.dumps(backtest.run_lab(t)))
        lab["kept"] = sorted(strategies.STRATEGIES)[:3]
        self.assertIsNone(orch.lab_problem(lab))
        mapping = orch.kept_switcher_map(lab, lab["kept"])
        self.assertTrue(set(mapping.values()) <= set(lab["kept"]))
        system = orch.system_prompt(lab)
        prompt = orch.build_prompt(t.dates[-1], "first split", regime.features(t.history(n)), lab, lab["kept"],
                                   {k: None for k in lab["kept"]}, {}, mapping["bull_calm"], mapping, "", "")
        for k in lab["kept"]:
            self.assertIn(f"- {k} (", prompt)
        self.assertIn(lab["periods"]["test"][0], system)


class MainTest(unittest.TestCase):
    ENV = {"DT_ALPACA_KEY_ID": "k2", "DT_ALPACA_SECRET_KEY": "s2", "ALPACA_KEY_ID": "k1", "ALPACA_SECRET_KEY": "s1"}

    def test_refuses_the_stock_picking_account(self):
        same = mock.Mock()
        same.account.return_value = {"id": "one-account"}
        with mock.patch.dict(os.environ, self.ENV), mock.patch("bot.alpaca.AlpacaPaper", return_value=same), \
                mock.patch.object(orch, "run_once") as run_once:
            with self.assertRaises(SystemExit):
                orch.main()
        run_once.assert_not_called()

    def test_needs_the_account_2_keys(self):
        env = dict(self.ENV, DT_ALPACA_KEY_ID="")
        with mock.patch.dict(os.environ, env), mock.patch("bot.alpaca.AlpacaPaper") as paper:
            orch.main()
        paper.assert_not_called()

    def test_waits_for_usable_lab_results(self):
        accounts = iter([{"id": "a2"}, {"id": "a1"}])
        broker = mock.Mock()
        broker.account.side_effect = lambda: next(accounts)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lab.json"
            with mock.patch.dict(os.environ, self.ENV), mock.patch("bot.alpaca.AlpacaPaper", return_value=broker), \
                    mock.patch.object(config, "ORCH_LAB_PATH", str(path)), \
                    mock.patch.object(orch, "run_once") as run_once:
                orch.main()                                               # no lab file yet: nothing done
                old = fake_lab()
                old["kept"] = ["index_trend"]
                path.write_text(json.dumps(old))
                accounts = iter([{"id": "a2"}, {"id": "a1"}])
                with self.assertRaises(SystemExit):
                    orch.main()                                           # results from older code: refused
            run_once.assert_not_called()

    def test_budgets_hold_together(self):
        config.check()
        self.assertLessEqual(config.API_BUDGET_USD + config.DT_API_BUDGET_USD + config.ORCH_API_BUDGET_USD,
                             config.HARD_API_LIMIT_USD)


if __name__ == "__main__":
    unittest.main()
