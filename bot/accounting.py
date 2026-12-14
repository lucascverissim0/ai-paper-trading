"""Profitability after ALL costs, restated at the real capital Lucas would invest."""
from __future__ import annotations

import math
import statistics
from datetime import date

from . import config, shadows

SHADOW_LABELS = shadows.SHADOWS


def fee_real(filled_notional_paper: float, paper_equity: float) -> float:
    """Fee one filled order would cost at real size: fixed fee plus a percentage."""
    if filled_notional_paper <= 0:
        return 0.0
    scale = config.REAL_CAPITAL_USD / paper_equity
    return config.FEE_PER_ORDER_USD + config.FEE_RATE * filled_notional_paper * scale


def max_drawdown(values: list[float]) -> float:
    peak, worst = 0.0, 0.0
    for v in values:
        peak = max(peak, v)
        if peak > 0:
            worst = max(worst, 1 - v / peak)
    return worst


def daily_returns(values: list[float]) -> list[float]:
    return [values[i] / values[i - 1] - 1 for i in range(1, len(values)) if values[i - 1]]


def risk_metrics(values: list[float], capital: float, rf_annual: float, bench: list[float] | None = None) -> dict:
    """Return and risk figures from one value per trading day, starting from `capital`.

    Sharpe and Sortino use the excess return over the risk-free rate, annualised with 252 trading days.
    """
    vals = [capital] + list(values)
    r = daily_returns(vals)
    n = len(r)
    rf = rf_annual / 252
    out = {
        "days": n,
        "total_return": vals[-1] / capital - 1,
        "annual_return": None,
        "volatility": None,
        "sharpe": None,
        "sortino": None,
        "max_drawdown": max_drawdown(vals),
        "best_day": max(r) if r else None,
        "worst_day": min(r) if r else None,
        "up_days": sum(1 for x in r if x > 0) / n if n else None,
        "beta": None,
        "correlation": None,
    }
    if n >= config.MIN_DAYS_FOR_ANNUAL:
        out["annual_return"] = (vals[-1] / capital) ** (252 / n) - 1
    if n < 2:
        return out
    sd = statistics.stdev(r)
    out["volatility"] = sd * math.sqrt(252)
    if n >= config.MIN_DAYS_FOR_RATIOS and sd > 0:
        excess = statistics.mean(r) - rf
        out["sharpe"] = excess / sd * math.sqrt(252)
        downside = math.sqrt(statistics.mean(min(0.0, x - rf) ** 2 for x in r))
        out["sortino"] = excess / downside * math.sqrt(252) if downside > 0 else None
    if bench is not None:
        b = daily_returns([capital] + list(bench))
        if len(b) == n and n >= config.MIN_DAYS_FOR_RATIOS:
            mb, mr = statistics.mean(b), statistics.mean(r)
            cov = sum((x - mr) * (y - mb) for x, y in zip(r, b)) / (n - 1)
            var_b = statistics.variance(b)
            if var_b > 0:
                out["beta"] = cov / var_b
                out["correlation"] = cov / (sd * math.sqrt(var_b)) if sd > 0 else None
    return out


def all_metrics(series: list[dict], capital: float, rf_annual: float) -> dict:
    """Metrics for the AI and every comparison line of the dashboard series (same days for all)."""
    spy = [p["spy_after_costs"] for p in series]
    out = {}
    for key in ["ai_after_costs", "ai_before_costs", "spy_after_costs", *shadows.SHADOWS]:
        values = [p.get(key) for p in series]
        if not values or any(v is None for v in values):
            values = [v for v in values if v is not None]
            out[key] = risk_metrics(values, capital, rf_annual) if values else None
        else:
            out[key] = risk_metrics(values, capital, rf_annual, None if key == "spy_after_costs" else spy)
    return out


def shadow_gains(state: dict) -> dict[str, float]:
    """Gain in dollars after fees of each simple-rule portfolio, at real capital."""
    out = {}
    for name, points in shadows.all_shadows(state["days"]).items():
        if points:
            out[name] = round(points[-1]["value"] - config.REAL_CAPITAL_USD, 2)
    return out


