"""Every setting of the paper-trading test lives here.

Change numbers here (or through environment variables), never inside the logic.
"""
from __future__ import annotations

import os


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return float(raw) if raw not in (None, "") else default


# --- What the AI may buy ---------------------------------------------------------
# Any active, tradable US-listed stock, ETF or ADR (foreign companies listed in the US) on these
# exchanges. Long only: no shorting, no borrowing. Over-the-counter shares are left out.
EXCHANGES = {"NYSE", "NASDAQ", "ARCA", "AMEX", "BATS"}
BENCHMARK = "SPY"  # the AI must beat simply buying and holding this

# Fixed ETFs whose prices are recorded every day for the free rule portfolios (no AI) on the dashboard.
SHADOW_ETFS = {
    "SPY": "US large companies (S&P 500)",
    "QQQ": "US large tech-heavy companies (Nasdaq-100)",
    "IWM": "US small companies (Russell 2000)",
    "EFA": "Developed markets outside North America",
    "EEM": "Emerging markets",
    "TLT": "US government bonds, 20+ years",
    "IEF": "US government bonds, 7-10 years",
    "GLD": "Gold",
}

# --- Stock screen (code only, free) -------------------------------------------------
BARS_FEED = os.environ.get("BARS_FEED") or "sip"  # all US exchanges; falls back to "iex" if refused
SCREEN_CALENDAR_DAYS = 400       # history fetched: enough for 52-week and 200-day figures
SCREEN_BATCH = 200               # symbols per price request
SCREEN_MIN_BARS = 221            # a 200-day average that can be compared with a month ago
MIN_PRICE = 5.0
MIN_DOLLAR_VOLUME = 20_000_000   # average traded per day over 50 days
RS_MIN_PERCENTILE = 70           # relative strength must beat 70% of liquid stocks
SCREEN_TOP_N = 40                # candidates shown to the AI each day
# Leveraged and inverse products are left out of the screen (the AI may still name one itself).
LEVERAGED_WORDS = ("2x", "3x", "-1x", "-2x", "-3x", "ultrapro", "ultrashort", "proshares ultra ", "leveraged",
                   "inverse", "daily target")

# --- Risk rules enforced by code, whatever the AI says --------------------------
# 2026-12-07 (Lucas's choice): orders under 3% and stops under 5% removed. At $1 + 0.1% per order a small
# change costs more than it can bring, and stops 2% below the price sold ANDG and HNGE the day they were bought.
MIN_TRADE_FRACTION = 0.03  # ignore changes smaller than 3% of the portfolio
DEFAULT_STOP = 0.08        # stop-loss 8% below the price when the AI gives none or an unusable one
MIN_STOP_GAP = 0.05        # a stop must sit at least 5% below the current price (a closer one is moved down to 5%)
MAX_STOP_GAP = 0.50        # and at most 50% below it
# No loss limit on the whole test and no cap per stock (Lucas's choice, 2026-11-13).

# --- Claude API ---------------------------------------------------------------
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL") or "claude-opus-5-5"     # research and decisions
CLAUDE_EFFORT = os.environ.get("CLAUDE_EFFORT") or "high"
RESEARCH_EFFORT = os.environ.get("RESEARCH_EFFORT") or "medium"
ANALYST_MODEL = os.environ.get("ANALYST_MODEL") or "claude-haiku-5-5"  # reads every candidate's news
ANALYST_EFFORT = os.environ.get("ANALYST_EFFORT") or "low"
MAX_OUTPUT_TOKENS = 16000
RESEARCH_MAX_TOKENS = 8000
ANALYST_MAX_TOKENS = 3000
ANALYST_NEWS = 15            # headlines read per candidate
ANALYST_REFRESH_DAYS = 7     # a candidate's card is rewritten after this many calendar days
ENSEMBLE_SIZE = 3            # independent decisions, combined by median weight
ENSEMBLE_MIN_VALID = 2       # fewer usable answers than this: hold
NEWS_SEARCH_MAX_USES = 5     # web searches in the market briefing on the first decision
ROUTINE_SEARCH_MAX_USES = 3  # on the other days: search results are most of the research bill
WEB_SEARCH_USD = 0.01        # $10 per 1,000 searches
RESEARCH_MAX_CONTINUATIONS = 2
# Upper bound used before spending: research can read many pages, so it is priced generously.
RESEARCH_WORST_CASE_USD = 1.50

