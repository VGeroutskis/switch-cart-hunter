import threading
from unittest.mock import patch

import pytest
from pydantic_ai.usage import RunUsage

from switch_cart_hunter import db, watcher
from switch_cart_hunter.ai import providers, usage

LUNA = "openai:gpt-6-luna"


def _rows():
    conn = db.get_db_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM ai_usage ORDER BY id")]
    conn.close()
    return rows


def test_cost_for_luna():
    assert usage.cost_usd(LUNA, RunUsage(input_tokens=1000, output_tokens=500)) == pytest.approx(0.00035)


def test_unknown_model_records_tokens_without_cost(synthetic_db):
    with usage.scan_context(7, 1, 1):
        usage.record("openai:nope-xyz", RunUsage(input_tokens=10, output_tokens=5))
    (row,) = _rows()
    assert (row["input_tokens"], row["output_tokens"], row["cost_usd"], row["run_id"]) == (10, 5, None, 7)


def test_record_without_context_writes_nothing(synthetic_db):
    usage.record(LUNA, RunUsage(input_tokens=10, output_tokens=5))
    assert _rows() == []


def test_context_restores_previous(synthetic_db):
    with usage.scan_context(1, 1, 1):
        with usage.scan_context(2, 2, 2):
            pass
        usage.record(LUNA, RunUsage(input_tokens=1, output_tokens=1))
    usage.record(LUNA, RunUsage(input_tokens=1, output_tokens=1))
    assert [r["run_id"] for r in _rows()] == [1]


def test_context_is_per_thread(synthetic_db):
    barrier = threading.Barrier(2, timeout=5)

    def work(n):
        with usage.scan_context(n, n, n):
            barrier.wait()  # both contexts are active at once: a shared context would mix them up
            usage.record(LUNA, RunUsage(input_tokens=n, output_tokens=n))

    threads = [threading.Thread(target=work, args=(n,)) for n in (1, 2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted((r["run_id"], r["game_id"], r["input_tokens"]) for r in _rows()) == [(1, 1, 1), (2, 2, 2)]


def test_record_never_raises(synthetic_db):
    def boom(*a, **k):
        raise RuntimeError("db down")

    with patch.object(db, "get_db_connection", boom), usage.scan_context(1, 1, 1):
        assert usage.record(LUNA, RunUsage(input_tokens=1, output_tokens=1)) is None
    assert _rows() == []


def _stub_chain(monkeypatch, agent):
    monkeypatch.setattr(providers, "_AI_AGENTS", {("listing", LUNA): agent})
    monkeypatch.setattr(providers, "_AI_PROVIDER_COOLDOWN", {})
    monkeypatch.setattr(providers, "_AI_PROVIDER_HEALTH", {})
    monkeypatch.setattr(providers, "ai_model_chain", lambda: [LUNA])
    monkeypatch.setattr(providers, "_provider_configured", lambda m: True)
    monkeypatch.setattr(providers, "_wait_for_provider_slot", lambda p: None)


def test_run_without_usage_still_returns_output(synthetic_db, monkeypatch):
    class Agent:
        async def run(self, prompt, model_settings=None):
            return type("R", (), {"output": "ok"})()

    agent = Agent()
    _stub_chain(monkeypatch, agent)
    with usage.scan_context(3, 1, 1):
        assert providers._run_ai_agent_sync(agent, "{}") == "ok"
    assert _rows() == []


def test_scan_tasks_wires_context(synthetic_db, monkeypatch):
    class Ctx:
        def close(self):
            pass

    def fake_search(page, name, cond, title):
        usage.record(LUNA, RunUsage(input_tokens=10, output_tokens=5))
        return None, "not_found"

    conn = db.get_db_connection()
    game = dict(conn.execute("SELECT * FROM games LIMIT 1").fetchone())
    store = dict(conn.execute("SELECT * FROM stores LIMIT 1").fetchone())
    conn.close()
    monkeypatch.setattr(watcher, "_open_profile", lambda p, v, d=None: (Ctx(), object()))
    monkeypatch.setattr(watcher.search, "search_store", fake_search)
    watcher._scan_tasks(None, "unused", [(game, store)], False, 42)
    (row,) = _rows()
    assert (row["run_id"], row["game_id"], row["store_id"]) == (42, game["id"], store["id"])


def test_provider_records_after_success(synthetic_db, monkeypatch):
    class Agent:
        async def run(self, prompt, model_settings=None):
            return type("R", (), {"output": "ok", "usage": RunUsage(input_tokens=100, output_tokens=50)})()

    agent = Agent()
    monkeypatch.setattr(providers, "_AI_AGENTS", {("listing", LUNA): agent})
    monkeypatch.setattr(providers, "_AI_PROVIDER_COOLDOWN", {})
    monkeypatch.setattr(providers, "_AI_PROVIDER_HEALTH", {})
    monkeypatch.setattr(providers, "ai_model_chain", lambda: [LUNA])
    monkeypatch.setattr(providers, "_provider_configured", lambda m: True)
    monkeypatch.setattr(providers, "_wait_for_provider_slot", lambda p: None)
    with usage.scan_context(3, 1, 1):
        assert providers._run_ai_agent_sync(agent, "{}") == "ok"
    (row,) = _rows()
    assert (row["model"], row["run_id"], row["input_tokens"], row["output_tokens"]) == (LUNA, 3, 100, 50)


def test_empty_watchlist_run_sets_run_id(synthetic_db):
    watcher.run_parallel_price_watcher(game_ids=[999999])
    assert db.get_meta_ts("last_prices_run_id") > 0


def test_cached_only_run_sets_run_id(synthetic_db, monkeypatch):
    conn = db.get_db_connection()
    game = dict(conn.execute("SELECT * FROM games LIMIT 1").fetchone())
    store = dict(conn.execute("SELECT * FROM stores LIMIT 1").fetchone())
    conn.close()
    key = (game["id"], store["id"], store["condition_type"])
    monkeypatch.setattr(db, "get_cached_pairs", lambda pairs, ttl: {key})
    watcher.execute_pair_tasks([(game, store)])
    assert db.get_meta_ts("last_prices_run_id") > 0
    assert _rows() == []
