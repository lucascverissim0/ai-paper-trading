"""Starts this project's runs at the right minute.

GitHub's own timer starts this project's scheduled runs 8 to 12 hours late (November-December 2026: the
daily-run tries planned for 14:50-19:40 UTC started between 22:00 and 09:00 UTC, after the US close), so the
stock-picking run decided on only 5 of 16 trading days. The keeper is a chain of GitHub runs that wait: each
run sleeps until something is due, starts it, and after about 5.5 hours queues the next keeper run, which
takes over (GitHub stops a job at 6 hours). The workflow's concurrency group keeps one keeper at a time.

What it starts, as GitHub workflow runs:
- daily-run (stock picking, account 1) 30 minutes after the open of each trading day, and orchestrator-run
  (strategy orchestrator, account 2) 60 minutes after it; each once more 45 minutes later if its ledger still
  has no entry for that day (neither run ever decides twice a day);
- live-refresh every 15 minutes while the market is open, and once 5 minutes after the close.

It reads the market calendar from Alpaca, places no order and calls no AI.
Run with:  python -m bot.keeper   (on GitHub only: elsewhere it does nothing)
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import config
from .daytrade import Session, ny_date, parse_ts, sessions_between


@dataclass(frozen=True)
class Job:
    """A run started once each trading day, and once more if its day is still not saved."""
    workflow: str          # the GitHub workflow file
    state_path: str        # its ledger on main: an entry for the day means the day is done
    after_open_min: int    # first start this long after the open


JOBS = (Job("daily-run.yml", config.STATE_PATH, config.KEEPER_DAILY_RUN_AFTER_OPEN_MIN),
        Job("orchestrator-run.yml", config.ORCH_STATE_PATH, config.KEEPER_ORCH_RUN_AFTER_OPEN_MIN))


# --- what is due (pure functions) --------------------------------------------------------------
def session_on(sessions: list[Session], now: datetime) -> Session | None:
    """Today's trading session (New York date), or None on a weekend or holiday."""
    day = ny_date(now)
    return next((s for s in sessions if s.day == day), None)


def daily_run_window(now: datetime, session: Session | None,
                     after_open_min: int = config.KEEPER_DAILY_RUN_AFTER_OPEN_MIN) -> bool:
    """True while a daily run may be started today: from `after_open_min` after the open until 45 minutes
    before the close."""
    if session is None:
        return False
    first = session.open + timedelta(minutes=after_open_min)
    last = session.close - timedelta(minutes=config.KEEPER_DAILY_RUN_LAST_BEFORE_CLOSE_MIN)
    return first <= now < last


def daily_run_due(now: datetime, session: Session | None, starts: list[datetime],
                  after_open_min: int = config.KEEPER_DAILY_RUN_AFTER_OPEN_MIN) -> bool:
    """Start a daily run now? `starts`: when runs of that workflow were created, by anyone (those before
    today's open are ignored). At most KEEPER_DAILY_RUN_MAX_STARTS a day, KEEPER_DAILY_RUN_RETRY_MIN apart.
    The caller checks first that today's run is not already saved."""
    if not daily_run_window(now, session, after_open_min):
        return False
    today = [t for t in starts if t >= session.open]
    if len(today) >= config.KEEPER_DAILY_RUN_MAX_STARTS:
        return False
    return not today or now - max(today) >= timedelta(minutes=config.KEEPER_DAILY_RUN_RETRY_MIN)


def refresh_slots(session: Session) -> list[datetime]:
    """When the live view is refreshed: every 15 minutes after the open, then 5 minutes after the close."""
    step = timedelta(minutes=config.KEEPER_REFRESH_EVERY_MIN)
    slots, t = [], session.open + step
    while t <= session.close:
        slots.append(t)
        t += step
    slots.append(session.close + timedelta(minutes=config.KEEPER_REFRESH_AFTER_CLOSE_MIN))
    return slots


def refresh_due(now: datetime, session: Session | None, last: datetime | None) -> bool:
    """Start a live refresh now? Yes when the latest slot passed less than 15 minutes ago and this run has
    not refreshed since that slot (a slot missed by more than 15 minutes is simply skipped)."""
    if session is None:
        return False
    passed = [t for t in refresh_slots(session) if t <= now]
    if not passed:
        return False
    slot = passed[-1]
    if now - slot >= timedelta(minutes=config.KEEPER_REFRESH_EVERY_MIN):
        return False
    return last is None or last < slot


def ran_on(ledger: dict | None, day: str) -> bool:
    """True if a run's ledger already has this New York day (whatever it decided)."""
    return bool(ledger) and any(d.get("date") == day for d in ledger.get("days", []))


# --- the chain ----------------------------------------------------------------------------------
def merge_starts(own: list[datetime], listed: list[datetime]) -> list[datetime]:
    """This run's own starts plus the runs GitHub lists. GitHub stamps a run a few seconds after the keeper
    asked for it: a listed run created within KEEPER_START_MATCH_MIN of an own start is that same start."""
    tolerance = timedelta(minutes=config.KEEPER_START_MATCH_MIN)
    return own + [t for t in listed if not any(abs(t - o) <= tolerance for o in own)]


