"""February real-money decision: the rule written on 2026-12-14, before any result (README, "February decision").

Two candidates, judged on config.GATE_DECISION_DAY by the same five checks:
- the AI stock picker (paper account 1, state/ledger.json);
- the Nasdaq-100 trend rule (QQQ while above its 200-day average, else T-bills), followed live as one of the
  orchestrator's comparison lines (state/orchestrator.json). At Trade Republic it would hold a European (UCITS)
  twin of QQQ, else cash.

1. On time: every trading day from config.GATE_FIRST_DAY has a decision saved before config.GATE_DEADLINE_UTC.
2. Budget lasts: the Claude API spend, projected to the decision day, stays within its budget.
3. Result: ahead of SPY after all costs, and a smaller worst fall than SPY's.
4. Real size: check 3 still holds at 1,000 EUR with 1 EUR per order, and whole shares buy at least 90% of every
   target amount (unless Lucas confirmed that the broker sells fractions of that share).
5. Buyable: Lucas confirmed that the broker lists every share or fund the candidate needs.

Passing does not promise a profit: a few months of results can be luck. It shows that the method ran every day,
within its costs, and could be copied at Lucas's broker and size.

Writes docs/data/gate.json. No order, no AI.  Run with:  python -m bot.gate
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from . import accounting, config

PASS, FAIL, WAIT, OPEN = "pass", "fail", "waiting", "open"
STOCK, TREND = "stock_picker", "trend_rule"
STOCK_OK = {"ok", "waiting"}   # a stock-picking day decided: Claude answered, or a quiet day with nothing to change
ORCH_OK = {"ok"}               # an orchestrator day ran to its end
CHECK_NAMES = ("On time", "Budget lasts", "Result", "Real size", "Buyable")


# --- days --------------------------------------------------------------------------------------
def parse_utc(value) -> datetime | None:
    if not value:
        return None
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def deadline(day: str) -> datetime:
    """The time (UTC) by which a trading day's decision must be saved."""
    h, m = (int(x) for x in config.GATE_DEADLINE_UTC.split(":"))
    y, mo, d = (int(x) for x in day.split("-"))
    return datetime(y, mo, d, h, m, tzinfo=timezone.utc)


def passed_days(trading_days: list[str], now: datetime) -> list[str]:
    """Trading days from the first day whose deadline has passed (the real phase included)."""
    return [d for d in sorted(trading_days) if config.GATE_FIRST_DAY <= d and deadline(d) <= now]


def due_days(trading_days: list[str], now: datetime) -> list[str]:
    """The trading days counted for the decision: from the first day to the decision day, deadline passed."""
    return [d for d in passed_days(trading_days, now) if d <= config.GATE_DECISION_DAY]


def problem(day: str, by_date: dict[str, dict], status_key: str, ok: set[str]) -> str | None:
    """Why a counted day is not 'decided on time' (None if it is)."""
    d = by_date.get(day)
    if d is None:
        return "no decision saved"
    status = d.get(status_key)
    if status not in ok:
        return f"no decision (status {status})"
    t = parse_utc(d.get("decided_at"))
    if t is None:
        return "decision time not recorded"
    if t > deadline(day):
        return f"decided late, at {t:%H:%M} UTC"
    return None


def by_date(state: dict | None) -> dict[str, dict]:
    return {d.get("date"): d for d in (state or {}).get("days", [])}


# --- the five checks ----------------------------------------------------------------------------
def check_on_time(state: dict | None, counted: list[str], status_key: str, ok: set[str]) -> dict:
    if not counted:
        return {"status": WAIT, "counted": 0, "misses": [],
                "detail": f"Counting starts with the trading day of {config.GATE_FIRST_DAY}."}
    days = by_date(state)
    misses = [{"date": d, "why": why} for d in counted if (why := problem(d, days, status_key, ok))]
    return {"status": FAIL if misses else PASS, "counted": len(counted), "misses": misses,
            "detail": f"{len(counted) - len(misses)} of {len(counted)} trading days decided before "
                      f"{config.GATE_DEADLINE_UTC} UTC."}