def scorecard(state: dict, equity_now: float, prices_now: dict, bench_now: float, today: str) -> list[dict]:
    """For each valid decision, until the next one (or now): the AI's result, keeping the previous
    holdings instead, and SPY. Before costs; the decision's own fees and API cost are listed apart."""
    decisions = [d for d in state["days"] if d.get("decision_status") == "ok" and d.get("prices")]
    rows = []
    for i, d in enumerate(decisions):
        if i + 1 < len(decisions):
            nxt = decisions[i + 1]
            end_date, end_equity, end_prices, end_bench = nxt["date"], nxt["equity"], nxt["prices"], nxt["bench_price"]
        else:
            end_date, end_equity, end_prices, end_bench = today, equity_now, prices_now, bench_now
        if end_date <= d["date"] or not end_prices:
            continue
        before = d.get("weights_before") or {}
        keep = sum(w * (end_prices[s] / d["prices"][s] - 1) for s, w in before.items()
                   if w > 0 and s in end_prices and s in d["prices"])
        fees = sum(o.get("fee_real_usd", 0.0) for o in d.get("orders", []))
        rows.append({
            "from": d["date"],
            "to": end_date,
            "ai": end_equity / d["equity"] - 1,
            "keep": keep,
            "spy": end_bench / d["bench_price"] - 1,
            "cost_usd": round(fees + d.get("api_cost_usd", 0.0), 4),
            "held": ", ".join(f"{k} {v * 100:.0f}%" for k, v in (d.get("weights") or {}).items() if v > 0) or "all cash",
            "rationale": d.get("rationale", ""),
        })
    return rows


def summarize(state: dict, equity_now: float, bench_now: float, today: str) -> dict:
    real = config.REAL_CAPITAL_USD
    gross = equity_now / state["start_equity"] - 1
    bench = bench_now / state["bench_start_price"] - 1
    days = (date.fromisoformat(today) - date.fromisoformat(state["start_date"])).days
    other = config.OTHER_MONTHLY_COSTS_USD * days / 30.44
    api = state["api_cost_usd"]
    fees = state["fees_real_usd"]
    bench_fees = config.FEE_PER_ORDER_USD + config.FEE_RATE * real  # one purchase at the start

    strat_net = real * gross - fees - api - other
    bench_net = real * bench - bench_fees

    equity_series = [d["equity"] for d in state["days"]] + [equity_now]
    bench_series = [d["bench_price"] for d in state["days"]] + [bench_now]
    return {
        "today": today,
        "days_elapsed": days,
        "decisions": sum(1 for d in state["days"] if d.get("decision_status") == "ok"),
        "gross_return": gross,
        "bench_return": bench,
        "fees_real": fees,
        "bench_fees": bench_fees,
        "api_cost": api,
        "other_costs": other,
        "strat_net_usd": strat_net,
        "bench_net_usd": bench_net,
        "edge_usd": strat_net - bench_net,
        "strat_drawdown": max_drawdown(equity_series),
        "bench_drawdown": max_drawdown(bench_series),
        "shadows": shadow_gains(state),
        "stop_fills": sum(len(d.get("stop_fills", [])) for d in state["days"]),
    }


