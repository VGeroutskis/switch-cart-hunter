import http.client
import json
import os
import socket
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from switch_cart_hunter import config, db, telegram, watcher
from switch_cart_hunter.runlock import run_lock
from switch_cart_hunter.web import queries, server
from switch_cart_hunter.web.server import CollectionHandler


@pytest.fixture
def srv(small_db, env_file):
    s = ThreadingHTTPServer(("127.0.0.1", 0), CollectionHandler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def call(srv):
    def do(method, path, body=None, headers=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        h = dict(headers or {})
        data = raw
        if body is not None:
            data = json.dumps(body)
            h.setdefault("Content-Type", "application/json")
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        payload = r.read().decode("utf-8")
        c.close()
        try:
            payload = json.loads(payload)
        except ValueError:
            pass
        return r.status, payload
    return do


def collection_rows():
    conn = db.get_db_connection()
    rows = [tuple(r) for r in conn.execute("SELECT * FROM user_collection ORDER BY game_id")]
    conn.close()
    return rows


def test_summary(call):
    st, s = call("GET", "/api/summary")
    assert st == 200
    assert (s["owned"], s["total"], s["watching"], s["below_target"], s["watchlist_cost"]) == (0, 2, 1, 1, 56.23)
    assert s["catalog_ready"] is True
    assert time.strptime(s["next_check"][:19], "%Y-%m-%dT%H:%M:%S")


def test_list_games_shape(call):
    st, games = call("GET", "/api/games")
    assert st == 200 and len(games) == 2
    keys = {"id", "title", "year", "metascore", "main_hours", "has_image", "image_url", "status", "target_price",
            "best_new", "best_used", "below_target"}
    assert all(set(g) == keys for g in games)
    g = next(g for g in games if g["id"] == 1)
    assert g["best_new"] == {"price": 56.23, "store": "Skroutz", "trend": "down"}
    assert g["best_used"] == {"price": 95, "store": "Vendora", "trend": None}
    assert (g["below_target"], g["status"], g["target_price"], g["year"]) == (True, "wanted", 60, "2019")
    other = next(g for g in games if g["id"] == 2)
    assert other["best_new"] is None and other["below_target"] is False and other["status"] == "none"


def test_game_detail(call):
    st, d = call("GET", "/api/games/1")
    assert st == 200
    assert [l["price"] for l in d["listings"]] == [56.23, 95]
    assert d["listings"][0]["store"] == "Skroutz" and d["listings"][0]["condition"] == "New"
    assert len(d["history"]) == 3 and d["lowest_ever"] == 56.23 and d["summary"] == "Περιγραφή"
    assert call("GET", "/api/games/999")[0] == 404
    assert call("GET", "/api/games/abc")[0] == 404


def test_update_target_makes_wanted(call):
    st, d = call("POST", "/api/games/2", {"target_price": 50})
    assert st == 200 and d["status"] == "wanted" and d["target_price"] == 50
    st, d = call("POST", "/api/games/2", {"target_price": None, "status": "none"})
    assert d["status"] == "none" and d["target_price"] is None
    assert [r[0] for r in collection_rows()] == [1]


def test_update_rejects_bad_input(call):
    before = collection_rows()
    for bad in ({"status": "x"}, {"target_price": "abc"}, {"target_price": -5}, {"target_price": True},
                {"target_price": float("nan")}):
        assert call("POST", "/api/games/1", bad)[0] == 400, bad
    for huge in ("1" + "0" * 30, "1" + "0" * 400):
        assert call("POST", "/api/games/1", raw='{"target_price": %s}' % huge, headers={"Content-Type": "application/json"})[0] == 400
    assert call("POST", "/api/games/1", raw="[1]", headers={"Content-Type": "application/json"})[0] == 400
    assert call("POST", "/api/games/1", raw="{oops", headers={"Content-Type": "application/json"})[0] == 400
    assert call("POST", "/api/games/999", {"status": "owned"})[0] == 404
    assert collection_rows() == before


def test_owned_target_ignored(call):
    st, d = call("POST", "/api/games/1", {"status": "owned"})
    assert st == 200 and d["status"] == "owned" and d["below_target"] is False
    s = call("GET", "/api/summary")[1]
    assert (s["owned"], s["watching"], s["below_target"], s["watchlist_cost"]) == (1, 0, 0, 0)


def test_check_conflict_returns_409(call):
    with run_lock(wait_seconds=0):
        st, body = call("POST", "/api/check", {})
    assert st == 409 and body == {"ok": False, "message": "Τρέχει ήδη έλεγχος"}


def test_check_runs_prices_then_notifies(call, monkeypatch):
    done = threading.Event()
    calls = []
    monkeypatch.setattr(watcher, "run_parallel_price_watcher", lambda **kw: calls.append(("prices", kw)))
    monkeypatch.setattr(telegram, "notify_targets_hit", lambda: (calls.append(("notify",)), done.set()))
    assert call("POST", "/api/check", {})[0] == 200
    assert done.wait(5)
    assert calls == [("prices", {"scope": "wanted", "force_refresh": False}), ("notify",)]
    st, c = call("GET", "/api/check")
    assert st == 200 and set(c) == {"running", "task", "completed", "total", "eta_seconds"}


def test_removed_routes_404(call):
    assert call("GET", "/api/ai-status")[0] == 404
    assert call("GET", "/api/history?game_id=1")[0] == 404
    assert call("POST", "/api/bulk-update", {})[0] == 404


@pytest.mark.parametrize("synthetic_db", [196], indirect=True)
def test_list_games_fast(synthetic_db):
    t = time.perf_counter()
    games = queries.list_games()
    assert len(games) == 196 and time.perf_counter() - t < 0.3


def test_foreign_host_rejected(call, monkeypatch):
    for path in ("/api/games", "/"):
        assert call("GET", path, headers={"Host": "evil.example"})[0] == 403
    assert call("GET", "/api/games", headers={"Host": "nas.local"})[0] == 403
    monkeypatch.setenv("SWITCH_ALLOWED_HOSTS", "nas.local")
    config.reload()
    assert call("GET", "/api/games", headers={"Host": "nas.local"})[0] == 200
    assert call("GET", "/api/games", headers={"Host": "nas.local:8080"})[0] == 200
    assert call("GET", "/api/games", headers={"Host": "[::1]:8080"})[0] == 200


def test_post_requires_json_and_same_origin(call, srv):
    assert call("POST", "/api/games/1", raw='{"status":"owned"}', headers={"Content-Type": "text/plain"})[0] == 415
    assert call("POST", "/api/games/1", raw='{"status":"owned"}')[0] == 415
    evil = {"Origin": "http://evil.example"}
    assert call("POST", "/api/games/1", {"status": "owned"}, headers=evil)[0] == 403
    assert call("POST", "/api/games/1", {"status": "owned"}, headers={"Origin": "null"})[0] == 403
    same = {"Origin": f"http://127.0.0.1:{srv.server_port}"}
    assert call("POST", "/api/games/1", {"status": "owned"}, headers=same)[0] == 200
    assert call("POST", "/api/games/1", {"status": "wanted"}, headers={"Content-Type": "application/json; charset=utf-8"})[0] == 200


def test_setup_required_without_env(call):
    config.ENV_PATH.unlink()
    st, body = call("GET", "/api/games")
    assert st == 503 and body == {"setup_required": True}
    assert call("GET", "/api/games/1")[0] == 503 and call("GET", "/img/1")[0] == 503
    assert call("POST", "/api/check", {})[0] == 503
    st, page = call("GET", "/")
    assert st == 200 and "Αρχική ρύθμιση" in page
    assert call("GET", "/static/app.css")[0] == 200
    assert call("POST", "/api/setup/bogus", {})[0] == 404  # past the guard, no such route


def test_first_run_starts_catalog(small_db, env_file, monkeypatch):
    conn = db.get_db_connection()
    conn.execute("DELETE FROM games")
    conn.commit()
    conn.close()
    calls = []
    monkeypatch.setattr(watcher, "run_catalog_scrape", lambda *a, **k: calls.append(1))
    server.start_first_run_catalog().join(5)
    assert calls == [1]


def test_first_run_skips_catalog_the_scheduler_just_ran(small_db, env_file, monkeypatch):
    conn = db.get_db_connection()
    conn.execute("DELETE FROM games")
    conn.commit()
    conn.close()
    db.set_meta_ts("last_catalog_run", 1_800_000_000.0)
    monkeypatch.setattr(watcher, "run_catalog_scrape", lambda *a, **k: pytest.fail("must not run twice"))
    server.start_first_run_catalog().join(5)


def test_no_catalog_with_games_or_without_env(small_db, env_file, monkeypatch):
    monkeypatch.setattr(watcher, "run_catalog_scrape", lambda *a, **k: pytest.fail("must not run"))
    assert server.start_first_run_catalog() is None  # games exist
    conn = db.get_db_connection()
    conn.execute("DELETE FROM games")
    conn.commit()
    conn.close()
    env_file.unlink()
    assert server.start_first_run_catalog() is None  # setup mode


def test_status_none_clears_target(call):
    st, d = call("POST", "/api/games/1", {"status": "none"})
    assert st == 200 and d["status"] == "none" and d["target_price"] is None
    assert collection_rows() == []


def test_body_cap_and_missing_host(srv):
    def raw(request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", srv.server_port), timeout=5) as c:
            c.sendall(request)
            return c.recv(4096)
    head = b"POST /api/games/1 HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: %s\r\n\r\n"
    assert b" 413 " in raw(head % b"70000").split(b"\r\n")[0] + b" "
    assert b" 413 " in raw(head % b"-1").split(b"\r\n")[0] + b" "
    assert b" 403 " in raw(b"GET /api/games HTTP/1.0\r\n\r\n").split(b"\r\n")[0] + b" "


def test_check_reports_catalog_during_first_run(call, monkeypatch):
    conn = db.get_db_connection()
    conn.execute("DELETE FROM games")
    conn.commit()
    conn.close()
    release = threading.Event()
    monkeypatch.setattr(watcher, "run_catalog_scrape", lambda *a, **k: release.wait(5))
    t = server.start_first_run_catalog()
    try:
        assert call("GET", "/api/check")[1]["task"] == "catalog"
    finally:
        release.set()
        t.join(5)
    assert call("GET", "/api/check")[1]["running"] is False


def test_check_running_flag_and_lock_released(call, monkeypatch):
    monkeypatch.setattr(watcher, "run_parallel_price_watcher", lambda **kw: None)
    monkeypatch.setattr(telegram, "notify_targets_hit", lambda: 0)
    for _ in range(2):
        assert call("POST", "/api/check", {})[0] == 200  # a second run needs the flock free again
        deadline = time.time() + 5
        while call("GET", "/api/check")[1]["running"] and time.time() < deadline:
            time.sleep(0.02)


def _usage(*rows):
    conn = db.get_db_connection()
    conn.executemany("INSERT INTO ai_usage (run_id, game_id, store_id, model, input_tokens, output_tokens, cost_usd) VALUES (?, ?, 1, 'm', 1, 1, ?)", rows)
    conn.commit()
    conn.close()


def test_summary_ai_costs(call, small_db):
    _usage((1, 1, 0.01), (2, 1, 0.002), (2, 1, 0.003))
    db.set_meta_ts("last_prices_run_id", 2)
    s = call("GET", "/api/summary")[1]
    assert s["ai_cost_last_run_usd"] == pytest.approx(0.005)
    assert s["ai_cost_month_usd"] == pytest.approx(0.015)


def test_summary_ai_cost_zero_for_cached_run(call, small_db):
    _usage((1, 1, 0.01))
    db.set_meta_ts("last_prices_run_id", 3)
    s = call("GET", "/api/summary")[1]
    assert s["ai_cost_last_run_usd"] == 0.0
    assert call("GET", "/api/summary")[1]["ai_cost_month_usd"] == pytest.approx(0.01)


def test_summary_ai_cost_none_without_data(call, small_db):
    s = call("GET", "/api/summary")[1]
    assert s["ai_cost_last_run_usd"] is None and s["ai_cost_month_usd"] is None


def test_game_detail_ai_costs(call, small_db):
    _usage((1, 1, 0.01), (2, 1, 0.002), (2, 1, 0.003))
    d = call("GET", "/api/games/1")[1]
    assert d["ai_cost_last_usd"] == pytest.approx(0.005) and d["ai_cost_total_usd"] == pytest.approx(0.015)
    d2 = call("GET", "/api/games/2")[1]
    assert d2["ai_cost_last_usd"] is None and d2["ai_cost_total_usd"] is None


def test_ai_month_boundary_uses_the_firsts_own_offset(call, small_db, monkeypatch):
    from datetime import datetime
    old = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Athens"
    time.tzset()
    try:
        # now is after the March DST change (UTC+3); March 1st was still UTC+2, so the month starts 2027-02-28 22:00 UTC
        monkeypatch.setattr(queries, "_now", lambda: datetime(2027, 3, 30, 12, 0).astimezone())
        conn = db.get_db_connection()
        for ts, cost in (("2027-02-28 22:30:00", 0.5), ("2027-02-28 21:30:00", 7)):
            conn.execute("INSERT INTO ai_usage (run_id, game_id, store_id, model, input_tokens, output_tokens, cost_usd, created_at) VALUES (1, 1, 1, 'm', 1, 1, ?, ?)", (cost, ts))
        conn.commit()
        conn.close()
        assert call("GET", "/api/summary")[1]["ai_cost_month_usd"] == pytest.approx(0.5)
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def test_ai_month_boundary_is_local_midnight(call, small_db, monkeypatch):
    from datetime import datetime
    old = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Athens"
    time.tzset()
    try:
        monkeypatch.setattr(queries, "_now", lambda: datetime(2027, 1, 1, 0, 30).astimezone())
        conn = db.get_db_connection()
        for ts, cost in (("2026-12-31 22:45:00", 0.5), ("2026-12-31 21:30:00", 7)):
            conn.execute("INSERT INTO ai_usage (run_id, game_id, store_id, model, input_tokens, output_tokens, cost_usd, created_at) VALUES (1, 1, 1, 'm', 1, 1, ?, ?)", (cost, ts))
        conn.commit()
        conn.close()
        assert call("GET", "/api/summary")[1]["ai_cost_month_usd"] == pytest.approx(0.5)
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()