def check_budget_stock(ledger: dict | None, trading_days: list[str], today: str) -> dict:
    ledger = ledger or {}
    spent = float(ledger.get("api_cost_usd") or 0.0)
    recent = [float(d.get("api_cost_usd") or 0.0) for d in ledger.get("days", [])][-config.GATE_BUDGET_LOOKBACK_DAYS:]
    per_day = sum(recent) / len(recent) if recent else 0.0
    left = sum(1 for d in trading_days if today < d <= config.GATE_DECISION_DAY)
    projected = spent + per_day * left
    budget = config.API_BUDGET_USD
    return {"status": PASS if projected <= budget else FAIL, "spent_usd": round(spent, 2),
            "projected_usd": round(projected, 2), "budget_usd": budget,
            "detail": f"${spent:.2f} spent. At ${per_day:.2f} per run (average of the last {len(recent)} runs) "
                      f"over {left} more trading days: ${projected:.2f} by {config.GATE_DECISION_DAY}, "
                      f"budget ${budget:.0f}."}


def check_budget_trend() -> dict:
    return {"status": PASS, "spent_usd": 0.0, "projected_usd": 0.0, "budget_usd": 0.0,
            "detail": "The rule asks no AI: no API cost."}


def _result(net: float, spy_net: float, fall: float, spy_fall: float, on: str) -> dict:
    cap = config.REAL_CAPITAL_USD
    ahead, safer = net > spy_net, fall < spy_fall
    return {"status": PASS if ahead and safer else FAIL, "net_usd": round(net, 2), "spy_net_usd": round(spy_net, 2),
            "fall": round(fall, 4), "spy_fall": round(spy_fall, 4), "on": on,
            "detail": f"On ${cap:,.0f}, after all costs: {_usd(net)} against SPY {_usd(spy_net)} "
                      f"({'ahead' if ahead else 'not ahead'}); worst fall {fall:.1%} against SPY {spy_fall:.1%} "
                      f"({'smaller' if safer else 'not smaller'}). Data of {on}."}


def check_result_stock(summary: dict | None) -> dict:
    keys = ("strat_net_usd", "bench_net_usd", "strat_drawdown", "bench_drawdown")
    if not summary or any(not isinstance(summary.get(k), (int, float)) for k in keys):
        return {"status": WAIT, "detail": "No result yet."}
    return _result(summary["strat_net_usd"], summary["bench_net_usd"], summary["strat_drawdown"],
                   summary["bench_drawdown"], str(summary.get("today", "")))


def trend_line(orch: dict | None) -> list[dict]:
    """The trend rule and SPY held, each on REAL_CAPITAL_USD from the orchestrator's first day, after the lab's
    fees, at each close the orchestrator has recorded (split-only prices: dividends left out on both sides)."""
    out = []
    for d in (orch or {}).get("days", []):
        s = d.get("shadows") or {}
        trend, spy = s.get(config.GATE_TREND_KEY), s.get("spy_hold")
        if isinstance(trend, (int, float)) and isinstance(spy, (int, float)):
            out.append({"date": d.get("as_of") or d.get("date"), "trend": trend, "spy": spy})
    return out


def check_result_trend(line: list[dict]) -> dict:
    if not line:
        return {"status": WAIT, "detail": "No result yet (the line starts with the orchestrator's second day)."}
    cap = config.REAL_CAPITAL_USD
    fall = accounting.max_drawdown([cap] + [p["trend"] for p in line])
    spy_fall = accounting.max_drawdown([cap] + [p["spy"] for p in line])
    return _result(line[-1]["trend"] - cap, line[-1]["spy"] - cap, fall, spy_fall, line[-1]["date"])


def whole_share_gap(amount_eur: float, price_eur: float) -> float:
    """Part of a target amount that whole shares cannot buy (0 = all of it is bought)."""
    if amount_eur <= 0 or price_eur <= 0:
        return 0.0
    shares = math.floor(amount_eur / price_eur + 1e-9)
    return 1 - shares * price_eur / amount_eur


