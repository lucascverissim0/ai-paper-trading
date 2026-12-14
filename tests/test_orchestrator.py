"""Offline tests of the strategy orchestrator (bot/orchestrator.py): made-up prices, a fake broker and a fake
Claude. No network, no AI.

Run with:  python3 -m unittest tests.test_orchestrator
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from bot import backtest, brain, config, regime, strategies
from bot import orchestrator as orch
from bot.backtest import Table
from tests.test_strategies import business_days, random_walks

DAYS = business_days("2024-06-03", 640)                       # Monday 3 June 2024 to November 2026
CLOSES = random_walks(strategies.all_symbols(), len(DAYS), seed=11)
RAW = {s: [{"t": f"{d}T05:00:00Z", "o": rows[i - 1] if i else rows[0], "c": rows[i]} for i, d in enumerate(DAYS)]
       for s, rows in CLOSES.items()}
# The same days without dividends (what the paper account earns): earlier prices higher, as no dividend is
# taken off them.
NO_DIV = {s: [{**b, "o": b["o"] * (1 + 0.0001 * (len(DAYS) - i)), "c": b["c"] * (1 + 0.0001 * (len(DAYS) - i))}
              for i, b in enumerate(rows)] for s, rows in RAW.items()}
MONDAY = next(i for i, d in enumerate(DAYS) if d >= "2026-03-02")   # Monday 2 March 2026, a month's first day
KEPT = ["nasdaq_trend", "defensive"]


def fake_lab(kept=KEPT) -> dict:
    """The fields of docs/data/strategy_backtest.json the orchestrator reads. In the design period defensive did
    best in downtrends and crises, the Nasdaq-100 trend in the three uptrend conditions (no ties)."""
    flat = {r: {"days": 40, "return": 0.01} for r in regime.REGIMES}
    portfolios = {}
    for i, k in enumerate(strategies.STRATEGIES):
        metrics = {"total_return": 0.05 * i, "max_fall": 0.2, "days": 1000}
        portfolios[k] = {"design": {"1000": metrics}, "test": {"1000": metrics},
                         "by_regime": {"design": flat, "test": flat},
                         "verdict": {"kept": k in kept, "why": "made up"}}
    portfolios["defensive"]["by_regime"] = {
        "design": {**flat, "bear": {"days": 40, "return": 0.2}, "crisis": {"days": 40, "return": 0.3}}, "test": flat}
    portfolios["nasdaq_trend"]["by_regime"] = {
        "design": {**flat, **{r: {"days": 40, "return": 0.05} for r in ("bull_calm", "bull_volatile", "correction")}},
        "test": flat}
    return {"periods": {"design": ["2017-01-04", "2021-12-31"], "test": ["2022-01-03", "2026-12-07"]},
            "kept": list(kept), "switcher_map": {r: "nasdaq_x3" for r in regime.REGIMES}, "portfolios": portfolios}


class FakeBroker:
    """Paper account 2 on the made-up prices: market orders fill at the day's open."""

    def __init__(self, day: int, cash: float = 100_000.0, positions: dict | None = None, is_open: bool = True):
        self.i, self.cash_, self.pos, self.is_open = day, cash, dict(positions or {}), is_open
        self.placed: list[dict] = []
        self.cancels = 0
        self.on_order = lambda: None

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
        assert timeframe == "1Day" and adjustment in ("all", "split")
        source = RAW if adjustment == "all" else NO_DIV
        return {s: [b for b in source[s] if start <= b["t"] < end] for s in symbols if s in source}

    def latest_prices(self, symbols) -> dict:
        return {s: self.price(s) for s in symbols if s in RAW}

    def cancel_open_orders(self) -> None:
        self.cancels += 1

    def _fill(self, symbol: str, side: str, qty: float) -> dict:
        self.on_order()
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
        self.assertEqual(orch.asks_this_week({"ask_dates": ["2026-02-27", "2026-03-02", "2026-03-04"]}, "2026-03-05"), 2)
        self.assertEqual(orch.asks_this_week({}, "2026-03-05"), 0)

    def test_trade_due(self):
        target, prices = {"QQQ": 0.6, "BIL": 0.4}, {"QQQ": 500.0, "BIL": 90.0}
        held = {"QQQ": {"qty": 1, "value": 500}, "BIL": {"qty": 4, "value": 360}}
        traded = {"date": "2026-03-02", "targets": dict(target)}
        self.assertEqual(orch.trade_due(None, target, "2026-03-03", {}, 1000, prices), "first trade")
        self.assertIsNone(orch.trade_due(traded, target, "2026-03-31", held, 1000, prices))   # drift: as the lab
        self.assertEqual(orch.trade_due(traded, target, "2026-04-01", held, 1000, prices), "new month")
        self.assertEqual(orch.trade_due(traded, {"QQQ": 1.0}, "2026-03-03", held, 1000, prices), "targets changed")
        self.assertEqual(orch.trade_due(traded, target, "2026-03-03", {"QQQ": held["QQQ"]}, 1000, prices),
                         "holdings do not match the targets")                            # the BIL buy failed
        small = {"QQQ": 0.98, "BIL": 0.02}                                               # 2%: under 3%, never bought
        self.assertIsNone(orch.trade_due({"date": "2026-03-02", "targets": small}, small, "2026-03-03",
                                         {"QQQ": held["QQQ"]}, 1000, prices))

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
        with self.assertRaises(ValueError):                    # percent, not fractions: 50 would mean 100% after
            orch.parse_mix([{"strategy": "defensive", "weight": 50}], set(KEPT))   # scaling, so the answer is unusable
        schema = orch.output_schema(KEPT)
        self.assertIn("0.3 means 30%", schema["properties"]["mix"]["items"]["properties"]["weight"]["description"])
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


