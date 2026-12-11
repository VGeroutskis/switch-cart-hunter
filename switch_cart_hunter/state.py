import threading
import time
from datetime import datetime, timezone

from switch_cart_hunter.config import DEFAULT_AUTO_CATALOG, DEFAULT_AUTO_WATCH, DEFAULT_CACHE_TTL_SECONDS

DB_LOCK = threading.Lock()
CATALOG_LOCK = threading.Lock()
PRICES_LOCK = threading.Lock()
PROFILE_LOCK = threading.Lock()  # one worker thread at a time in the persistent browser profile
STATE_LOCK = threading.Lock()
# Run-local circuit breaker: do not retry a marketplace for other games after an access wall.
_RUN_BLOCKED_STORES = set()
_RUN_BLOCKED_STORES_LOCK = threading.RLock()

RUNTIME_STATE = {
    "catalog_running": False,
    "prices_running": False,
    "auto_watch_enabled": DEFAULT_AUTO_WATCH,
    "auto_catalog_enabled": DEFAULT_AUTO_CATALOG,
    "cache_ttl_seconds": DEFAULT_CACHE_TTL_SECONDS,
    "active_task": "",
    "progress_completed": 0,
    "progress_total": 0,
    "progress_started_at": None,
    "last_catalog_run": None,
    "last_prices_run": None,
    "next_catalog_run": None,
    "next_prices_run": None,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_str() -> str:
    return utc_now().strftime("%Y-%m-%d %H:%M:%S")


def begin_progress(label: str, total: int):
    with STATE_LOCK:
        RUNTIME_STATE["active_task"] = label
        RUNTIME_STATE["progress_completed"] = 0
        RUNTIME_STATE["progress_total"] = max(0, total)
        RUNTIME_STATE["progress_started_at"] = time.time()


def step_progress(label: str | None = None):
    with STATE_LOCK:
        if label:
            RUNTIME_STATE["active_task"] = label
        RUNTIME_STATE["progress_completed"] += 1


def end_progress():
    with STATE_LOCK:
        RUNTIME_STATE["active_task"] = ""
        RUNTIME_STATE["progress_completed"] = 0
        RUNTIME_STATE["progress_total"] = 0
        RUNTIME_STATE["progress_started_at"] = None


def format_duration(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}ώ {m:02d}λ {s:02d}δ"
    if m > 0:
        return f"{m}λ {s:02d}δ"
    return f"{s}δ"