def _fees_note(real: dict) -> str:
    fee, cap = float(real.get("fee_per_order_eur", 1.0)), float(real.get("capital_eur", 1000.0))
    same = abs(fee / cap - config.FEE_PER_ORDER_USD / config.REAL_CAPITAL_USD) < 1e-9
    return (f"Fees: {fee:g} EUR an order on {cap:,.0f} EUR is " + ("the same share as" if same else "not the same as")
            + f" the modelled ${config.FEE_PER_ORDER_USD:g} on ${config.REAL_CAPITAL_USD:,.0f}.")


def stock_positions(ledger: dict | None, real: dict, rate: float) -> list[dict]:
    """Every position of every decision since the start, at real size, with what whole shares would miss."""
    cap = float(real.get("capital_eur", 1000.0))
    fractional = real.get("fractional") or {}
    out = []
    for d in (ledger or {}).get("days", []):
        if d.get("decision_status") != "ok":
            continue
        prices = d.get("prices") or {}
        for sym, w in sorted((d.get("weights") or {}).items()):
            price = prices.get(sym)
            if not w or w <= 0 or not isinstance(price, (int, float)) or price <= 0:
                continue
            amount, price_eur = w * cap, price / rate
            frac = fractional.get(sym) is True
            out.append({"date": d.get("date"), "symbol": sym, "amount_eur": round(amount, 2),
                        "price_eur": round(price_eur, 2), "fractional": fractional.get(sym),
                        "gap": 0.0 if frac else round(whole_share_gap(amount, price_eur), 4)})
    return out


def check_real_stock(ledger: dict | None, result: dict, real: dict, rate: float) -> dict:
    positions = stock_positions(ledger, real, rate)
    worst = sorted(positions, key=lambda p: -p["gap"])
    too_big = [p for p in worst if p["gap"] > config.GATE_MAX_GAP]
    fees_same = "the same share" in _fees_note(real)
    if result.get("status") == WAIT:
        status = WAIT
    else:
        status = PASS if result.get("status") == PASS and fees_same and not too_big else FAIL
    gaps = (f"{len(too_big)} of {len(positions)} positions cannot be bought within {config.GATE_MAX_GAP:.0%} of "
            f"their amount with whole shares (worst: {too_big[0]['symbol']} on {too_big[0]['date']}, "
            f"{too_big[0]['amount_eur']:.0f} EUR at {too_big[0]['price_eur']:.2f} EUR a share). Lucas can lift this "
            "by confirming that Trade Republic sells fractions of these shares." if too_big else
            f"All {len(positions)} positions can be bought within {config.GATE_MAX_GAP:.0%} of their amount.")
    return {"status": status, "worst": worst[:8], "positions": len(positions), "too_big": len(too_big),
            "detail": f"{_fees_note(real)} {gaps} Check 3 {result.get('status', WAIT)}."}


def check_real_trend(result: dict, real: dict) -> dict:
    twin = real.get("trend_twin") or {}
    cap, price = float(real.get("capital_eur", 1000.0)), float(twin.get("price_eur") or 0.0)
    if price <= 0:
        return {"status": WAIT, "detail": "No price known for the European twin of QQQ."}
    frac = twin.get("fractional") is True
    gap = 0.0 if frac else whole_share_gap(cap, price)
    shares = math.floor(cap / price + 1e-9)
    fees_same = "the same share" in _fees_note(real)
    if result.get("status") == WAIT:
        status = WAIT
    else:
        status = PASS if result.get("status") == PASS and fees_same and gap <= config.GATE_MAX_GAP else FAIL
    buy = ("fractions confirmed: all of it is bought" if frac else
           f"{shares} whole shares at about {price:.2f} EUR ({twin.get('price_date', '?')}) buy "
           f"{shares * price:,.0f} EUR of {cap:,.0f} EUR (gap {gap:.1%})")
    return {"status": status, "gap": round(gap, 4), "shares": shares,
            "detail": f"{_fees_note(real)} {twin.get('name', 'Twin')}: {buy}. In a downtrend the money waits as cash "
                      f"(no order). Check 3 {result.get('status', WAIT)}."}


