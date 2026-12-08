"""Offline tests of the keeper (bot/keeper.py): a fake clock, no network, no GitHub.

Run with:  python3 -m unittest tests.test_keeper
"""
from __future__ import annotations

import os
import re
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from pathlib import Path

from bot import config, keeper
from bot.alpaca import AlpacaError
from bot.daytrade import Session, at_ny

FRIDAY = "2026-11-20"     # New York winter time (UTC-5): the open 9:30 is 14:30 UTC
HALF_DAY = "2026-11-27"   # day after Thanksgiving: closes at 13:00


def ny(hhmm: str, day: str = FRIDAY) -> datetime:
    return at_ny(day, hhmm).astimezone(timezone.utc)


def session(day: str = FRIDAY, close: str = "16:00") -> Session:
    return Session(day, at_ny(day, "09:30"), at_ny(day, close))


class FakeClock:
    def __init__(self, start: datetime):
        self.t = start

    def now(self) -> datetime:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


DAILY, ORCH = "daily-run.yml", "orchestrator-run.yml"
LEDGERS = {config.STATE_PATH: DAILY, config.ORCH_STATE_PATH: ORCH}


class FakeGitHub:
    """Records starts; a started daily run saves its day in its ledger after `saves_after` minutes."""

    def __init__(self, clock: FakeClock, saves_after: float | None = 15, fail: bool = False):
        self.clock, self.saves_after, self.fail = clock, saves_after, fail
        self.calls: list[tuple[datetime, str]] = []
        self.other_starts: dict[str, list[datetime]] = {DAILY: [], ORCH: []}   # runs started by someone else
        self.saved_at: dict[str, datetime | None] = {DAILY: None, ORCH: None}

    def dispatch(self, workflow: str) -> str:
        self.calls.append((self.clock.now(), workflow))
        if workflow in self.saved_at and self.saves_after is not None and self.saved_at[workflow] is None:
            self.saved_at[workflow] = self.clock.now() + timedelta(minutes=self.saves_after)
        return "not started (CalledProcessError)" if self.fail else "started"

    def starts(self, workflow: str) -> list[datetime]:
        """As GitHub lists them: a run is stamped a few seconds after it was asked for; refused ones are absent."""
        own = [t + timedelta(seconds=7) for t, w in self.calls if w == workflow and not self.fail]
        return own + [t for t in self.other_starts.get(workflow, []) if t <= self.clock.now()]

    def ledger(self, path: str) -> dict:
        saved = self.saved_at[LEDGERS[path]]
        if saved is not None and self.clock.now() >= saved:
            return {"days": [{"date": FRIDAY, "status": "ok"}]}
        return {"days": [{"date": "2026-11-19"}]}

    def runs(self, workflow: str) -> list[datetime]:
        return [t for t, w in self.calls if w == workflow]


def run_day(gh: FakeGitHub, clock: FakeClock, until: datetime, sessions=None) -> list[str]:
    return keeper.keep(clock.now, clock.sleep, [session()] if sessions is None else sessions, gh.ledger,
                       gh.starts, gh.dispatch, until, say=lambda line: None)