# --- Free economic data (FRED public CSV downloads) -------------------------------
FRED_SERIES = {
    "DGS10": "US 10-year Treasury yield (%)",
    "DGS2": "US 2-year Treasury yield (%)",
    "T10Y2Y": "10-year minus 2-year yield spread (points)",
    "FEDFUNDS": "Fed funds rate (%)",
    "CPIAUCSL": "US consumer price index",
    "UNRATE": "US unemployment rate (%)",
    "BAMLH0A0HYM2": "High-yield bond spread (%)",
    "VIXCLS": "VIX volatility index",
}
# (input, output) US dollars per million tokens, first-party API prices.
MODEL_PRICES_PER_MTOK = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
HARD_API_LIMIT_USD = 200.0                     # Lucas's total API credit
API_BUDGET_USD = _float("API_BUDGET_USD", 60.0)  # what this test may spend (Lucas, 2026-11-13)

# --- Profitability accounting -------------------------------------------------
# Results are restated as if REAL_CAPITAL_USD had been invested, whatever the
# size of the paper account, with the fees a small European investor would pay.
REAL_CAPITAL_USD = _float("REAL_CAPITAL_USD", 1000.0)
FEE_PER_ORDER_USD = _float("FEE_PER_ORDER_USD", 1.00)  # broker fee per order
FEE_RATE = _float("FEE_RATE", 0.001)                  # spread + currency exchange
OTHER_MONTHLY_COSTS_USD = _float("OTHER_MONTHLY_COSTS_USD", 0.0)  # hosting etc.

# --- Prompt size ----------------------------------------------------------------
PROMPT_CLOSES = 20            # daily closes shown per candidate
RECENT_DECISIONS = 10         # past decisions shown to the AI

# --- Files ----------------------------------------------------------------------
STATE_PATH = os.environ.get("STATE_PATH") or "state/ledger.json"
REPORT_PATH = os.environ.get("REPORT_PATH") or "report.md"
DASHBOARD_DATA_PATH = os.environ.get("DASHBOARD_DATA_PATH") or "docs/data/dashboard.json"
LIVE_DATA_PATH = os.environ.get("LIVE_DATA_PATH") or "docs/data/live.json"

# --- Day trading (its own paper account, since 2026-11-19) ---------------------------------
# Opening-range breakout on "stocks in play" (Zarattini, Barbon & Aziz, 2024), long only, no borrowing.
# At 9:35 Claude reads each candidate's numbers and headlines and says which ones the rules may buy, best
# first; the rules do the buying, the stop-loss and the selling. Every position is sold before the close.
# Paused since 2026-12-07 (Lucas's choice): its own test on 2024-2026 prices loses 95% with Lucas's fees and
# 28% even with a no-commission broker, and the first 3 live trades all lost. While paused, a run makes no
# scan, no Claude call and no purchase; it still sells anything left on the account and still starts the
# stock-picking run when GitHub's timer is late. Set to True to trade again.
DT_TRADING = False
DT_REAL_CAPITAL_USD = _float("DT_REAL_CAPITAL_USD", 1000.0)  # results restated at this size
DT_MIN_PRICE = 5.0                 # the first 5-minute bar must open at $5 or more
DT_MIN_AVG_VOLUME = 1_000_000      # shares a day, average of the last 14 days
DT_MIN_ATR = 0.50                  # dollars, average true range of the last 14 days
DT_LOOKBACK_DAYS = 14
DT_MIN_RELATIVE_VOLUME = 1.0       # first 5 minutes' volume at least its 14-day average
DT_TOP_N = 20                      # "stocks in play": the 20 highest relative volumes of the day
DT_MAX_POSITIONS = int(_float("DT_MAX_POSITIONS", 5))  # each entry gets this share of the account, no borrowing
DT_STOP_ATR = 0.10                 # stop-loss 10% of the ATR below the entry price
DT_MAX_CHASE_ATR = 0.10            # a breakout already this far above the range high is skipped, not chased
DT_ENTRY_END = os.environ.get("DT_ENTRY_END") or "12:00"  # New York time: no new entry after this
DT_CLOSE_BEFORE_MIN = 10           # everything is sold this many minutes before the close
DT_POLL_SECONDS = 10               # price checks while waiting for breakouts
DT_PREP_BEFORE_OPEN_MIN = 45       # a run that starts earlier than this before the open does nothing
DT_MAX_RUN_MIN = 330               # one run stops before GitHub's 6-hour limit
DT_PUBLISH_EVERY_MIN = 15          # dashboard pushed this often while a run is waiting
DT_FEED = "iex"                    # the free feed: the only one allowed for the last 15 minutes
DT_BATCH = 200                     # symbols per price request
# Two cost models, both shown. "Yours" is the same as the stock side above ($1 + 0.1% per order).
# "No-commission broker": no fee per order, 0.05% per order for the spread and slippage.
DT_LOWCOST_FEE_PER_ORDER_USD = _float("DT_LOWCOST_FEE_PER_ORDER_USD", 0.0)
DT_LOWCOST_FEE_RATE = _float("DT_LOWCOST_FEE_RATE", 0.0005)
DT_STATE_PATH = os.environ.get("DT_STATE_PATH") or "state/daytrade.json"
DT_DATA_PATH = os.environ.get("DT_DATA_PATH") or "docs/data/daytrade.json"
DT_BACKTEST_PATH = os.environ.get("DT_BACKTEST_PATH") or "docs/data/daytrade_backtest.json"
DT_TRADES_SHOWN = 300              # newest trades kept on the dashboard
DT_DAYS_WITH_PICKS = 30            # latest days whose Claude answers the dashboard lists
DT_HEADLINES_SHOWN = 40            # latest headlines on the day's stocks shown on the dashboard
# Claude's part: one call a day, right after the 9:35 scan, so it must answer within about a minute.
DT_AI_MODEL = os.environ.get("DT_AI_MODEL") or CLAUDE_MODEL
DT_AI_EFFORT = os.environ.get("DT_AI_EFFORT") or "low"   # quick answer: breakouts do not wait
DT_AI_MAX_TOKENS = 8000
DT_AI_TIMEOUT_S = 90.0             # no answer by then: the rules alone choose that day
DT_AI_NEWS_DAYS = 3                # headlines from the last 3 days
DT_AI_NEWS_PER_STOCK = 5
DT_API_BUDGET_USD = _float("DT_API_BUDGET_USD", 15.0)  # what day trading may spend on Claude in total