def stock_symbols(ledger: dict | None) -> list[str]:
    return sorted({s for d in (ledger or {}).get("days", []) if d.get("decision_status") == "ok"
                   for s, w in (d.get("weights") or {}).items() if w and w > 0})


def check_buyable(symbols: list[str], listed: dict, what: str) -> dict:
    refused = [s for s in symbols if listed.get(s) is False]
    pending = [s for s in symbols if listed.get(s) is None]
    status = FAIL if refused else WAIT if pending else PASS
    parts = []
    if refused:
        parts.append("not at the broker: " + ", ".join(refused))
    if pending:
        parts.append("Lucas to check in the app: " + ", ".join(pending))
    if not parts:
        parts.append("all confirmed by Lucas")
    return {"status": status, "symbols": symbols, "refused": refused, "pending": pending,
            "detail": f"{what}: " + "; ".join(parts) + "."}


# --- orders at real size --------------------------------------------------------------------------
def stock_orders(ledger: dict | None, real: dict, rate: float) -> dict:
    """What the stock picker holds now and what it did on its latest day, at Lucas's size."""
    days = (ledger or {}).get("days", [])
    if not days:
        return {"date": None, "holdings": [], "orders": [], "stops": []}
    cap = float(real.get("capital_eur", 1000.0))
    fractional = real.get("fractional") or {}
    last = days[-1]
    # The holdings: the newest decision's weights, or a quiet day's holdings; a day that ended early (no data,
    # budget, no usable answer) records neither, so look further back and drop what a stop-loss sold since.
    weights, source = {}, None
    for k in range(len(days) - 1, -1, -1):
        if days[k].get("decision_status") == "ok" and days[k].get("weights") is not None:
            weights, source = dict(days[k]["weights"]), k
            break
        if days[k].get("weights_before") is not None:
            weights, source = dict(days[k]["weights_before"]), k
            break
    if source is not None:
        for later in days[source + 1:]:
            for f in later.get("stop_fills", []):
                weights.pop(f.get("symbol"), None)
    prices = {**(days[source].get("prices") or {} if source is not None else {}), **(last.get("prices") or {})}
    stops = (ledger or {}).get("stops") or {}
    holdings = []
    for sym, w in sorted(weights.items(), key=lambda kv: -(kv[1] or 0)):
        price = prices.get(sym)
        if not w or w <= 0:
            continue
        price_eur = price / rate if isinstance(price, (int, float)) and price > 0 else None
        stop = stops.get(sym)
        holdings.append({"symbol": sym, "weight": round(w, 4), "amount_eur": round(w * cap, 2),
                         "price_usd": price, "price_eur": round(price_eur, 2) if price_eur else None,
                         "whole_shares": math.floor(w * cap / price_eur + 1e-9) if price_eur else None,
                         "fractional": fractional.get(sym),
                         "stop_usd": stop, "stop_eur": round(stop / rate, 2) if stop else None})
    equity = float(last.get("equity") or 0.0)
    orders = [{"symbol": o.get("symbol"), "side": o.get("side"),
               "amount_eur": round(float(o.get("filled_usd") or 0.0) / equity * cap, 2) if equity else None}
              for o in last.get("orders", []) if o.get("status") == "filled"]
    orders += [{"symbol": f.get("symbol"), "side": "sell", "amount_eur": None, "why": "stop-loss"}
               for f in last.get("stop_fills", [])]
    stop_orders = [{"symbol": s.get("symbol"), "stop_usd": s.get("stop_price"),
                    "stop_eur": round(float(s["stop_price"]) / rate, 2) if s.get("stop_price") else None}
                   for s in last.get("stop_orders", [])]
    return {"date": last.get("date"), "status": last.get("decision_status"), "holdings": holdings,
            "orders": orders, "stops": stop_orders}