class DecideTest(unittest.TestCase):
    """orchestrator.decide() on made-up API answers (no network)."""

    def answer(self, text: str, stop: str = "end_turn") -> brain.Decision:
        response = SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                                   usage={"input_tokens": 1000, "output_tokens": 500})
        client = mock.Mock()
        client.messages.create.return_value = response
        sdk = SimpleNamespace(Anthropic=lambda **kw: client, APITimeoutError=type("T", (Exception,), {}),
                              APIError=type("E", (Exception,), {}))
        with mock.patch.dict(sys.modules, {"anthropic": sdk}):
            decision = orch.decide("system", "prompt", set(KEPT))
        sent = client.messages.create.call_args.kwargs
        self.assertEqual(sent["model"], config.ORCH_MODEL)
        self.assertEqual(sent["output_config"]["format"]["schema"], orch.output_schema(sorted(KEPT)))
        return decision

    def test_answers(self):
        good = self.answer('{"mix": [{"strategy": "defensive", "weight": 0.5}], "rationale": "why"}')
        self.assertEqual((good.status, good.weights, good.rationale), ("ok", {"defensive": 0.5}, "why"))
        self.assertGreater(good.cost_usd, 0)
        cash = self.answer('{"mix": [], "rationale": "all cash"}')
        self.assertEqual((cash.status, cash.weights), ("ok", {}))
        percent = self.answer('{"mix": [{"strategy": "defensive", "weight": 50}], "rationale": "why"}')
        self.assertEqual((percent.status, percent.weights), ("bad_output", None))
        self.assertEqual(self.answer("not json").status, "bad_output")
        self.assertEqual(self.answer("", stop="refusal").status, "refused")
        self.assertEqual(self.answer("{", stop="max_tokens").status, "truncated")