class PureRulesTest(unittest.TestCase):
    def test_session_on(self):
        s = session()
        self.assertIs(keeper.session_on([s], ny("08:00")), s)
        self.assertIs(keeper.session_on([s], ny("23:30")), s)          # still Friday in New York
        self.assertIsNone(keeper.session_on([s], ny("09:00", "2026-11-21")))

    def test_daily_run_window(self):
        s = session()
        self.assertFalse(keeper.daily_run_window(ny("09:59"), s))
        self.assertTrue(keeper.daily_run_window(ny("10:00"), s))
        self.assertTrue(keeper.daily_run_window(ny("15:14"), s))
        self.assertFalse(keeper.daily_run_window(ny("15:15"), s))       # last 45 minutes
        half = session(HALF_DAY, "13:00")
        self.assertTrue(keeper.daily_run_window(ny("12:14", HALF_DAY), half))
        self.assertFalse(keeper.daily_run_window(ny("12:15", HALF_DAY), half))
        self.assertFalse(keeper.daily_run_window(ny("10:00"), None))
        self.assertFalse(keeper.daily_run_window(ny("10:29"), s, 60))     # the orchestrator: an hour after the open
        self.assertTrue(keeper.daily_run_window(ny("10:30"), s, 60))

    def test_daily_run_due(self):
        s = session()
        self.assertTrue(keeper.daily_run_due(ny("10:00"), s, []))
        self.assertTrue(keeper.daily_run_due(ny("10:00"), s, [ny("09:00")]))         # before the open: ignored
        self.assertFalse(keeper.daily_run_due(ny("10:30"), s, [ny("10:00")]))
        self.assertTrue(keeper.daily_run_due(ny("10:45"), s, [ny("10:00")]))         # retry 45 minutes later
        self.assertFalse(keeper.daily_run_due(ny("13:00"), s, [ny("10:00"), ny("10:45")]))  # twice already
        self.assertFalse(keeper.daily_run_due(ny("09:45"), s, []))

    def test_refresh_slots(self):
        slots = keeper.refresh_slots(session())
        self.assertEqual(slots[0], ny("09:45"))
        self.assertEqual(slots[-2], ny("16:00"))
        self.assertEqual(slots[-1], ny("16:05"))
        self.assertEqual(len(slots), 27)

    def test_refresh_due(self):
        s = session()
        self.assertFalse(keeper.refresh_due(ny("09:44"), s, None))
        self.assertTrue(keeper.refresh_due(ny("09:45"), s, None))
        self.assertFalse(keeper.refresh_due(ny("09:50"), s, ny("09:45")))
        self.assertTrue(keeper.refresh_due(ny("10:01"), s, ny("09:45")))
        self.assertTrue(keeper.refresh_due(ny("16:06"), s, ny("16:00")))   # once after the close
        self.assertFalse(keeper.refresh_due(ny("16:21"), s, ny("16:06")))
        self.assertFalse(keeper.refresh_due(ny("16:21"), s, None))         # slot missed by over 15 min: skipped
        self.assertFalse(keeper.refresh_due(ny("10:00"), None, None))

    def test_ran_on(self):
        self.assertTrue(keeper.ran_on({"days": [{"date": FRIDAY, "decision_status": "no_data"}]}, FRIDAY))
        self.assertFalse(keeper.ran_on({"days": [{"date": "2026-11-19"}]}, FRIDAY))
        self.assertFalse(keeper.ran_on(None, FRIDAY))


class ChainTest(unittest.TestCase):
    def test_a_normal_day(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)
        log = run_day(gh, clock, ny("18:00"))
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:00")])
        self.assertEqual(gh.runs("orchestrator-run.yml"), [ny("10:30")])
        refreshes = gh.runs("live-refresh.yml")
        self.assertEqual(len(refreshes), 27)
        self.assertEqual(refreshes[0], ny("09:45"))
        self.assertEqual(refreshes[-1], ny("16:05"))
        self.assertTrue(any("already saved" in line for line in log))
        self.assertEqual(clock.now(), ny("18:00"))

    def test_retry_once_when_the_run_saves_nothing(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock, saves_after=None)
        run_day(gh, clock, ny("18:00"))
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:00"), ny("10:45")])
        self.assertEqual(gh.runs("orchestrator-run.yml"), [ny("10:30"), ny("11:15")])

    def test_already_saved_starts_nothing(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)
        gh.saved_at[DAILY] = ny("07:00")
        run_day(gh, clock, ny("18:00"))
        self.assertEqual(gh.runs("daily-run.yml"), [])
        self.assertEqual(gh.runs("orchestrator-run.yml"), [ny("10:30")])   # each run has its own ledger

    def test_started_by_someone_else(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)
        gh.other_starts[DAILY] = [ny("09:58")]       # e.g. GitHub's own timer, for once on time
        gh.saved_at[DAILY] = ny("10:20")
        run_day(gh, clock, ny("18:00"))
        self.assertEqual(gh.runs("daily-run.yml"), [])

    def test_a_link_starting_mid_day_after_the_first_start(self):
        clock = FakeClock(ny("10:20"))
        gh = FakeGitHub(clock, saves_after=None)
        gh.other_starts[DAILY] = [ny("10:00")]       # made by the previous keeper run, nothing saved
        run_day(gh, clock, ny("12:00"))
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:45")])

    def test_weekend_starts_nothing(self):
        clock = FakeClock(ny("08:00", "2026-11-21"))
        gh = FakeGitHub(clock)
        run_day(gh, clock, ny("18:00", "2026-11-21"))
        self.assertEqual(gh.calls, [])

    def test_refused_starts_are_tried_again_every_5_minutes(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock, saves_after=None, fail=True)
        log = run_day(gh, clock, ny("12:00"))
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:00") + timedelta(minutes=5 * k) for k in range(24)])
        self.assertEqual(gh.runs("orchestrator-run.yml"), [ny("10:30") + timedelta(minutes=5 * k) for k in range(18)])
        self.assertTrue(any("not started" in line for line in log))

    def test_merge_starts(self):
        own = [ny("10:00")]
        self.assertEqual(keeper.merge_starts(own, [ny("10:00") + timedelta(seconds=7)]), own)  # the same run
        self.assertEqual(keeper.merge_starts(own, [ny("09:40")]), own + [ny("09:40")])
        self.assertEqual(keeper.merge_starts([], [ny("09:40")]), [ny("09:40")])

    def test_crosses_midnight_into_the_next_session(self):
        monday = "2026-11-23"
        clock = FakeClock(ny("20:00"))
        gh = FakeGitHub(clock)
        gh.saved_at = {DAILY: ny("10:20"), ORCH: ny("10:50")}   # Friday already saved
        run_day(gh, clock, ny("10:01", monday), sessions=[session(), session(monday)])
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:00", monday)])
        self.assertEqual(gh.runs("orchestrator-run.yml"), [])              # not due before 10:30