def trend_signal(day: dict) -> str | None:
    """'QQQ' while the trend rule holds the Nasdaq-100, 'cash' while it waits in T-bills, None if not recorded."""
    t = (day.get("strategy_targets") or {}).get(config.GATE_TREND_KEY)
    if t is None:
        return None
    return "QQQ" if (t.get("QQQ") or 0) > 0 else "cash"


def trend_orders(orch: dict | None, real: dict) -> dict:
    twin = real.get("trend_twin") or {}
    cap, price = float(real.get("capital_eur", 1000.0)), float(twin.get("price_eur") or 0.0)
    signals = [(d.get("date"), trend_signal(d)) for d in (orch or {}).get("days", []) if trend_signal(d)]
    if not signals:
        return {"date": None, "signal": None, "hold": None, "order": None}
    day, now = signals[-1]
    before = signals[-2][1] if len(signals) > 1 else None
    order = None if before is None or before == now else ("buy" if now == "QQQ" else "sell")
    shares = math.floor(cap / price + 1e-9) if price > 0 else None
    hold = (f"{twin.get('name', 'the Nasdaq-100 twin')} ({twin.get('isin', '?')}): "
            + ("all the money (fractions)" if twin.get("fractional") is True else f"about {shares} shares")
            if now == "QQQ" else "cash, no fund")
    return {"date": day, "signal": now, "hold": hold, "order": order, "changed_from": before if order else None}


def order_lines(day: str, ledger: dict | None, orch: dict | None, real: dict, rate: float,
                which: tuple[str, ...] = (STOCK, TREND)) -> list[str]:
    """Plain lines for the orders of one trading day at the broker (empty: nothing to do that day), for the
    candidates in `which`."""
    lines = []
    d = by_date(ledger).get(day) if STOCK in which else None
    if d:
        cap = float(real.get("capital_eur", 1000.0))
        equity = float(d.get("equity") or 0.0)
        for o in d.get("orders", []):
            if o.get("status") == "filled" and equity:
                amount = float(o.get("filled_usd") or 0.0) / equity * cap
                lines.append(f"AI stock picker: {o.get('side')} {o.get('symbol')} for about {amount:,.0f} EUR.")
        for f in d.get("stop_fills", []):
            lines.append(f"AI stock picker: the stop-loss sold {f.get('symbol')} (your own stop order at the broker "
                         "sells by itself; check that it did).")
        for s in d.get("stop_orders", []):
            if s.get("stop_price"):
                lines.append(f"AI stock picker: stop-loss for {s.get('symbol')} at ${float(s['stop_price']):.2f} "
                             f"(about {float(s['stop_price']) / rate:.2f} EUR at today's rate).")
    signals = [(x.get("date"), trend_signal(x)) for x in (orch or {}).get("days", []) if trend_signal(x)]
    if TREND not in which:
        signals = []
    for i, (when, sig) in enumerate(signals):
        if when == day and i > 0 and signals[i - 1][1] != sig:
            twin = real.get("trend_twin") or {}
            name = f"{twin.get('name', 'the Nasdaq-100 twin')} ({twin.get('isin', '?')})"
            lines.append(f"Trend rule: buy {name} with all the money." if sig == "QQQ" else
                         f"Trend rule: sell all of {name} and keep the money as cash.")
    return lines


# --- the page --------------------------------------------------------------------------------------
def candidate(key: str, label: str, since: str | None, checks: list[dict], final: bool) -> dict:
    for n, (c, name) in enumerate(zip(checks, CHECK_NAMES), start=1):
        c["n"], c["name"] = n, name
    passed = sum(1 for c in checks if c["status"] == PASS)
    verdict = (PASS if passed == len(checks) else FAIL) if final else OPEN
    return {"key": key, "label": label, "since": since, "checks": checks, "passed": passed, "of": len(checks),
            "verdict": verdict}