def dashboard_payload(state: dict, equity_now: float, bench_now: float, today: str, updated_at: str) -> dict:
    """Everything the web dashboard shows, already computed here so the page only displays it."""
    real = config.REAL_CAPITAL_USD
    start = date.fromisoformat(state["start_date"])
    bench_fees = config.FEE_PER_ORDER_USD + config.FEE_RATE * real

    # One point per day: the value measured at each run, and for today the value after today's trades.
    points = [(d["date"], d["equity"], d["bench_price"]) for d in state["days"]]
    if points and points[-1][0] == today:
        points[-1] = (today, equity_now, bench_now)
    else:
        points.append((today, equity_now, bench_now))

    series = []
    fees_cum = api_cum = 0.0
    day_costs = {}
    for d in state["days"]:
        fees = sum(o.get("fee_real_usd", 0.0) for o in d.get("orders", []) + d.get("stop_fills", []))
        prev = day_costs.get(d["date"], (0.0, 0.0))
        day_costs[d["date"]] = (prev[0] + fees, prev[1] + d.get("api_cost_usd", 0.0))
    shadow_values = {name: {p["date"]: p["value"] for p in pts}
                     for name, pts in shadows.all_shadows(state["days"]).items()}
    for day, equity, bench in points:
        fees, api = day_costs.pop(day, (0.0, 0.0))
        fees_cum += fees
        api_cum += api
        other = config.OTHER_MONTHLY_COSTS_USD * (date.fromisoformat(day) - start).days / 30.44
        series.append({
            "date": day,
            "ai_before_costs": round(real * equity / state["start_equity"], 2),
            "ai_after_costs": round(real * equity / state["start_equity"] - fees_cum - api_cum - other, 2),
            "spy_after_costs": round(real * bench / state["bench_start_price"] - bench_fees, 2),
            "fees_cum": round(fees_cum, 4),
            "api_cum": round(api_cum, 4),
            **{name: values.get(day) for name, values in shadow_values.items()},
        })

    trades, log = [], []
    for d in state["days"]:
        scale = real / d["equity"] if d["equity"] else 0.0
        for o in d.get("orders", []) + d.get("stop_fills", []):
            trades.append({
                "date": d["date"],
                "symbol": o["symbol"],
                "side": o["side"],
                "amount_real_usd": round(o.get("filled_usd", 0.0) * scale, 2),
                "fee_real_usd": round(o.get("fee_real_usd", 0.0), 4),
                "status": o.get("status", ""),
            })
        log.append({
            "date": d["date"],
            "status": d.get("decision_status", ""),
            "api_cost_usd": round(d.get("api_cost_usd", 0.0), 4),
            "weights": d.get("weights"),
            "rationale": d.get("rationale", ""),
            "weights_before": d.get("weights_before"),
            "drivers": d.get("drivers", []),
            "sources": d.get("sources", []),
            "economy": d.get("economy", ""),
            "equity_real_usd": round(real * d["equity"] / state["start_equity"], 2),
            "trigger": d.get("trigger", ""),
            "reasons": d.get("reasons", {}),
            "stops_set": {o["symbol"]: o["stop_price"] for o in d.get("stop_orders", [])},
            "stop_fills": d.get("stop_fills", []),
            "screen": {k: v for k, v in (d.get("screen") or {}).items() if k != "candidates"},
            "cards_written": d.get("cards_written", 0),
            "briefing": d.get("briefing", ""),
            "briefing_status": d.get("briefing_status", ""),
            "searches": d.get("searches", 0),
            "samples": d.get("samples", []),
            "cost_split": d.get("cost_split", {}),
        })

    last = next((d for d in reversed(state["days"]) if d.get("decision_status") == "ok"), None)
    split = {"analyst": 0.0, "research": 0.0, "searches": 0.0, "decisions": 0.0}
    for d in state["days"]:
        for k, v in d.get("cost_split", {}).items():
            split[k] = split.get(k, 0.0) + v
    return {
        "updated_at": updated_at,
        "status": "stopped" if state.get("halted") else "running",
        "halt_reason": state.get("halt_reason"),
        "start_date": state["start_date"],
        "settings": {
            "real_capital_usd": real,
            "api_budget_usd": config.API_BUDGET_USD,
            "fee_per_order_usd": config.FEE_PER_ORDER_USD,
            "fee_rate": config.FEE_RATE,
            "model": config.CLAUDE_MODEL,
            "analyst_model": config.ANALYST_MODEL,
            "default_stop": config.DEFAULT_STOP,
            "universe": "Every tradable US-listed stock, ETF and ADR on NYSE, Nasdaq, NYSE Arca, NYSE American and Cboe",
        },
        "summary": summarize(state, equity_now, bench_now, today),
        "shadow_labels": SHADOW_LABELS,
        "risk_free_rate": state.get("risk_free_rate"),
        "metrics": all_metrics(series, real, state.get("risk_free_rate") or 0.0),
        "scorecard": [{**row, "added": row["ai"] - row["keep"]} for row in scorecard(
            state, equity_now, (state["days"][-1].get("prices") if state["days"] else None) or {}, bench_now, today)],
        "api_cost_split": {k: round(v, 4) for k, v in split.items()},
        "holdings": last["weights"] if last else {},
        "names": state.get("names", {}),
        "stops": state.get("stops", {}),
        "candidates": candidates_view(state),
        "series": series,
        "trades": trades[::-1],
        "log": log[::-1],
    }