def keep(now: Callable[[], datetime], sleep: Callable[[float], None], sessions: list[Session],
         ledger: Callable[[str], dict | None], starts: Callable[[str], list[datetime]],
         dispatch: Callable[[str], str], until: datetime,
         say: Callable[[str], None] = lambda line: print(line, flush=True), jobs: tuple = JOBS) -> list[str]:
    """Waits until `until`, starting what is due. `ledger(path)` reads a ledger on main, `starts(workflow)`
    lists when GitHub created that workflow's runs. Returns the log it also says. A failed start never raises."""
    log: list[str] = []

    def note(line: str) -> None:
        log.append(line)
        say(line)

    last_refresh: datetime | None = None
    saved_days: dict[str, set[str]] = {j.workflow: set() for j in jobs}
    started: dict[str, list[datetime]] = {j.workflow: [] for j in jobs}  # starts this run made (accepted)
    next_check: dict[str, datetime | None] = {j.workflow: None for j in jobs}  # GitHub asked again after this
    while True:
        t = now()
        if t >= until:
            break
        session = session_on(sessions, t)
        if refresh_due(t, session, last_refresh):
            note(f"{t:%H:%M}Z live-refresh: {dispatch('live-refresh.yml')}")
            last_refresh = t
        for job in jobs:
            w, name = job.workflow, job.workflow.removesuffix(".yml")
            if (session is None or session.day in saved_days[w]
                    or not daily_run_due(t, session, started[w], job.after_open_min)
                    or (next_check[w] is not None and t < next_check[w])):
                continue
            if ran_on(ledger(job.state_path), session.day):
                saved_days[w].add(session.day)
                note(f"{t:%H:%M}Z {name}: already saved for {session.day}")
            elif daily_run_due(t, session, merge_starts(started[w], starts(w)), job.after_open_min):
                result = dispatch(w)
                note(f"{t:%H:%M}Z {name}: {result}")
                if result == "started":
                    started[w].append(t)
                else:  # GitHub refused or did not answer: try again a little later
                    next_check[w] = t + timedelta(minutes=config.KEEPER_RECHECK_MIN)
            else:  # started by another run a moment ago, or twice already today
                next_check[w] = t + timedelta(minutes=config.KEEPER_RECHECK_MIN)
        sleep(max(1.0, min(config.KEEPER_CHECK_SECONDS, (until - now()).total_seconds())))
    return log


# --- GitHub side ----------------------------------------------------------------------------------
def gh_dispatch(workflow: str) -> str:
    try:
        subprocess.run(["gh", "workflow", "run", workflow, "--ref", "main"], check=True, capture_output=True,
                       timeout=60)
    except Exception as e:
        return f"not started ({type(e).__name__})"
    return "started"


def gh_run_starts(workflow: str) -> list[datetime]:
    """When the latest runs of a workflow were created (any trigger)."""
    try:
        out = subprocess.run(["gh", "run", "list", "--workflow", workflow, "--limit", "20",
                              "--json", "createdAt"], check=True, capture_output=True, text=True, timeout=60)
        return [parse_ts(r["createdAt"]) for r in json.loads(out.stdout)]
    except Exception:
        return []


def main_ledger(path: str = config.STATE_PATH) -> dict | None:
    """A ledger as it is now on GitHub (other runs push it during the day)."""
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], check=True, capture_output=True, timeout=120)
        out = subprocess.run(["git", "show", f"origin/main:{path}"], check=True,
                             capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout)
    except Exception:
        return None  # unknown: the start is made, and daily-run itself refuses a second decision


def link(now: Callable[[], datetime], sleep: Callable[[float], None], broker,
         ledger: Callable[[str], dict | None], starts: Callable[[str], list[datetime]],
         dispatch: Callable[[str], str], say: Callable[[str], None] = lambda line: print(line, flush=True)) -> None:
    """One keeper run: read the market calendar, keep until the hand-over time, then queue the next keeper run.
    The run fails (GitHub emails the owner) if Alpaca refuses the keys, or if the calendar stayed unreadable
    for the whole run; in the second case the next keeper run is still queued, to try again."""
    started_at = now()
    until = started_at + timedelta(minutes=config.KEEPER_LINK_MIN)
    hand_over, problem = True, None
    try:
        today = ny_date(started_at)
        end = (started_at + timedelta(days=10)).date().isoformat()
        sessions = None
        while sessions is None and now() < until:
            try:
                sessions = sessions_between(broker, today, end)
            except Exception as e:
                if any(f"failed with {code}" in str(e) for code in (401, 403)):
                    raise SystemExit(f"Alpaca refused the keys: {e}") from None
                say(f"Market calendar unavailable ({type(e).__name__}): trying again in 5 minutes.")
                sleep(300)
        if sessions is None:
            problem = "The market calendar stayed unavailable for the whole run: nothing was started."
        say(f"Keeper until {until:%Y-%m-%d %H:%M}Z; trading days ahead: "
            + (", ".join(s.day for s in (sessions or [])[:5]) or "none"))
        keep(now, sleep, sessions or [], ledger, starts, dispatch, until, say)
    except KeyboardInterrupt:
        hand_over = False  # the run was cancelled by hand: cancelling a keeper run stops the chain
        raise
    finally:
        if not hand_over:
            say("Keeper cancelled: no next run queued.")
        elif now() - started_at >= timedelta(minutes=config.KEEPER_MIN_LIFE_FOR_HANDOVER_MIN):
            say(f"Next keeper run: {dispatch('keeper.yml')}.")
        else:
            # Failing at once again and again would start runs in a tight loop: stop the chain instead.
            # GitHub emails the failure; the workflow's own schedule tries again a few hours later.
            say("Keeper stopped early: no next run queued (the schedule restarts it).")
    if problem:
        raise SystemExit(problem)


def main() -> None:
    from .alpaca import AlpacaPaper

    if os.environ.get("GITHUB_ACTIONS") != "true" or not os.environ.get("GH_TOKEN"):
        print("The keeper runs on GitHub only: nothing to do here.")
        return
    broker = AlpacaPaper(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
    link(lambda: datetime.now(timezone.utc), time.sleep, broker, main_ledger, gh_run_starts, gh_dispatch)


if __name__ == "__main__":
    main()
