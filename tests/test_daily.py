import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from switch_cart_hunter import config, db, schedule, watcher
from switch_cart_hunter.__main__ import main
from switch_cart_hunter.runlock import RunBusy, app_is_running, run_lock

D = datetime


def test_lock_is_exclusive_across_processes(tmp_path):
    path = tmp_path / "l.lock"
    code = (
        "import sys,time\n"
        "from switch_cart_hunter.runlock import run_lock\n"
        f"with run_lock({str(path)!r}):\n print('held', flush=True); time.sleep(5)\n"
    )
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held"
        with pytest.raises(RunBusy):
            with run_lock(path):
                pass
    finally:
        child.kill()
        child.wait()
    with run_lock(path):  # released once the holder is gone
        pass


def test_next_run_and_last_scheduled():
    assert schedule.next_run(D(2026, 12, 11, 8), "09:00") == D(2026, 12, 11, 9)
    assert schedule.next_run(D(2026, 12, 11, 9), "09:00") == D(2026, 12, 12, 9)
    assert schedule.last_scheduled(D(2026, 12, 11, 8), "09:00") == D(2026, 12, 10, 9)


def test_catch_up_runs_once(synthetic_db, monkeypatch):
    now = D(2026, 12, 11, 10)
    assert schedule.should_catch_up(None, now, "09:00") is True
    assert schedule.should_catch_up(D(2026, 12, 11, 9, 30).timestamp(), now, "09:00") is False
    assert schedule.should_catch_up(D(2026, 12, 10, 8).timestamp(), now, "09:00") is True

    db.set_meta_ts("last_prices_run", D(2026, 12, 10, 8).timestamp())
    monkeypatch.setattr(schedule, "now", lambda: now)

    class TwoTicks(threading.Event):
        ticks = 0

        def wait(self, timeout=None):
            self.ticks += 1
            if self.ticks > 2:
                self.set()
            return self.is_set()

    calls = []
    schedule.start_scheduler(lambda: calls.append(1), TwoTicks()).join(5)
    assert calls == [1]


def test_run_daily_refreshes_stale_catalog(synthetic_db, monkeypatch):
    log = []
    monkeypatch.setattr(watcher, "run_catalog_scrape", lambda *a, **k: log.append("catalog"))
    monkeypatch.setattr(watcher, "run_parallel_price_watcher", lambda **k: log.append(("prices", k)))
    notify = lambda: log.append("notify") or 0

    watcher.run_daily(notify)  # no last_catalog_run yet
    assert log == ["catalog", ("prices", {"scope": "wanted", "force_refresh": True}), "notify"]

    log.clear()
    db.set_meta_ts("last_catalog_run", time.time() - 3600)
    watcher.run_daily()
    assert log == [("prices", {"scope": "wanted", "force_refresh": True})]

    log.clear()
    db.set_meta_ts("last_catalog_run", time.time() - (config.CATALOG_EVERY_DAYS + 1) * 86400)
    watcher.run_daily()
    assert log[0] == "catalog"


def test_profile_login_refuses_when_app_running(monkeypatch):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        assert app_is_running(port) is True
        monkeypatch.setenv("SWITCH_PORT", str(port))
        monkeypatch.setattr(sys, "argv", ["prog", "--profile-login"])
        monkeypatch.setattr(watcher, "profile_login_flow", lambda urls: pytest.fail("browser opened"))
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 1
    finally:
        srv.shutdown()
        srv.server_close()
    assert app_is_running(port) is False