# --- Keeper: starts the runs at the right minute (bot/keeper.py, since 2026-12-07) --------------------
# GitHub's own timer starts this project's runs 8 to 12 hours late; a chain of waiting keeper runs does it.
KEEPER_LINK_MIN = 330                     # one keeper run hands over to the next after this long (GitHub: 6 h)
KEEPER_MIN_LIFE_FOR_HANDOVER_MIN = 30     # a run that ends sooner (a crash) queues no next one: no tight loop
KEEPER_CHECK_SECONDS = 60                 # how often it looks at the time
KEEPER_DAILY_RUN_AFTER_OPEN_MIN = 30      # the stock-picking run starts 30 minutes after the open
KEEPER_ORCH_RUN_AFTER_OPEN_MIN = 60       # the orchestrator an hour after the open (the stock run takes 4-12 min)
KEEPER_DAILY_RUN_RETRY_MIN = 45           # each once more 45 minutes later if that day's run is not saved
KEEPER_DAILY_RUN_MAX_STARTS = 2           # starts a day of each, by anyone
KEEPER_DAILY_RUN_LAST_BEFORE_CLOSE_MIN = 45  # no start in the last 45 minutes of the session
KEEPER_RECHECK_MIN = 5                    # GitHub asked again at most this often when a start is not due
KEEPER_START_MATCH_MIN = 3                # a run GitHub lists this close to an own start is that start
KEEPER_REFRESH_EVERY_MIN = 15             # live view refreshed this often while the market is open
KEEPER_REFRESH_AFTER_CLOSE_MIN = 5        # and once this long after the close

# --- Strategy orchestrator on paper account 2 (bot/orchestrator.py, since 2026-12-08) -----------------
# Claude splits account 2 among the strategies the strategy lab kept (docs/data/strategy_backtest.json).
ORCH_MODEL = os.environ.get("ORCH_MODEL") or CLAUDE_MODEL
ORCH_EFFORT = os.environ.get("ORCH_EFFORT") or "high"
ORCH_MAX_TOKENS = 16000
ORCH_API_BUDGET_USD = _float("ORCH_API_BUDGET_USD", 20.0)  # what the orchestrator may spend on Claude in total
ORCH_MAX_ASKS_PER_WEEK = 3          # Claude is asked each new week and on a change of market condition, at most this
ORCH_RECENT_CHOICES = 8             # its past splits shown to it
ORCH_HISTORY_CALENDAR_DAYS = 600    # prices fetched before the first day: every rule needs about 13 months
ORCH_DAYS_SHOWN = 60                # latest days listed on the dashboard
ORCH_STATE_PATH = os.environ.get("ORCH_STATE_PATH") or "state/orchestrator.json"
ORCH_DATA_PATH = os.environ.get("ORCH_DATA_PATH") or "docs/data/orchestrator.json"
ORCH_LAB_PATH = os.environ.get("STRATEGY_BACKTEST_PATH") or "docs/data/strategy_backtest.json"

