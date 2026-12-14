"""Offline tests of the watchdog (bot/watchdog.py): a fake GitHub, no network.

Run with:  python3 -m unittest tests.test_watchdog
"""
from __future__ import annotations

import unittest
from datetime import datetime, timezone

from bot import config, watchdog
from tests.test_gate import REAL, orch_day, stock_day

DAYS = ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23",
        "2026-12-24", "2026-12-28"]   # 2026-12-25 is a market holiday


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class FakeGitHub:
    def __init__(self):
        self.issues: list[dict] = []
        self.labels_made = 0

    def ensure_labels(self):
        self.labels_made += 1

    def list_issues(self):
        return [dict(i) for i in self.issues]

    def create(self, title, body, labels):
        number = len(self.issues) + 1
        self.issues.append({"number": number, "title": title, "body": body, "state": "OPEN",
                            "labels": [{"name": n} for n in labels]})
        return f"#{number}"

    def close(self, number, comment):
        self.issues[number - 1]["state"] = "CLOSED"
        self.issues[number - 1]["comment"] = comment

    def titled(self, start: str) -> list[dict]:
        return [i for i in self.issues if i["title"].startswith(start)]


def both(days: list[str]):
    return {"days": [stock_day(d, status="waiting") for d in days]}, {"days": [orch_day(d) for d in days]}


class Alerts(unittest.TestCase):
    def run_at(self, gh, ledger, orch, now, days=DAYS, decision=None):
        watchdog.run(gh, ledger, orch, REAL, days, 1.08, utc(now), decision, say=lambda line: None)

    def test_missing_day_opens_one_alert_naming_lucas(self):
        gh = FakeGitHub()
        ledger, orch = both(["2026-12-15"])
        orch["days"].append(orch_day("2026-12-16"))
        self.run_at(gh, ledger, orch, "2026-12-16T18:00")
        alerts = gh.titled("Trading day")
        self.assertEqual([i["title"] for i in alerts], [watchdog.alert_title("2026-12-16")])
        self.assertIn("@" + config.WATCHDOG_OWNER, alerts[0]["body"])
        self.assertIn("AI stock picker: no decision saved", alerts[0]["body"])
        self.assertNotIn("Strategies run", alerts[0]["body"])
        self.run_at(gh, ledger, orch, "2026-12-16T20:00")          # the next run: no second issue
        self.assertEqual(len(gh.titled("Trading day")), 1)

    def test_alert_closes_when_the_next_day_is_fine(self):
        gh = FakeGitHub()
        ledger, orch = both(["2026-12-15"])
        self.run_at(gh, ledger, orch, "2026-12-16T18:00")
        self.assertEqual(gh.titled("Trading day")[0]["state"], "OPEN")
        ledger["days"].append(stock_day("2026-12-17", status="waiting"))
        orch["days"].append(orch_day("2026-12-17"))
        self.run_at(gh, ledger, orch, "2026-12-17T18:00")
        alert = gh.titled("Trading day")[0]
        self.assertEqual(alert["state"], "CLOSED")
        self.assertIn("stays counted", alert["comment"])
        self.run_at(gh, ledger, orch, "2026-12-17T20:00")          # a closed alert is not opened again
        self.assertEqual(len(gh.titled("Trading day")), 1)

    def test_late_decision_is_an_alert(self):
        gh = FakeGitHub()
        ledger, orch = both(["2026-12-15"])
        orch["days"][0]["decided_at"] = "2026-12-15T17:10:00Z"
        self.run_at(gh, ledger, orch, "2026-12-15T18:00")
        self.assertIn("decided late, at 17:10 UTC", gh.titled("Trading day")[0]["body"])

    def test_days_after_the_decision_day_are_still_watched(self):
        gh = FakeGitHub()
        day = "2027-02-18"
        ledger, orch = both([day])
        ledger["days"] = []
        self.run_at(gh, ledger, orch, day + "T18:00", days=[day])
        self.assertEqual([i["title"] for i in gh.issues], [watchdog.alert_title(day)])

    def test_no_alert_on_a_holiday_or_before_the_deadline(self):
        gh = FakeGitHub()
        ledger, orch = both(DAYS[:8])                               # up to 2026-12-24, all fine
        self.run_at(gh, ledger, orch, "2026-12-25T23:00")           # Christmas: not a trading day
        self.run_at(gh, ledger, orch, "2026-12-28T17:44")           # within the grace after the 2026-12-28 deadline
        self.assertEqual(gh.issues, [])

    def test_nothing_before_the_first_day(self):
        gh = FakeGitHub()
        self.run_at(gh, None, None, "2026-12-14T20:00", days=["2026-12-14"])
        self.assertEqual((gh.issues, gh.labels_made), ([], 0))


