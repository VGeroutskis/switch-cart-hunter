import pytest

from switch_cart_hunter import watcher
from switch_cart_hunter.ai import providers
from switch_cart_hunter.db import get_db_connection
from switch_cart_hunter.stores.search import choose_best, inspection_from
from switch_cart_hunter.stores.extract import Candidate

MODEL = "openai:gpt-6-luna"


@pytest.mark.parametrize("msg,expected", [
    ("IncompleteToolCall: Model token limit (2000) exceeded", True),
    ("hit the token limit", True),
    ("max_tokens reached", True),
    ("finish_reason='length'", True),
    ('finish_reason="length"', True),
    ("503 high demand", False),
    ("Connection error", False),
])
def test_is_truncation(msg, expected):
    assert providers.is_truncation(RuntimeError(msg)) is expected


def test_truncation_does_not_cool_down(monkeypatch):
    class Agent:
        calls = 0

        async def run(self, prompt, model_settings=None):
            Agent.calls += 1
            if Agent.calls == 1:
                raise RuntimeError("IncompleteToolCall: Model token limit (2000) exceeded")
            return type("R", (), {"output": "ok"})()

    agent = Agent()
    monkeypatch.setattr(providers, "_AI_AGENTS", {("listing", MODEL): agent})
    monkeypatch.setattr(providers, "_AI_PROVIDER_COOLDOWN", {})
    monkeypatch.setattr(providers, "_AI_PROVIDER_HEALTH", {})
    monkeypatch.setattr(providers, "ai_model_chain", lambda: [MODEL])
    monkeypatch.setattr(providers, "_provider_configured", lambda m: True)
    monkeypatch.setattr(providers, "_wait_for_provider_slot", lambda p: None)
    with pytest.raises(RuntimeError):
        providers._run_ai_agent_sync(agent, "{}")
    assert not providers._AI_PROVIDER_COOLDOWN
    assert providers._run_ai_agent_sync(agent, "{}") == "ok"


def test_no_keyed_model_disables_ai(monkeypatch):
    for name in providers._AI_PROVIDER_KEYS.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FREELLMAPI_BASE_URL", "http://localhost:3001/v1")  # a base URL alone is not a key
    monkeypatch.delenv("SWITCH_AI_ENABLED", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_FAKEKEY0123456789")
    monkeypatch.setitem(providers.AI_RUNTIME, "model", MODEL)
    monkeypatch.setitem(providers.AI_RUNTIME, "enabled", True)
    assert providers.ai_is_enabled() is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-FAKEKEY0123456789")
    assert providers.ai_is_enabled() is True


def test_ai_failure_keeps_last_price(synthetic_db):
    # Route: the browser-driven search_store cannot run here, so drive choose_best with an AI failure
    # (analyze_listing_with_ai -> (None, None, None) -> inspection_from) and save its status like the scan does.
    conn = get_db_connection()
    store = dict(conn.execute("SELECT * FROM stores LIMIT 1").fetchone())
    game = dict(conn.execute("SELECT * FROM games LIMIT 1").fetchone())
    conn.close()
    found = {"title": "Game", "price": 42.0, "url": "https://s/x"}
    watcher.save_store_result(game, store, found, "found")
    best, status = choose_best([Candidate("Game", "https://s/x", None, 1.0)], lambda c: inspection_from(True, None, None, None))
    assert (best, status) == (None, "error")
    watcher.save_store_result(game, store, None, status)
    conn = get_db_connection()
    row = conn.execute("SELECT last_status, price_eur FROM store_listings WHERE game_id=? AND store_id=?", (game["id"], store["id"])).fetchone()
    conn.close()
    assert (row["last_status"], row["price_eur"]) == ("error", 42.0)