@mock.patch.object(regime, "label", return_value="bull_calm")
class RunTest(unittest.TestCase):
    """One broker through the days, as the real account."""

    def first_day(self, *answers, saves=None):
        ai = FakeAI(*answers)
        broker = FakeBroker(MONDAY)
        state, message = run(MONDAY, None, ai, broker=broker, saves=saves)
        return state, message, ai, broker

    def next_day(self, broker, state, *answers, day=None, lab=None, saves=None):
        broker.i = day if day is not None else broker.i + 1
        ai = FakeAI(*answers)
        state, message = run(broker.i, state, ai, lab=lab, broker=broker, saves=saves)
        return state, message, ai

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
        self.assertEqual(day["trade"], "first trade")
        self.assertAlmostEqual(sum(day["targets"].values()), 1.0)
        self.assertEqual({o["symbol"] for o in broker.placed}, set(day["targets"]))
        self.assertEqual(state["own_symbols"], sorted(day["targets"]))
        self.assertEqual(state["traded"], {"date": DAYS[MONDAY], "targets": day["targets"], "complete": True})
        self.assertGreaterEqual(broker.cash_, 0)
        self.assertAlmostEqual(state["api_cost_usd"], 0.30)
        self.assertEqual(state["ask_dates"], [DAYS[MONDAY]])
        self.assertEqual(state["start_date"], DAYS[MONDAY])
        self.assertEqual(day["shadows"], {})                           # the first day is not completed yet
        self.assertIn("Claude", message)

    def test_costs_and_choices_are_saved_before_they_can_be_lost(self, _label):
        saves, at_first_order = [], []
        ai = FakeAI(*[ok({"defensive": 1.0}, cost=0.2)] * 3)
        broker = FakeBroker(MONDAY)
        broker.on_order = lambda: at_first_order or at_first_order.append(copy.deepcopy(saves[-1]))
        state, _ = run(MONDAY, None, ai, broker=broker, saves=saves)
        self.assertEqual(saves[0]["ask_dates"], [DAYS[MONDAY]])        # the ask counts before it is paid
        self.assertEqual(saves[0]["api_cost_usd"], 0.0)
        self.assertEqual([round(s["api_cost_usd"], 2) for s in saves[1:4]], [0.2, 0.4, 0.6])
        before = at_first_order[0]                                     # the state saved when the first order went out
        self.assertEqual(before["last_choice"]["mix"], {"defensive": 1.0})
        self.assertAlmostEqual(before["api_cost_usd"], 0.6)
        self.assertTrue({o["symbol"] for o in broker.placed} <= set(before["own_symbols"]))

    def test_same_week_keeps_the_split_and_trades_like_the_lab(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        broker.i = MONDAY + 1
        expected_value = (config.REAL_CAPITAL_USD * broker.equity() / state["start_equity"]
                          - state["fees_real_usd"] - state["api_cost_usd"])
        placed = len(broker.placed)
        state, _, ai = self.next_day(broker, state, day=MONDAY + 1)
        day = state["days"][-1]
        self.assertEqual(ai.calls, [])
        self.assertEqual((day["asked"], day["mix"], day["mix_source"]), (False, {"defensive": 1.0}, "Claude's last split"))
        self.assertTrue(day["trade"].startswith("targets unchanged"))   # defensive decides monthly: no order mid-month
        self.assertEqual(len(broker.placed), placed)
        self.assertAlmostEqual(day["account_value"], round(expected_value, 2))
        self.assertIn("defensive", day["shadows"])                     # day 1 is now a completed day
        self.assertEqual(set(day["shadows"]), set(KEPT) | {"spy_hold", "switcher"})
        # SPY held from day 1's open to day 2's close, on prices without dividends (the paper account gets none)
        state, _, _ = self.next_day(broker, state)
        nodiv = backtest.load_table({s: rows[:MONDAY + 2] for s, rows in NO_DIV.items()})
        adjusted = backtest.load_table({s: rows[:MONDAY + 2] for s, rows in RAW.items()})
        spy = backtest.current_targets(strategies.BENCHMARKS["spy_hold"], adjusted)
        expected = backtest.simulate(nodiv, spy, MONDAY, MONDAY + 1, config.REAL_CAPITAL_USD).values[-1]
        with_dividends = backtest.simulate(adjusted, spy, MONDAY, MONDAY + 1, config.REAL_CAPITAL_USD).values[-1]
        self.assertNotAlmostEqual(round(expected, 2), round(with_dividends, 2))   # the check can tell them apart
        self.assertAlmostEqual(state["days"][-1]["shadows"]["spy_hold"], round(expected, 2))
        # a new month: back to the targets, as the lab does
        state, _, _ = self.next_day(broker, state, *[ok({"defensive": 1.0})] * 3, day=DAYS.index("2026-04-01"))
        self.assertIn(state["days"][-1]["trade"], ("new month", "targets changed"))

    def test_an_incomplete_trade_is_redone_the_next_day(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        state["traded"]["complete"] = False                             # e.g. a partial fill yesterday
        state, _, _ = self.next_day(broker, state)
        self.assertEqual(state["days"][-1]["trade"], "the last trade did not fully fill")
        self.assertTrue(state["traded"]["complete"])

    def test_no_comparison_prices_still_trades(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        real_bars = broker.bars

        def bars(symbols, timeframe, start, end, feed, adjustment="raw"):
            if adjustment == "split":
                raise RuntimeError("Alpaca error")
            return real_bars(symbols, timeframe, start, end, feed, adjustment)
        broker.bars = bars
        state, message, _ = self.next_day(broker, state, *[ok({"defensive": 1.0})] * 3, day=DAYS.index("2026-04-01"))
        day = state["days"][-1]
        self.assertEqual((day["status"], day["shadows"]), ("ok", {}))
        self.assertIn("RuntimeError", day["shadows_missing"])
        self.assertEqual(day["trade"], "new month")

    def test_a_failed_buy_is_retried_the_next_day(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        symbol = max(state["days"][-1]["targets"], key=state["days"][-1]["targets"].get)
        broker.cash_ += broker.pos.pop(symbol) * broker.price(symbol)   # as if that buy had never filled
        state, _, _ = self.next_day(broker, state)
        self.assertEqual(state["days"][-1]["trade"], "holdings do not match the targets")
        self.assertIn(symbol, broker.pos)

    def test_a_new_week_or_condition_asks_again(self, label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        label.return_value = "bear"
        state, _, _ = self.next_day(broker, state, *[ok({"defensive": 0.5})] * 3)
        self.assertIn("market condition changed", state["days"][-1]["why"])
        self.assertEqual(state["last_choice"], {"date": DAYS[MONDAY + 1], "regime": "bear",
                                                "mix": {"defensive": 0.5}, "rationale": "made-up reason"})
        state, _, ai = self.next_day(broker, state, *[ok({"nasdaq_trend": 1.0})] * 3, day=MONDAY + 5)
        self.assertEqual(state["days"][-1]["why"], "new week")
        self.assertEqual(len(ai.calls), 3)

    def test_at_most_three_asks_a_week(self, label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        for lab_label in ("bear", "bull_calm", "bear"):
            label.return_value = lab_label
            state, _, ai = self.next_day(broker, state, *[ok({"defensive": 1.0})] * 3)
        day = state["days"][-1]
        self.assertEqual(ai.calls, [])                                  # Monday, Tuesday, Wednesday asked
        self.assertIn("3 asks already this week", day["why"])
        self.assertEqual(day["mix"], {"defensive": 1.0})

    def test_an_ask_lost_in_a_crash_still_counts(self, label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        saves = []
        label.return_value = "bear"
        ai = FakeAI(ok({"defensive": 1.0}))                              # the run dies after the first answer
        broker.i = MONDAY + 1
        with self.assertRaises(IndexError):
            run(broker.i, state, ai, broker=broker, saves=saves)
        self.assertEqual(orch.asks_this_week(saves[-1], DAYS[MONDAY + 1]), 2)
        self.assertAlmostEqual(saves[-1]["api_cost_usd"], 0.4)

    def test_no_usable_answer_on_the_first_day_follows_the_switcher(self, _label):
        state, message, ai, broker = self.first_day(bad(), bad())
        day = state["days"][-1]
        self.assertEqual(len(ai.calls), 2)                              # a third answer could not make a majority
        self.assertEqual(day["decision_status"], "no_consensus")
        self.assertEqual(day["mix"], {"nasdaq_trend": 1.0})            # calm uptrend -> the switcher's choice
        self.assertIsNone(state["last_choice"])
        state, _, _ = self.next_day(broker, state, *[ok({"defensive": 1.0})] * 3)
        self.assertEqual(state["days"][-1]["why"], "first split")      # asked again the next day

    def test_budget_reached(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        state["api_cost_usd"] = config.ORCH_API_BUDGET_USD - 0.01
        state, _, ai = self.next_day(broker, state, day=MONDAY + 5)
        self.assertEqual(ai.calls, [])
        self.assertEqual(state["days"][-1]["decision_status"], "budget_reached")
        self.assertEqual(state["days"][-1]["mix"], {"defensive": 1.0})

    def test_the_budget_is_checked_before_each_answer(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        with mock.patch.object(brain, "worst_case_cost", return_value=1.0):
            # less than room for 2 answers, the 2nd at its timed-out worst case (1 + 3): not asked at all
            state["api_cost_usd"] = config.ORCH_API_BUDGET_USD - 3.99
            state, _, ai = self.next_day(broker, state, day=MONDAY + 5)
            self.assertEqual((len(ai.calls), state["days"][-1]["decision_status"]), (0, "budget_reached"))
            # room for 2 answers costing 0.6: the 3rd is not started, the 2 make a decision
            state["api_cost_usd"] = config.ORCH_API_BUDGET_USD - 4.0
            state["ask_dates"] = []
            state, _, ai = self.next_day(broker, state, *[ok({"defensive": 0.5}, cost=0.6)] * 3, day=MONDAY + 10)
        day = state["days"][-1]
        self.assertEqual(len(ai.calls), 2)
        self.assertIn("budget", day["stopped"])
        self.assertEqual(day["decision_status"], "ok")
        self.assertLessEqual(state["api_cost_usd"], config.ORCH_API_BUDGET_USD)

    def test_a_dropped_strategy_is_sold_and_claude_asked(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 0.5, "nasdaq_trend": 0.5})] * 3)
        state, _, ai = self.next_day(broker, state, *[ok({"nasdaq_trend": 1.0})] * 3, lab=fake_lab(["nasdaq_trend"]))
        day = state["days"][-1]
        self.assertIn("no longer kept", day["why"])
        self.assertEqual(ai.calls[0][2], {"nasdaq_trend"})
        self.assertEqual(day["mix"], {"nasdaq_trend": 1.0})
        self.assertTrue(set(broker.pos) <= set(day["targets"]))       # nothing left of the dropped strategy

    def test_nothing_kept_goes_to_cash(self, _label):
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        held = dict(broker.pos)
        state, _, ai = self.next_day(broker, state, lab=fake_lab([]))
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
        broker.pos["XLE"] = 1                                            # bought by hand on account 2
        with self.assertRaises(SystemExit):
            self.next_day(broker, state)

    def test_no_prices_records_nothing(self, label):
        label.return_value = None
        state, message = run(MONDAY, None, FakeAI())
        self.assertIsNone(state)
        self.assertIn("unavailable", message)
        label.return_value = "bull_calm"
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        label.return_value = None
        again, _, _ = self.next_day(broker, state)
        self.assertEqual(again["days"], state["days"])                  # no entry: the second start may run

    def test_closed_market_and_second_run(self, _label):
        state, message = orch.run_once(FakeBroker(MONDAY, is_open=False), FakeAI(), None, fake_lab())
        self.assertIsNone(state)
        self.assertIn("closed", message)
        state, _, _, broker = self.first_day(*[ok({"defensive": 1.0})] * 3)
        again, message, _ = self.next_day(broker, state, day=MONDAY)
        self.assertEqual(len(again["days"]), 1)
        self.assertIn("Already ran", message)


class ViewTest(unittest.TestCase):
    @mock.patch.object(regime, "label", return_value="bull_calm")
    def test_view(self, _label):
        before = orch.view(None, fake_lab(), None, "now")
        self.assertFalse(before["started"])
        self.assertEqual(len(before["lab"]["rows"]), len(strategies.STRATEGIES))
        self.assertEqual(before["regimes"], list(regime.REGIMES))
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
        summary = json.loads(json.dumps(orch.lab_summary(lab)))
        self.assertEqual([r["key"] for r in summary["rows"]], list(lab["portfolios"]))
        switcher = next(r for r in summary["rows"] if r["key"] == "switcher")
        self.assertEqual(switcher["why"], lab["switcher_verdict"]["why"])
        self.assertEqual(switcher["kept"], bool(lab["switcher_verdict"]["passes"]))
        self.assertEqual(set(switcher["by_regime"]), set(lab["portfolios"]["switcher"]["by_regime"]["test"]))


class DayContextTest(unittest.TestCase):
    def test_latest_briefing_when_the_stock_side_was_quiet(self):
        from bot import keeper, research
        ledger = {"days": [{"date": "2026-12-11", "briefing": "Fed hiked.", "economy": "- VIX: 20"},
                           {"date": "2026-12-14", "decision_status": "waiting"}]}
        with mock.patch.object(keeper, "main_ledger", return_value=ledger), \
                mock.patch.object(research, "economy_snapshot", return_value="- VIX: 21"):
            briefing, economy = orch.day_context("2026-12-14")
            self.assertIn("from 2026-12-11", briefing)
            self.assertTrue(briefing.endswith("Fed hiked."))
            self.assertEqual(economy, "- VIX: 21")
            ledger["days"][-1].update(briefing="Today.", economy="- VIX: 22")
            self.assertEqual(orch.day_context("2026-12-14"), ("Today.", "- VIX: 22"))
            self.assertEqual(orch.day_context("2026-12-10")[0], "")   # never a later briefing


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
