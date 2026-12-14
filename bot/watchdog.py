"""Watchdog for the February real-money test: GitHub issues that GitHub e-mails to Lucas.

- An alert when a counted trading day has no decision saved on time (bot/gate.py, check 1), one issue per day;
  open alerts are closed as soon as the latest counted day is fine again (the miss stays counted).
- An "Orders to place" issue for each counted day with orders at real size (the stock picker traded or set
  stop-losses, or the trend rule switched), labelled "rehearsal" until the decision day: Lucas practises the
  manual routine at his broker from December.

Runs on GitHub's own timer every 2 hours (watchdog workflow), apart from the keeper chain, so a broken keeper
is caught too. It reads the ledgers and docs/data/gate.json (written just before by bot.gate). No order, no AI.
Run with:  python -m bot.watchdog   (on GitHub only: elsewhere it does nothing)
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

from . import config, gate

ALERT, ORDERS, REHEARSAL = "watchdog", "orders", "rehearsal"
LABELS = {
    ALERT: ("d73a4a", "A trading day without a decision on time"),
    ORDERS: ("0e8a16", "Orders to place at the broker"),
    REHEARSAL: ("c5def5", "Before the real-money decision: practice only"),
}
WHO = (("AI stock picker", "decision_status", gate.STOCK_OK), ("Strategies run (trend rule)", "status", gate.ORCH_OK))


def alert_title(day: str) -> str:
    return f"Trading day {day}: no decision on time"


def orders_title(day: str) -> str:
    return f"Orders to place for {day}"


def day_problems(day: str, ledger: dict | None, orch: dict | None) -> list[str]:
    out = []
    for (name, key, ok), state in zip(WHO, (ledger, orch)):
        why = gate.problem(day, gate.by_date(state), key, ok)
        if why:
            out.append(f"{name}: {why}")
    return out


def alert_body(day: str, problems: list[str]) -> str:
    return "\n".join([
        f"@{config.WATCHDOG_OWNER} the trading day {day} has no decision saved before "
        f"{config.GATE_DEADLINE_UTC} UTC:", ""] + [f"- {p}" for p in problems] + [
        "",
        "What to do: open the Actions tab and look at the daily-run, orchestrator-run and keeper runs of that day. "
        "A miss stays counted in the February check (check 1, On time) even after a fix.",
        "This issue closes by itself when the next trading day is decided on time."])


def orders_body(day: str, lines: list[str], rehearsal: bool) -> str:
    head = (f"@{config.WATCHDOG_OWNER} rehearsal, no real money until the decision on {config.GATE_DECISION_DAY} "
            "is made. "
            "Read the orders, check that you could place them in the broker's app, then close this issue."
            if rehearsal else
            f"@{config.WATCHDOG_OWNER} orders to place at the broker today, at your real size.")
    return "\n".join([head, ""] + [f"- {x}" for x in lines] + [
        "", "Amounts are for 1,000 EUR; euro prices use the ECB rate and are approximate. The dashboard's "
        "February decision tab shows the full holdings."])


def run(gh, ledger: dict | None, orch: dict | None, real: dict, trading_days: list[str], rate: float,
        now: datetime, decision: dict | None = None, say=print) -> None:
    """Check every trading day from the first one, WATCHDOG_GRACE_MIN after its deadline (time for the run to
    push its ledger). Until the decision day, orders of both candidates are a rehearsal; after it, only the
    winner's orders are listed (none if neither passed)."""
    days = gate.passed_days(trading_days, now - timedelta(minutes=config.WATCHDOG_GRACE_MIN))
    if not days:
        say(f"No trading day to check yet (checks start with {config.GATE_FIRST_DAY}).")
        return
    gh.ensure_labels()
    issues = gh.list_issues()
    titles = {i["title"] for i in issues}

    for day in days:
        problems = day_problems(day, ledger, orch)
        if problems and alert_title(day) not in titles:
            say(f"Alert for {day}: {gh.create(alert_title(day), alert_body(day, problems), [ALERT])}")
    last = days[-1]
    if not day_problems(last, ledger, orch):
        for i in issues:
            names = {lbl.get("name") for lbl in i.get("labels", [])}
            if i.get("state") == "OPEN" and ALERT in names:
                gh.close(i["number"], f"The trading day {last} was decided on time by both runs. The earlier miss "
                                      "stays counted in the February check.")
                say(f"Closed alert #{i['number']}.")

    won = (decision or {}).get("winner")
    for day in days:
        rehearsal = day <= config.GATE_DECISION_DAY
        if not rehearsal and not won:
            continue
        which = (gate.STOCK, gate.TREND) if rehearsal else (won,)
        lines = gate.order_lines(day, ledger, orch, real, rate, which)
        if lines and orders_title(day) not in titles:
            labels = [ORDERS] + ([REHEARSAL] if rehearsal else [])
            say(f"Orders for {day}: {gh.create(orders_title(day), orders_body(day, lines, rehearsal), labels)}")
    say(f"Checked {len(days)} trading days, the latest {last}.")


class GhCli:
    """The few GitHub calls the watchdog makes, through the gh command (GH_TOKEN and GH_REPO set by the workflow)."""

    def _gh(self, *args: str) -> str:
        return subprocess.run(["gh", *args], check=True, capture_output=True, text=True, timeout=60).stdout

    def ensure_labels(self) -> None:
        for name, (color, text) in LABELS.items():
            self._gh("label", "create", name, "--color", color, "--description", text, "--force")

    def list_issues(self) -> list[dict]:
        return json.loads(self._gh("issue", "list", "--state", "all", "--limit", "500",
                                   "--json", "number,title,state,labels") or "[]")

    def create(self, title: str, body: str, labels: list[str]) -> str:
        args = ["issue", "create", "--title", title, "--body", body]
        for label in labels:
            args += ["--label", label]
        return self._gh(*args).strip()

    def close(self, number: int, comment: str) -> None:
        self._gh("issue", "close", str(number), "--comment", comment)


def test_alert(gh, now: datetime) -> str:
    """One issue that proves an alert reaches Lucas (started by hand: watchdog workflow, test_alert)."""
    gh.ensure_labels()
    return gh.create(f"Watchdog test {now:%Y-%m-%d %H:%M} UTC: did this e-mail reach you?",
                     f"@{config.WATCHDOG_OWNER} this is a test of the watchdog alerts, nothing is wrong. If GitHub "
                     "e-mailed you about this issue, real alerts will reach you too. Close this issue.", [])


def main() -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true" or not os.environ.get("GH_TOKEN"):
        print("The watchdog runs on GitHub only: nothing to do here.")
        return
    if os.environ.get("WATCHDOG_TEST_ALERT") == "true":
        print(f"Test alert: {test_alert(GhCli(), datetime.now(timezone.utc))}")
    data = gate.load(config.GATE_DATA_PATH)
    real = gate.load(config.REAL_MONEY_PATH)
    if not data or not data.get("trading_days") or not real:
        raise SystemExit("No February check data (bot.gate must run first): nothing checked.")
    rate = float((data.get("eur_usd") or {}).get("rate") or config.GATE_FALLBACK_EUR_USD)
    run(GhCli(), gate.load(config.STATE_PATH), gate.load(config.ORCH_STATE_PATH), real, data["trading_days"],
        rate, datetime.now(timezone.utc), data.get("decision"))


if __name__ == "__main__":
    main()
