import threading
from datetime import datetime, timedelta
from typing import Callable

from switch_cart_hunter import config, db

TICK_SECONDS = 30


def now() -> datetime:
    return datetime.now()


def _at(day: datetime, daily_at: str) -> datetime:
    h, m = daily_at.split(":")
    return day.replace(hour=int(h), minute=int(m), second=0, microsecond=0)


def next_run(now: datetime, daily_at: str) -> datetime:
    t = _at(now, daily_at)
    return t if t > now else t + timedelta(days=1)


def last_scheduled(now: datetime, daily_at: str) -> datetime:
    t = _at(now, daily_at)
    return t if t <= now else t - timedelta(days=1)


def should_catch_up(last_run_ts: float | None, now: datetime, daily_at: str) -> bool:
    return not last_run_ts or last_run_ts < last_scheduled(now, daily_at).timestamp()


def start_scheduler(run: Callable[[], None], stop: threading.Event) -> threading.Thread:
    def safe_run():
        try:
            run()
        except Exception as exc:  # the thread must survive a failed run
            print(f"[Scheduler] Ο ημερήσιος έλεγχος απέτυχε: {type(exc).__name__}: {exc}")

    def loop():
        if should_catch_up(db.get_meta_ts("last_prices_run"), now(), config.DAILY_AT):
            safe_run()
        due = next_run(now(), config.DAILY_AT)
        while not stop.wait(TICK_SECONDS):
            if now() >= due:
                safe_run()
                due = next_run(now(), config.DAILY_AT)

    t = threading.Thread(target=loop, name="daily-scheduler", daemon=True)
    t.start()
    return t