def winner(verdicts: dict[str, str]) -> str | None:
    """Who gets the 1,000 EUR: the trend rule if it passes (alone or with the stock picker), else the stock
    picker if it passes, else nobody."""
    if verdicts.get(TREND) == PASS:
        return TREND
    return STOCK if verdicts.get(STOCK) == PASS else None


def outcome(stock: dict, trend: dict, final: bool) -> str:
    if not final:
        return (f"Decision on {config.GATE_DECISION_DAY}, after that day's runs. If both pass, the 1,000 EUR goes to "
                f"the trend rule and the stock picker is judged again on {config.GATE_STOCK_RECHECK_DAY}. If one "
                "passes, it gets the 1,000 EUR. If neither passes, no real money in February.")
    s, t = stock["verdict"] == PASS, trend["verdict"] == PASS
    if s and t:
        return (f"Both pass. The 1,000 EUR goes to the trend rule; the stock picker stays on paper and is judged "
                f"again on {config.GATE_STOCK_RECHECK_DAY}.")
    if t:
        return "The trend rule passes, the stock picker does not: the trend rule gets the 1,000 EUR."
    if s:
        return "The stock picker passes, the trend rule does not: the stock picker gets the 1,000 EUR."
    return "Neither passes: no real money in February."


def build(ledger: dict | None, orch: dict | None, summary: dict | None, real: dict, trading_days: list[str],
          now: datetime, rate: dict, previous: dict | None = None) -> dict:
    """The page data. The decision is taken once, at the first run WATCHDOG_GRACE_MIN after the decision day's
    deadline, and kept from then on (`previous` is the last page written): later data never changes it."""
    checked = now - timedelta(minutes=config.WATCHDOG_GRACE_MIN)   # a run deciding just in time may still push
    counted = due_days(trading_days, checked)
    today = now.date().isoformat()
    final = checked >= deadline(config.GATE_DECISION_DAY)
    fx = float(rate.get("rate") or config.GATE_FALLBACK_EUR_USD)

    stock_result = check_result_stock(summary)
    stock = candidate(STOCK, "AI stock picker (paper account 1)", (ledger or {}).get("start_date"), [
        check_on_time(ledger, counted, "decision_status", STOCK_OK),
        check_budget_stock(ledger, trading_days, today),
        stock_result,
        check_real_stock(ledger, stock_result, real, fx),
        check_buyable(stock_symbols(ledger), real.get("listed") or {}, "Every share it bought"),
    ], final)

    line = trend_line(orch)
    trend_result = check_result_trend(line)
    twin = real.get("trend_twin") or {}
    trend = candidate(TREND, "Nasdaq-100 trend rule (comparison line on paper account 2)",
                      (orch or {}).get("start_date"), [
        check_on_time(orch, counted, "status", ORCH_OK),
        check_budget_trend(),
        trend_result,
        check_real_trend(trend_result, real),
        check_buyable([twin.get("isin", "twin")], {twin.get("isin", "twin"): twin.get("listed")},
                      f"{twin.get('name', 'The European twin of QQQ')}"),
    ], final)
    decision = (previous or {}).get("decision")
    if not decision and final:
        verdicts = {STOCK: stock["verdict"], TREND: trend["verdict"]}
        decision = {"at": now.strftime("%Y-%m-%d %H:%M UTC"), "verdicts": verdicts, "winner": winner(verdicts),
                    "outcome": outcome(stock, trend, True),
                    "data_of": {STOCK: stock_result.get("on"), TREND: trend_result.get("on")}}
    if decision:
        for c in (stock, trend):
            c["verdict"] = decision["verdicts"].get(c["key"], c["verdict"])
    stock["orders"] = stock_orders(ledger, real, fx)
    trend["orders"] = trend_orders(orch, real)
    trend["line"] = line

    left = sum(1 for d in trading_days if today < d <= config.GATE_DECISION_DAY)
    return {
        "updated_at": now.strftime("%Y-%m-%d %H:%M UTC"),
        "first_day": config.GATE_FIRST_DAY, "decision_day": config.GATE_DECISION_DAY,
        "deadline_utc": config.GATE_DEADLINE_UTC, "final": final, "trading_days_left": left,
        "trading_days": sorted(trading_days),
        "real_money": {k: real.get(k) for k in ("broker", "capital_eur", "fee_per_order_eur", "safe_asset")},
        "eur_usd": rate,
        "candidates": [stock, trend],
        "decision": decision,
        "outcome": decision["outcome"] if decision else outcome(stock, trend, False),
        "caveat": "Passing does not promise a profit: a few months of results can be luck. It shows that the "
                  "method ran every day, within its costs, and can be copied at the broker and size.",
    }