class FakeCalendarBroker:
    def __init__(self, error: Exception | None = None):
        self.error = error

    def calendar(self, start: str, end: str) -> list[dict]:
        if self.error:
            raise self.error
        return [{"date": FRIDAY, "open": "09:30", "close": "16:00"}]


class LinkTest(unittest.TestCase):
    def link(self, broker, clock, gh, sleep=None):
        keeper.link(clock.now, sleep or clock.sleep, broker, gh.ledger, gh.starts, gh.dispatch,
                    say=lambda line: None)

    def test_a_run_hands_over_at_the_end(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)
        self.link(FakeCalendarBroker(), clock, gh)
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:00")])
        self.assertEqual(gh.runs("keeper.yml"), [ny("08:00") + timedelta(minutes=config.KEEPER_LINK_MIN)])

    def test_refused_keys_stop_the_chain_at_once(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)
        refused = AlpacaError("GET https://paper-api.alpaca.markets/v2/calendar failed with 401: unauthorized")
        with self.assertRaises(SystemExit):
            self.link(FakeCalendarBroker(refused), clock, gh)
        self.assertEqual(gh.calls, [])

    def test_calendar_down_all_run_fails_but_hands_over(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)
        with self.assertRaises(SystemExit):
            self.link(FakeCalendarBroker(AlpacaError("GET .../v2/calendar failed with 503: busy")), clock, gh)
        self.assertEqual([w for _, w in gh.calls], ["keeper.yml"])

    def test_a_cancelled_run_queues_no_next_one(self):
        clock = FakeClock(ny("08:00"))
        gh = FakeGitHub(clock)

        def sleep(seconds: float) -> None:
            clock.sleep(seconds)
            if clock.now() >= ny("11:00"):
                raise KeyboardInterrupt  # GitHub cancels a run with an interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.link(FakeCalendarBroker(), clock, gh, sleep)
        self.assertEqual(gh.runs("keeper.yml"), [])
        self.assertEqual(gh.runs("daily-run.yml"), [ny("10:00")])


class MainTest(unittest.TestCase):
    def test_does_nothing_off_github(self):
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "", "GH_TOKEN": ""}), \
                mock.patch.object(keeper, "gh_dispatch") as dispatch:
            keeper.main()
        dispatch.assert_not_called()

    def test_an_early_failure_queues_no_next_run(self):
        def no_keys(*args):
            raise SystemExit("Alpaca paper keys are missing")
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GH_TOKEN": "x"}), \
                mock.patch("bot.alpaca.AlpacaPaper", side_effect=no_keys), \
                mock.patch.object(keeper, "gh_dispatch") as dispatch:
            with self.assertRaises(SystemExit):
                keeper.main()
        dispatch.assert_not_called()

    def test_settings_hold_together(self):
        workflow = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "keeper.yml"
        timeout = int(re.search(r"timeout-minutes:\s*(\d+)", workflow.read_text()).group(1))
        self.assertLessEqual(config.KEEPER_LINK_MIN + 10, timeout)  # time left to queue the next run
        self.assertGreater(config.KEEPER_LINK_MIN, config.KEEPER_MIN_LIFE_FOR_HANDOVER_MIN)
        for job in keeper.JOBS:   # every run the keeper starts exists and can be started by hand
            text = (workflow.parent / job.workflow).read_text()
            self.assertIn("workflow_dispatch", text, job.workflow)


if __name__ == "__main__":
    unittest.main()