# --- February real-money decision (bot/gate.py, bot/watchdog.py; rule written 2026-12-14) ----------------
# Decided before any result (README, "February decision"): the AI stock picker and the Nasdaq-100 trend rule
# are judged on GATE_DECISION_DAY by the same five checks. Change none of these before that day.
GATE_FIRST_DAY = "2026-12-15"           # first trading day counted for "on time"
GATE_DECISION_DAY = "2027-02-17"        # the decision, after that day's runs (last counted day)
GATE_DEADLINE_UTC = "17:00"             # a day's decision must be saved before this time (UTC): noon in New
                                        # York, after the keeper's second tries (15:45 and 16:15 UTC in winter)
GATE_STOCK_RECHECK_DAY = "2027-05-13"   # the stock picker's second judgment if both pass (6 months)
GATE_TREND_KEY = "nasdaq_trend"         # the trend-rule candidate: a strategy the orchestrator follows
GATE_MAX_GAP = 0.10                     # whole shares must buy at least 90% of every target amount
GATE_BUDGET_LOOKBACK_DAYS = 20          # latest runs averaged to project the API spend
GATE_CALENDAR_AHEAD_DAYS = 45           # market calendar read this far ahead (the real phase goes on after)
WATCHDOG_GRACE_MIN = 45                 # a day is checked (and the decision taken) this long after its deadline:
                                        # time for a run that decided just in time to push its ledger
GATE_FALLBACK_EUR_USD = 1.08            # used only if the ECB rate was never read (shown as such)
GATE_ECB_URL = ("https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A"
                "?lastNObservations=1&format=csvdata")  # official euro reference rate, US dollars per euro
REAL_MONEY_PATH = os.environ.get("REAL_MONEY_PATH") or "state/real_money.json"  # broker facts, Lucas's checks
GATE_DATA_PATH = os.environ.get("GATE_DATA_PATH") or "docs/data/gate.json"
WATCHDOG_OWNER = "lucascverissim0"      # named in every alert, so GitHub e-mails him

# --- Dashboard ------------------------------------------------------------------
HEADLINES_LIMIT = 40         # free headlines shown between decisions
MIN_DAYS_FOR_RATIOS = 5       # daily returns needed before Sharpe / Sortino / beta are shown
MIN_DAYS_FOR_ANNUAL = 20      # daily returns needed before an annualised return is shown
RISK_FREE_SERIES = "DTB3"     # 3-month US Treasury bill rate (FRED), used for Sharpe and Sortino


def check() -> None:
    """Refuse to start with settings that would break the budget or the accounting."""
    for model in (CLAUDE_MODEL, ANALYST_MODEL):
        if model not in MODEL_PRICES_PER_MTOK:
            raise SystemExit(f"No price known for model {model}; add it to MODEL_PRICES_PER_MTOK.")
    if not 0 < API_BUDGET_USD <= HARD_API_LIMIT_USD:
        raise SystemExit(f"API_BUDGET_USD must be above 0 and at most {HARD_API_LIMIT_USD}.")
    for model in (DT_AI_MODEL, ORCH_MODEL):
        if model not in MODEL_PRICES_PER_MTOK:
            raise SystemExit(f"No price known for model {model}; add it to MODEL_PRICES_PER_MTOK.")
    if not 0 <= DT_API_BUDGET_USD <= HARD_API_LIMIT_USD - API_BUDGET_USD:
        raise SystemExit("API_BUDGET_USD + DT_API_BUDGET_USD must stay within Lucas's total API credit.")
    if not 0 <= ORCH_API_BUDGET_USD <= HARD_API_LIMIT_USD - API_BUDGET_USD - DT_API_BUDGET_USD:
        raise SystemExit("API_BUDGET_USD + DT_API_BUDGET_USD + ORCH_API_BUDGET_USD must stay within Lucas's "
                         "total API credit.")
    if REAL_CAPITAL_USD <= 0:
        raise SystemExit("REAL_CAPITAL_USD must be above 0.")
