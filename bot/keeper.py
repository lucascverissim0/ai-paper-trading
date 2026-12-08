"""Starts this project's runs at the right minute.

GitHub's own timer starts this project's scheduled runs 8 to 12 hours late (November-December 2026: the
daily-run tries planned for 14:50-19:40 UTC started between 22:00 and 09:00 UTC, after the US close), so the
stock-picking run decided on only 5 of 16 trading days. The keeper is a chain of GitHub runs that wait: each
run sleeps until something is due, starts it, and after about 5.5 hours queues the next keeper run, which
takes over (GitHub stops a job at 6 hours). The workflow's concurrency group keeps one keeper at a time.

What it starts, as GitHub workflow runs:
- daily-run 30 minutes after the open of each trading day, and once more 45 minutes later if that day's run
  is still not saved (daily-run itself never decides twice a day);
- live-refresh every 15 minutes while the market is open, and once 5 minutes after the close.

It reads the market calendar from Alpaca, places no order and calls no AI.
Run with:  python -m bot.keeper   (on GitHub only: elsewhere it does nothing)
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import config
from .daytrade import Session, ny_date, parse_ts, sessions_between


# --- what is due (pure functions) --------------------------------------------------------------
def session_on(sessions: list[Session], now: datetime) -> Session | None:
    """Today's trading session (New York date), or None on a weekend or holiday."""
    day = ny_date(now)
    return next((s for s in sessions if s.day == day), None)


def daily_run_window(now: datetime, session: Session | None) -> bool:
    """True while the stock-picking run may be started today."""
    if session is None:
        return False
    first = session.open + timedelta(minutes=config.KEEPER_DAILY_RUN_AFTER_OPEN_MIN)
    last = session.close - timedelta(minutes=config.KEEPER_DAILY_RUN_LAST_BEFORE_CLOSE_MIN)
    return first <= now < last


def daily_run_due(now: datetime, session: Session | None, starts: list[datetime]) -> bool:
    """Start the stock-picking run now? `starts`: when daily-run runs were created since today's open, by
    anyone. At most KEEPER_DAILY_RUN_MAX_STARTS a day, KEEPER_DAILY_RUN_RETRY_MIN apart. The caller checks
    first that today's run is not already saved."""
    if not daily_run_window(now, session):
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
    """True if the stock-picking run already saved this New York day (whatever it decided)."""
    return bool(ledger) and any(d.get("date") == day for d in ledger.get("days", []))


# --- the chain ----------------------------------------------------------------------------------
def keep(now: Callable[[], datetime], sleep: Callable[[float], None], sessions: list[Session],
         ledger: Callable[[], dict | None], starts: Callable[[], list[datetime]],
         dispatch: Callable[[str], str], until: datetime,
         say: Callable[[str], None] = lambda line: print(line, flush=True)) -> list[str]:
    """Waits until `until`, starting what is due. Returns the log it also says. A failed start never raises."""
    log: list[str] = []

    def note(line: str) -> None:
        log.append(line)
        say(line)

    last_refresh: datetime | None = None
    saved_days: set[str] = set()
    started: list[datetime] = []    # daily-run starts made by this run
    next_check = None               # GitHub is asked again only after this time
    while True:
        t = now()
        if t >= until:
            break
        session = session_on(sessions, t)
        if refresh_due(t, session, last_refresh):
            note(f"{t:%H:%M}Z live-refresh: {dispatch('live-refresh.yml')}")
            last_refresh = t
        if (session is not None and session.day not in saved_days and daily_run_due(t, session, started)
                and (next_check is None or t >= next_check)):
            if ran_on(ledger(), session.day):
                saved_days.add(session.day)
                note(f"{t:%H:%M}Z daily-run: already saved for {session.day}")
            elif daily_run_due(t, session, started + [s for s in starts() if s not in started]):
                note(f"{t:%H:%M}Z daily-run: {dispatch('daily-run.yml')}")
                started.append(t)
            else:  # started by someone else a moment ago, or twice already today
                next_check = t + timedelta(minutes=config.KEEPER_RECHECK_MIN)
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


def gh_daily_run_starts() -> list[datetime]:
    """When the latest daily-run runs were created (any trigger)."""
    try:
        out = subprocess.run(["gh", "run", "list", "--workflow", "daily-run.yml", "--limit", "20",
                              "--json", "createdAt"], check=True, capture_output=True, text=True, timeout=60)
        return [parse_ts(r["createdAt"]) for r in json.loads(out.stdout)]
    except Exception:
        return []


def main_ledger() -> dict | None:
    """The stock-picking ledger as it is now on GitHub (other runs push it during the day)."""
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], check=True, capture_output=True, timeout=120)
        out = subprocess.run(["git", "show", f"origin/main:{config.STATE_PATH}"], check=True,
                             capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout)
    except Exception:
        return None  # unknown: the start is made, and daily-run itself refuses a second decision


def main() -> None:
    from .alpaca import AlpacaPaper

    if os.environ.get("GITHUB_ACTIONS") != "true" or not os.environ.get("GH_TOKEN"):
        print("The keeper runs on GitHub only: nothing to do here.")
        return
    started_at = datetime.now(timezone.utc)
    until = started_at + timedelta(minutes=config.KEEPER_LINK_MIN)
    try:
        broker = AlpacaPaper(os.environ.get("ALPACA_KEY_ID", ""), os.environ.get("ALPACA_SECRET_KEY", ""))
        today = ny_date(started_at)
        end = (started_at + timedelta(days=10)).date().isoformat()
        sessions = None
        while sessions is None and datetime.now(timezone.utc) < until:
            try:
                sessions = sessions_between(broker, today, end)
            except Exception as e:  # Alpaca briefly unreachable: try again rather than break the chain
                print(f"Market calendar unavailable ({type(e).__name__}): trying again in 5 minutes.")
                time.sleep(300)
        print(f"Keeper until {until:%Y-%m-%d %H:%M}Z; trading days ahead: "
              + (", ".join(s.day for s in (sessions or [])[:5]) or "none"))
        keep(lambda: datetime.now(timezone.utc), time.sleep, sessions or [], main_ledger, gh_daily_run_starts,
             gh_dispatch, until)
    finally:
        lived = datetime.now(timezone.utc) - started_at
        if lived >= timedelta(minutes=config.KEEPER_MIN_LIFE_FOR_HANDOVER_MIN):
            print(f"Next keeper run: {gh_dispatch('keeper.yml')}.")
        else:
            # Failing at once again and again would start runs in a tight loop: stop the chain instead.
            # GitHub emails the failure; the workflow's own schedule tries again a few hours later.
            print("Keeper stopped early: no next run queued (the schedule restarts it).")


if __name__ == "__main__":
    main()
