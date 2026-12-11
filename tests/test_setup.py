import hashlib
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from switch_cart_hunter import config, db, setup_wizard
from switch_cart_hunter.web import server
from switch_cart_hunter.web.server import CollectionHandler

_REAL_URLOPEN = urllib.request.urlopen  # the tests patch urlopen for the server; the client must keep the real one
TOKEN = "123456789:AAFakeTokenForTests_xyz"
GROQ_KEY = "gsk_FAKEKEY0123456789"


@pytest.fixture
def bg_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "start_background", lambda: calls.append(1))  # no scheduler or catalog download in tests
    return calls


@pytest.fixture
def base_url(monkeypatch, data_dir, bg_calls):
    # save() loads .env into os.environ: keep that out of the real environment
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items() if k not in setup_wizard.ALLOWED_KEYS})
    db.init_db()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), CollectionHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def call(base, path, payload=None):
    req = urllib.request.Request(
        base + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with _REAL_URLOPEN(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_state_needed(base_url):
    status, body = call(base_url, "/api/setup/state")
    data = json.loads(body)
    assert status == 200 and data["needed"] is True
    assert data["defaults"]["SWITCH_DAILY_AT"] == "09:00"
    assert data["defaults"]["SWITCH_AI_MODELS"] == config.DEFAULT_AI_MODELS
    assert data["fallback_models"] == setup_wizard.FALLBACK_MODELS and data["fallback_models"]["anthropic"].startswith("anthropic:")


@pytest.mark.parametrize("payload", [
    {"SWITCH_PORT": "99999"},
    {"SWITCH_DAILY_AT": "9am"},
    {"FOO": "x"},
    {"TELEGRAM_BOT_TOKEN": "a\nB=c"},
    {"TELEGRAM_BOT_TOKEN": "abcdefgh\0"},
    {"SWITCH_PORT=1": "x"},
    {"TELEGRAM_BOT_TOKEN": "a\rB"},
    {"TZ": "Not/AZone"},
    {"FREELLMAPI_BASE_URL": "ftp://x"},
    {"SWITCH_AI_MODELS": "groq:x\nSWITCH_PORT=1"},
])
def test_validate_rejects(payload):
    with pytest.raises(ValueError):
        setup_wizard.validate(payload)


def test_validate_accepts_and_drops_empty():
    out = setup_wizard.validate({
        "SWITCH_PORT": "8081", "SWITCH_DAILY_AT": "07:30", "TZ": "Europe/Athens",
        "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "-100123", "GROQ_API_KEY": "  ",
        "FREELLMAPI_BASE_URL": "http://localhost:3001/v1", "SWITCH_AI_MODELS": "groq:openai/gpt-oss-120b, google:gemini-3.8-flash",
    })
    assert "GROQ_API_KEY" not in out and out["SWITCH_PORT"] == "8081"
    assert out["SWITCH_AI_MODELS"] == "groq:openai/gpt-oss-120b,google:gemini-3.8-flash"


def test_write_env_refuses_existing(data_dir):
    setup_wizard.write_env({"SWITCH_PORT": "8081"})
    before = config.ENV_PATH.read_bytes()
    with pytest.raises(FileExistsError):
        setup_wizard.write_env({"SWITCH_PORT": "9999"})
    assert config.ENV_PATH.read_bytes() == before
    assert [p.name for p in data_dir.iterdir() if p.name.startswith(".env")] == [".env"]  # no temp left behind


def test_save_writes_env_0600_and_reloads(base_url):
    assert call(base_url, "/api/games")[0] == 503
    status, body = call(base_url, "/api/setup/save", {
        "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "424242", "GROQ_API_KEY": GROQ_KEY, "SWITCH_DAILY_AT": "08:15",
    })
    assert (status, json.loads(body)) == (200, {"ok": True})
    assert config.ENV_PATH.stat().st_mode & 0o777 == 0o600
    text = config.ENV_PATH.read_text()
    assert "SWITCH_AI_ENABLED=1" in text and f"GROQ_API_KEY={GROQ_KEY}" in text and "SWITCH_DAILY_AT=08:15" in text
    assert config.TELEGRAM_CHAT_ID == "424242" and config.DAILY_AT == "08:15"
    assert call(base_url, "/api/games")[0] == 200


def test_save_without_ai_disables_ai(base_url):
    assert call(base_url, "/api/setup/save", {"TELEGRAM_BOT_TOKEN": "", "SWITCH_DAILY_AT": "09:00"})[0] == 200
    assert "SWITCH_AI_ENABLED=0" in config.ENV_PATH.read_text()


def test_save_bad_input_is_400_and_writes_nothing(base_url):
    status, body = call(base_url, "/api/setup/save", {"SWITCH_PORT": "99999"})
    assert status == 400 and json.loads(body)["ok"] is False
    assert not config.ENV_PATH.exists()


def test_setup_disabled_after_env_exists(base_url):
    assert call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY})[0] == 200
    digest = hashlib.sha256(config.ENV_PATH.read_bytes()).hexdigest()
    assert call(base_url, "/api/setup/state")[0] == 404
    for path, payload in (("/api/setup/save", {"GROQ_API_KEY": "other_key_value_123"}), ("/api/setup/ai/test", {"provider": "groq", "key": GROQ_KEY}),
                          ("/api/setup/telegram/test", {"token": TOKEN, "chat_id": "1"}), ("/api/setup/telegram/chat-id", {"token": TOKEN})):
        assert call(base_url, path, payload)[0] == 404
    assert hashlib.sha256(config.ENV_PATH.read_bytes()).hexdigest() == digest