def candidates_view(state: dict) -> list[dict]:
    """Today's screened stocks with their figures and analyst card, strongest first."""
    day = next((d for d in reversed(state["days"]) if d.get("screen")), None)
    if not day:
        return []
    cards, names = state.get("cards", {}), state.get("names", {})
    held = set(day["weights"] if "weights" in day else day.get("weights_before") or {})  # quiet day: holdings
    out = []
    for c in day["screen"].get("candidates", []):
        entry = cards.get(c["symbol"])
        out.append({**c, "name": names.get(c["symbol"], ""), "held": c["symbol"] in held,
                    "card": entry["card"] if entry else None, "card_date": entry["date"] if entry else None})
    return out


def render_report(s: dict, state: dict) -> str:
    real = config.REAL_CAPITAL_USD
    status = f"STOPPED - {state['halt_reason']}" if state.get("halted") else "running"
    verdict = "AHEAD of" if s["edge_usd"] > 0 else "BEHIND"
    last = next((d for d in reversed(state["days"]) if d.get("decision_status") == "ok"), None)

    def pct(x: float) -> str:
        return f"{x * 100:+.2f}%"

    def usd(x: float) -> str:
        return f"{'-' if x < 0 else ''}${abs(x):,.2f}"

    lines = [
        "# AI paper-trading test - results (version 3: stock picking)",
        "",
        f"Last update: {s['today']} - status: {status}",
        "",
        "Simulated money only. No real money is used or at risk.",
        "",
        f"Results restated as if ${real:,.0f} had been invested.",
        "",
        "| | AI strategy | Buy and hold SPY |",
        "|---|---|---|",
        f"| Return before costs | {pct(s['gross_return'])} | {pct(s['bench_return'])} |",
        f"| Trading fees (modelled) | {usd(s['fees_real'])} | {usd(s['bench_fees'])} |",
        f"| Claude API cost (measured) | {usd(s['api_cost'])} | $0.00 |",
        f"| Other costs | {usd(s['other_costs'])} | $0.00 |",
        f"| Gain after all costs | {usd(s['strat_net_usd'])} ({pct(s['strat_net_usd'] / real)}) "
        f"| {usd(s['bench_net_usd'])} ({pct(s['bench_net_usd'] / real)}) |",
        f"| Worst fall from a peak | {pct(-s['strat_drawdown'])} | {pct(-s['bench_drawdown'])} |",
        "",
        f"**Verdict so far: the AI is {verdict} buy-and-hold by {usd(abs(s['edge_usd']))} after all costs.**",
        "",
        f"Days since start: {s['days_elapsed']} - AI decisions made: {s['decisions']} - "
        f"API budget used: {usd(s['api_cost'])} of {usd(config.API_BUDGET_USD)}.",
        "",
        f"Stop-losses that sold a position between runs: {s['stop_fills']}.",
        "",
        "Under 12 months, a result either way can be luck. Dividends are left out on both sides.",
    ]
    if s["shadows"]:
        lines += ["", "Simple rules on the same days, prices and fees (no AI cost):", "",
                  "| Rule | Gain after fees |", "|---|---|"]
        lines += [f"| {SHADOW_LABELS[k]} | {usd(v)} ({pct(v / real)}) |" for k, v in s["shadows"].items()]
    if last:
        held = ", ".join(f"{k} {v * 100:.0f}%" for k, v in sorted(last["weights"].items(), key=lambda x: -x[1])
                         if v > 0) or "all cash"
        lines += ["", f"Last decision ({last['date']}): {held}.", "", f"Reason given: {last['rationale']}"]
        stops = state.get("stops", {})
        if stops:
            lines += ["", "Stop-losses in place: " + ", ".join(f"{k} at {v:.2f}" for k, v in sorted(stops.items())) + "."]
    return "\n".join(lines) + "\n"