# --- inputs ----------------------------------------------------------------------------------------
def parse_ecb_csv(text: str) -> tuple[str, float] | None:
    for row in reversed(list(csv.DictReader(io.StringIO(text or "")))):
        try:
            return str(row["TIME_PERIOD"]), float(row["OBS_VALUE"])
        except (KeyError, TypeError, ValueError):
            continue
    return None


def eur_usd(fetch, previous: dict | None) -> dict:
    """US dollars per euro: the ECB's latest reference rate, else the last one read (marked stale)."""
    try:
        got = parse_ecb_csv(fetch(config.GATE_ECB_URL))
    except Exception:
        got = None
    if got:
        return {"date": got[0], "rate": got[1], "stale": False, "source": "ECB euro reference rate"}
    if previous and isinstance(previous.get("rate"), (int, float)):
        return {**previous, "stale": True}
    return {"date": None, "rate": config.GATE_FALLBACK_EUR_USD, "stale": True, "source": "fixed fallback"}


def http_get(url: str) -> str:
    req = Request(url, headers={"User-Agent": "ai-paper-trading/1.0", "Accept": "text/csv"})
    with urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def load(path: str) -> dict | None:
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_if_changed(path: str, payload: dict) -> bool:
    """Write the page data unless only its time stamp changed (no commit every two hours for nothing)."""
    old = load(path)
    if old is not None and {k: v for k, v in old.items() if k != "updated_at"} == \
            json.loads(json.dumps({k: v for k, v in payload.items() if k != "updated_at"})):
        return False
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
    return True


def main() -> None:
    from .alpaca import AlpacaPaper
    from .daytrade import sessions_between

    broker = AlpacaPaper(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
    now = datetime.now(timezone.utc)
    ahead = (now + timedelta(days=config.GATE_CALENDAR_AHEAD_DAYS)).date().isoformat()
    trading_days = [s.day for s in sessions_between(broker, config.GATE_FIRST_DAY,
                                                    max(config.GATE_DECISION_DAY, ahead))]
    real = load(config.REAL_MONEY_PATH)
    if not real:
        raise SystemExit(f"{config.REAL_MONEY_PATH} is missing: nothing checked.")
    previous = load(config.GATE_DATA_PATH)
    rate = eur_usd(http_get, (previous or {}).get("eur_usd"))
    dashboard = load(config.DASHBOARD_DATA_PATH) or {}
    payload = build(load(config.STATE_PATH), load(config.ORCH_STATE_PATH), dashboard.get("summary"), real,
                    trading_days, now, rate, previous)
    written = save_if_changed(config.GATE_DATA_PATH, payload)
    for c in payload["candidates"]:
        print(f"{c['label']}: {c['passed']} of {c['of']} checks pass "
              f"({', '.join(x['name'] + ' ' + x['status'] for x in c['checks'])}).")
    print(f"EUR/USD {rate['rate']} ({rate.get('date')}{', stale' if rate.get('stale') else ''}). "
          f"{'Saved' if written else 'Unchanged'}: {config.GATE_DATA_PATH}.")


def _usd(x: float) -> str:
    return ("-" if x < 0 else "+") + f"${abs(x):,.2f}"


if __name__ == "__main__":
    main()