class OrderIssues(unittest.TestCase):
    def test_orders_issue_once_with_rehearsal_label(self):
        gh = FakeGitHub()
        ledger, orch = both(["2026-12-15"])
        ledger["days"][0] = stock_day("2026-12-15", weights={"HAE": 0.1}, prices={"HAE": 108.0},
                                      orders=[{"symbol": "HAE", "side": "buy", "filled_usd": 10000.0,
                                               "status": "filled"}])
        for now in ("2026-12-15T18:00", "2026-12-15T20:00"):
            watchdog.run(gh, ledger, orch, REAL, DAYS, 1.08, utc(now), say=lambda line: None)
        issues = gh.titled("Orders to place")
        self.assertEqual(len(issues), 1)
        self.assertEqual({lbl["name"] for lbl in issues[0]["labels"]}, {watchdog.ORDERS, watchdog.REHEARSAL})
        self.assertIn("rehearsal, no real money", issues[0]["body"])
        self.assertIn("buy HAE for about 100 EUR", issues[0]["body"])

    def _after(self, decision):
        gh = FakeGitHub()
        before, day = config.GATE_DECISION_DAY, "2027-02-18"
        ledger = {"days": [stock_day(day, orders=[{"symbol": "HAE", "side": "sell", "filled_usd": 5000.0,
                                                   "status": "filled"}])]}
        orch = {"days": [orch_day(before), orch_day(day, signal="QQQ")]}
        watchdog.run(gh, ledger, orch, REAL, [day], 1.08, utc(day + "T18:00"), decision, say=lambda line: None)
        return gh.titled("Orders to place")

    def test_after_the_decision_only_the_winner_and_no_rehearsal_label(self):
        issues = self._after({"winner": "trend_rule"})
        self.assertEqual(len(issues), 1)
        self.assertEqual({lbl["name"] for lbl in issues[0]["labels"]}, {watchdog.ORDERS})
        self.assertIn("orders to place at the broker today", issues[0]["body"])
        self.assertIn("Trend rule: buy", issues[0]["body"])
        self.assertNotIn("AI stock picker", issues[0]["body"])

    def test_after_the_decision_nothing_if_neither_passed(self):
        self.assertEqual(self._after({"winner": None}), [])
        self.assertEqual(self._after(None), [])

    def test_quiet_days_make_no_orders_issue(self):
        gh = FakeGitHub()
        ledger, orch = both(DAYS[:3])
        watchdog.run(gh, ledger, orch, REAL, DAYS, 1.08, utc("2026-12-17T18:00"), say=lambda line: None)
        self.assertEqual(gh.titled("Orders to place"), [])


class TestAlert(unittest.TestCase):
    def test_names_lucas_and_is_never_closed_by_the_day_check(self):
        gh = FakeGitHub()
        watchdog.test_alert(gh, utc("2026-12-14T15:00"))
        issue = gh.issues[0]
        self.assertIn("@" + config.WATCHDOG_OWNER, issue["body"])
        self.assertEqual(issue["labels"], [])
        ledger, orch = both(["2026-12-15"])
        watchdog.run(gh, ledger, orch, REAL, DAYS, 1.08, utc("2026-12-15T18:00"), say=lambda line: None)
        self.assertEqual(issue["state"], "OPEN")


if __name__ == "__main__":
    unittest.main()