def test_secrets_not_echoed(base_url, monkeypatch):
    def boom(req, timeout=None):
        raise urllib.error.URLError(f"unreachable {req.full_url} {req.headers}")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    bodies = [
        call(base_url, "/api/setup/state")[1],
        call(base_url, "/api/setup/telegram/chat-id", {"token": TOKEN})[1],
        call(base_url, "/api/setup/telegram/test", {"token": TOKEN, "chat_id": "1"})[1],
        call(base_url, "/api/setup/ai/test", {"provider": "groq", "key": GROQ_KEY})[1],
        call(base_url, "/api/setup/ai/test", {"provider": "google", "key": GROQ_KEY})[1],
        call(base_url, "/api/setup/ai/test", {"provider": "freellmapi", "key": GROQ_KEY, "base_url": "http://localhost:3001/v1"})[1],
        call(base_url, "/api/setup/save", {"TELEGRAM_BOT_TOKEN": TOKEN + "\n"})[1],
        call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY, "TELEGRAM_BOT_TOKEN": TOKEN})[1],
    ]
    for b in bodies:
        assert TOKEN not in b and GROQ_KEY not in b


def test_ai_test_reports_ok_and_provider_error(monkeypatch):
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"{}"

    seen = {}

    def fake_ok(req, timeout=None):
        seen["url"], seen["auth"] = req.full_url, req.get_header("Authorization")
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_ok)
    assert setup_wizard.test_ai_key("groq", GROQ_KEY) == (True, "OK")
    assert seen["url"].startswith("https://api.groq.com/") and seen["auth"] == f"Bearer {GROQ_KEY}"

    def fake_401(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, __import__("io").BytesIO(
            json.dumps({"error": {"message": f"Invalid API Key {GROQ_KEY}"}}).encode()))

    monkeypatch.setattr(urllib.request, "urlopen", fake_401)
    ok, msg = setup_wizard.test_ai_key("groq", GROQ_KEY)
    assert not ok and "Invalid API Key" in msg and GROQ_KEY not in msg
    assert setup_wizard.test_ai_key("nope", GROQ_KEY)[0] is False


