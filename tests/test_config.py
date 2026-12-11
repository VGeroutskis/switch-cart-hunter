import time
import pytest

from switch_cart_hunter import config, db
from switch_cart_hunter.ai import providers


def test_data_dir_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("SWITCH_DATA_DIR", str(tmp_path))
    config.reload()
    assert config.DB_PATH == tmp_path / "switch.db"
    assert config.PROFILE_DIR == tmp_path / "profile"
    assert config.ENV_PATH == tmp_path / ".env"
    assert config.LOCK_PATH == tmp_path / ".run.lock"


def test_data_dir_created_if_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("SWITCH_DATA_DIR", str(tmp_path / "a" / "b"))
    config.reload()
    assert (tmp_path / "a" / "b").is_dir()


def test_load_env_does_not_override_os(tmp_path, monkeypatch):
    monkeypatch.setenv("SWITCH_DATA_DIR", str(tmp_path))
    (tmp_path / ".env").write_text("SWITCH_PORT=9000\nSWITCH_WORKERS=3 # c\nexport TELEGRAM_CHAT_ID='42'\n", encoding="utf-8")
    monkeypatch.setenv("SWITCH_PORT", "7000")
    monkeypatch.delenv("SWITCH_WORKERS", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    config.reload()
    assert config.load_env() is True
    config.reload()
    assert config.PORT == 7000
    assert config.WORKERS == 3
    assert config.TELEGRAM_CHAT_ID == "42"


def test_load_env_missing_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SWITCH_DATA_DIR", str(tmp_path))
    config.reload()
    assert config.load_env() is False


def test_env_int_bounds(monkeypatch):
    monkeypatch.delenv("X_INT", raising=False)
    assert config.env_int("X_INT", 10, 1, 12) == 10
    monkeypatch.setenv("X_INT", "99")
    assert config.env_int("X_INT", 10, 1, 12) == 12
    monkeypatch.setenv("X_INT", "0")
    assert config.env_int("X_INT", 10, 1, 12) == 1
    monkeypatch.setenv("X_INT", "abc")
    assert config.env_int("X_INT", 10, 1, 12) == 10
    monkeypatch.setenv("X_INT", "5")
    assert config.env_int("X_INT", 10, 1, 12) == 5


@pytest.mark.parametrize("value,expected", [
    ("07:30", "07:30"), ("9:05", "09:05"), ("23:59", "23:59"), ("00:00", "00:00"),
    ("24:00", "09:00"), ("12:60", "09:00"), ("abc", "09:00"), ("", "09:00"), (None, "09:00"),
])
def test_parse_daily_at(value, expected):
    assert config.parse_daily_at(value) == expected


def test_allowed_hosts(monkeypatch):
    monkeypatch.setenv("SWITCH_ALLOWED_HOSTS", "NAS.local, foo")
    config.reload()
    assert config.ALLOWED_HOSTS == frozenset({"localhost", "127.0.0.1", "[::1]", "nas.local", "foo"})
    monkeypatch.delenv("SWITCH_ALLOWED_HOSTS")
    config.reload()
    assert config.ALLOWED_HOSTS == frozenset({"localhost", "127.0.0.1", "[::1]"})


def test_defaults(monkeypatch):
    for name in ("SWITCH_HOST", "SWITCH_PORT", "SWITCH_WORKERS", "SWITCH_CACHE_TTL_SECONDS", "SWITCH_DAILY_AT",
                 "SWITCH_CATALOG_EVERY_DAYS", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)
    config.reload()
    assert (config.HOST, config.PORT, config.WORKERS, config.CACHE_TTL_SECONDS) == ("127.0.0.1", 8080, 10, 3600)
    assert (config.DAILY_AT, config.CATALOG_EVERY_DAYS) == ("09:00", 7)
    assert (config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID) == ("", "")


def test_ai_settings_from_env_only(synthetic_db, monkeypatch):
    monkeypatch.setenv("SWITCH_AI_MODELS", "google:m1,freellmapi:fusion")
    monkeypatch.setenv("SWITCH_AI_ENABLED", "0")
    monkeypatch.setitem(providers.AI_RUNTIME, "enabled", True)  # restored after the test
    monkeypatch.setitem(providers.AI_RUNTIME, "model", "")
    config.reload()
    providers.load_ai_runtime_settings()
    assert providers.AI_RUNTIME["model"] == "google:m1,freellmapi:auto"
    assert providers.AI_RUNTIME["enabled"] is False
    monkeypatch.setenv("SWITCH_AI_ENABLED", "1")
    providers.load_ai_runtime_settings()
    assert providers.AI_RUNTIME["enabled"] is True


def test_init_db_drops_ai_runtime_settings(synthetic_db):
    conn = db.get_db_connection()
    conn.execute("CREATE TABLE ai_runtime_settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()
    conn.close()
    db.init_db()
    conn = db.get_db_connection()
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='ai_runtime_settings'").fetchone() is None
    conn.close()


def test_init_db_creates_empty_db(tmp_path):
    db.init_db()
    assert config.DB_PATH == tmp_path / "switch.db"
    conn = db.get_db_connection()
    assert conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0] == 10
    assert conn.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 0
    conn.close()


@pytest.mark.parametrize("synthetic_db", [196], indirect=True)
def test_synthetic_db_n_games(synthetic_db):
    conn = db.get_db_connection()
    assert conn.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 196
    assert conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0] == 10
    conn.close()


def test_tz_from_env_file_applies_after_reload(data_dir):
    import os
    old = os.environ.pop("TZ", None)
    try:
        config.ENV_PATH.write_text("TZ=UTC\n")
        assert config.load_env()
        config.reload()
        assert time.tzname == ("UTC", "UTC")
    finally:
        os.environ.pop("TZ", None)
        if old is not None:
            os.environ["TZ"] = old
        time.tzset()


def test_output_token_cap(monkeypatch):
    for raw, expected in ((None, 2000), ("4000", 4000), ("9000", 4000), ("100", 350)):
        if raw is None:
            monkeypatch.delenv("SWITCH_AI_MAX_OUTPUT_TOKENS", raising=False)
        else:
            monkeypatch.setenv("SWITCH_AI_MAX_OUTPUT_TOKENS", raw)
        config.reload()
        assert config.AI_MAX_OUTPUT_TOKENS == expected


def test_default_chain_is_luna(monkeypatch):
    monkeypatch.delenv("SWITCH_AI_MODELS", raising=False)
    config.reload()
    assert config.DEFAULT_AI_MODELS == "openai:gpt-6-luna"