def test_wizard_page_smoke(base_url):
    sync_api = pytest.importorskip("playwright.sync_api")  # playwright is a runtime dependency; only Chromium can be missing
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except Exception as exc:
            if os.environ.get("SWITCH_REQUIRE_BROWSER"):  # CI: a missing browser is a failure, not a silent skip
                raise
            pytest.skip(f"Chromium δεν ξεκινά: {type(exc).__name__}")
        page = browser.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base_url + "/")
        page.wait_for_selector("#indicator")
        for step in range(1, 7):
            assert f"Βήμα {step} από 6" in page.inner_text("#indicator")
            if step < 6:
                page.click("#next")
        assert page.is_visible("#ai-warning")
        page.click("#back"), page.click("#back"), page.click("#back")  # back to step 3 (AI)
        assert page.is_visible("#key-openai") and not page.is_visible("#key-groq")
        page.click("summary:has-text('Προαιρετικοί πάροχοι')")
        assert page.is_visible("#key-groq")
        page.fill("#key-groq", GROQ_KEY)  # keyed fallback provider alone: chain becomes groq, AI works
        assert not page.is_visible("#ai-warning-step")
        page.fill("#key-groq", "")
        page.fill("#key-openai", GROQ_KEY)
        assert page.get_attribute("#key-openai", "type") == "password"
        page.click("#next"), page.click("#next"), page.click("#next")
        summary = page.inner_text("#summary")
        assert "••••" + GROQ_KEY[-4:] in summary and GROQ_KEY not in summary
        assert not page.is_visible("#ai-warning")
        assert errors == []
        browser.close()


def test_equals_in_values_round_trips(base_url):
    url, secret = "https://x/v1?a=b&c=d", "abcdEFGH12345678=="
    assert call(base_url, "/api/setup/save", {"FREELLMAPI_BASE_URL": url, "GROQ_API_KEY": secret})[0] == 200
    for k in ("FREELLMAPI_BASE_URL", "GROQ_API_KEY"):
        os.environ.pop(k, None)  # the patched per-test environ
    assert config.load_env()
    config.reload()
    assert os.environ["FREELLMAPI_BASE_URL"] == url and os.environ["GROQ_API_KEY"] == secret


def test_background_started_once(base_url, bg_calls):
    assert call(base_url, "/api/setup/save", {"SWITCH_PORT": "99999"})[0] == 400
    assert bg_calls == []
    assert call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY})[0] == 200
    assert bg_calls == [1]
    assert call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY})[0] == 404
    assert bg_calls == [1]


def test_save_failures_are_fixed_500s(base_url, monkeypatch):
    real_write = setup_wizard.write_env
    monkeypatch.setattr(setup_wizard, "write_env", lambda v: (_ for _ in ()).throw(PermissionError(str(config.ENV_PATH))))
    status, body = call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY})
    assert status == 500 and str(config.DATA_DIR) not in body and GROQ_KEY not in body
    monkeypatch.setattr(setup_wizard, "write_env", real_write)
    monkeypatch.setattr(server.providers, "load_ai_runtime_settings", lambda: 1 / 0)
    status, body = call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY})
    assert status == 500 and "επανεκκίνηση" in body and "ZeroDivision" not in body


def test_ai_key_error_names_provider_key_env():
    ok, msg = setup_wizard.test_ai_key("google", "bad key")
    assert not ok and "GOOGLE_API_KEY" in msg


def test_save_chain_luna_with_openai_key(base_url):
    assert call(base_url, "/api/setup/save", {"OPENAI_API_KEY": "sk-FAKEKEY0123456789", "GROQ_API_KEY": GROQ_KEY})[0] == 200
    assert "SWITCH_AI_MODELS=openai:gpt-6-luna" in config.ENV_PATH.read_text()


def test_save_chain_falls_back_to_keyed_provider(base_url):
    assert call(base_url, "/api/setup/save", {"GROQ_API_KEY": GROQ_KEY, "SWITCH_AI_MODELS": config.DEFAULT_AI_MODELS})[0] == 200
    assert "SWITCH_AI_MODELS=groq:" in config.ENV_PATH.read_text()


def test_save_chain_anthropic_only(base_url):
    assert call(base_url, "/api/setup/save", {"ANTHROPIC_API_KEY": "FAKEANTHROPICKEY0123456789"})[0] == 200
    assert "SWITCH_AI_MODELS=anthropic:claude-haiku-5-5" in config.ENV_PATH.read_text()
