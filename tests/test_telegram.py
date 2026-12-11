import io
import json
import sys
import urllib.error

import pytest

from switch_cart_hunter import config, db, telegram, watcher
from switch_cart_hunter.__main__ import main

TOKEN = "123456:SECRET-token_xyz"


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "42")


class Sender:
    def __init__(self, ok=True):
        self.ok, self.sent = ok, []

    def __call__(self, text):
        self.sent.append(text)
        return self.ok, "" if self.ok else "boom"


def setup_row(game_id=1, status="wanted", target=40.0, store="Vinted", price=37.0, url="https://x/a", found="found"):
    conn = db.get_db_connection()
    conn.execute(
        "INSERT OR REPLACE INTO user_collection (game_id, status, target_price) VALUES (?, ?, ?)", (game_id, status, target)
    )
    sid, cond = conn.execute("SELECT id, condition_type FROM stores WHERE name = ?", (store,)).fetchone()
    conn.execute(
        "INSERT OR REPLACE INTO store_listings (game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status) "
        "VALUES (?, ?, ?, 't', ?, ?, ?)",
        (game_id, sid, cond, price, url, found),
    )
    conn.commit()
    conn.close()


def recorded():
    conn = db.get_db_connection()
    rows = [tuple(r) for r in conn.execute("SELECT game_id, price_eur, listing_url FROM telegram_notifications ORDER BY id")]
    conn.close()
    return rows


def test_hit_below_target_sends_one_message_per_game(synthetic_db):
    setup_row(1, price=37.84)
    setup_row(1, store="Skroutz", price=39.9, url="https://x/b")
    setup_row(2, price=30.0, url="https://x/c")
    send = Sender()
    assert telegram.notify_targets_hit(send) == 2
    assert len(send.sent) == 2
    both = next(m for m in send.sent if "Game 0" in m)
    assert both.index("37,84 €") < both.index("39,90 €") and "στόχος 40,00 €" in both
    assert "μεταχειρισμένο" in both and "καινούργιο" in both and 'href="https://x/a"' in both
    assert len(recorded()) == 3


def test_price_equal_target_notifies(synthetic_db):
    setup_row(price=40.0)
    assert telegram.notify_targets_hit(Sender()) == 1


def test_no_repeat_same_price(synthetic_db):
    setup_row()
    send = Sender()
    assert telegram.notify_targets_hit(send) == 1
    assert telegram.notify_targets_hit(send) == 0
    assert len(send.sent) == 1


def test_repeat_only_on_lower_price_same_url(synthetic_db):
    setup_row(price=37.0)
    send = Sender()
    telegram.notify_targets_hit(send)
    setup_row(price=38.0)
    assert telegram.notify_targets_hit(send) == 0
    setup_row(price=35.0)
    assert telegram.notify_targets_hit(send) == 1


def test_relisted_url_notifies_again(synthetic_db):
    setup_row(price=37.0, url="https://x/A")
    send = Sender()
    telegram.notify_targets_hit(send)
    setup_row(price=38.0, url="https://x/B")
    assert telegram.notify_targets_hit(send) == 1


@pytest.mark.parametrize("kw", [dict(status="owned"), dict(status="none"), dict(target=None), dict(price=41.0)])
def test_ignores_owned_none_and_missing_target(synthetic_db, kw):
    setup_row(**kw)
    assert telegram.notify_targets_hit(Sender()) == 0


@pytest.mark.parametrize("found", ["not_found", "error"])
def test_ignores_not_found_listings(synthetic_db, found):
    setup_row(price=0.0 if found == "not_found" else 37.0, url="", found=found)
    assert telegram.notify_targets_hit(Sender()) == 0


def test_failed_send_records_nothing(synthetic_db):
    setup_row()
    assert telegram.notify_targets_hit(Sender(ok=False)) == 0
    assert recorded() == []
    assert telegram.notify_targets_hit(Sender()) == 1  # still notifiable afterwards


def test_html_escaped(synthetic_db):
    conn = db.get_db_connection()
    conn.execute("UPDATE games SET title = 'A <b>&</b> B' WHERE id = 1")
    conn.commit()
    conn.close()
    setup_row(url='https://x/?a=1&b="2"')
    conn = db.get_db_connection()
    conn.execute("UPDATE stores SET name = 'V<i>&' WHERE name = 'Vinted'")
    conn.commit()
    conn.close()
    send = Sender()
    telegram.notify_targets_hit(send)
    assert "A &lt;b&gt;&amp;&lt;/b&gt; B" in send.sent[0]
    assert "V&lt;i&gt;&amp;" in send.sent[0]
    assert 'href="https://x/?a=1&amp;b=&quot;2&quot;"' in send.sent[0]


def test_not_configured_sends_nothing(synthetic_db, monkeypatch):
    setup_row()
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "")
    send = Sender()
    assert telegram.notify_targets_hit(send) == 0 and send.sent == []


def _raise(exc):
    def f(*a, **k):
        raise exc
    return f


def test_error_output_hides_token(monkeypatch):
    for exc in (
        urllib.error.URLError(f"https://api.telegram.org/bot{TOKEN}/sendMessage failed"),
        urllib.error.HTTPError(
            "u", 401, "x", {}, io.BytesIO(json.dumps({"ok": False, "description": f"bad {TOKEN}"}).encode())
        ),
        RuntimeError(f"bot{TOKEN}"),
    ):
        monkeypatch.setattr(telegram.urllib.request, "urlopen", _raise(exc))
        ok, msg = telegram.send_message("hi")
        assert not ok and msg and TOKEN not in msg
        code, msg = telegram.find_chat_id(TOKEN)
        assert code is None and TOKEN not in msg


def test_send_message_payload(monkeypatch):
    seen = {}

    class Resp(io.BytesIO):
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None

    def fake(req, timeout):
        seen.update(url=req.full_url, body=json.loads(req.data), timeout=timeout)
        return Resp(b'{"ok":true}')

    monkeypatch.setattr(telegram.urllib.request, "urlopen", fake)
    assert telegram.send_message("hi")[0] is True
    assert seen["url"] == f"https://api.telegram.org/bot{TOKEN}/sendMessage" and seen["timeout"] == 15
    assert seen["body"] == {
        "chat_id": "42", "text": "hi", "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}
    }


def _updates(monkeypatch, payload):
    class Resp(io.BytesIO):
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None

    monkeypatch.setattr(telegram.urllib.request, "urlopen", lambda req, timeout: Resp(json.dumps(payload).encode()))


def test_find_chat_id(monkeypatch):
    _updates(monkeypatch, {"ok": True, "result": [{"message": {"chat": {"id": 123}}}, {"message": {"chat": {"id": 456}}}]})
    assert telegram.find_chat_id(TOKEN)[0] == "456"
    _updates(monkeypatch, {"ok": True, "result": []})
    code, msg = telegram.find_chat_id(TOKEN)
    assert code is None and "Στείλε πρώτα ένα μήνυμα στο bot σου" in msg


def test_daily_failure_sends_type_only_once(synthetic_db, monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "send_message", lambda text, *a: sent.append(text) or (True, ""))
    monkeypatch.setattr(watcher, "run_catalog_scrape", lambda *a, **k: None)

    def boom(**k):
        raise ValueError(f"https://api.telegram.org/bot{TOKEN}")

    monkeypatch.setattr(watcher, "run_parallel_price_watcher", boom)
    with pytest.raises(ValueError):
        watcher.run_daily()
    assert sent == ["ο ημερήσιος έλεγχος απέτυχε: ValueError"]


@pytest.mark.parametrize("ok,code", [(True, 0), (False, 1)])
def test_telegram_test_flag(monkeypatch, capsys, ok, code):
    monkeypatch.setattr(telegram, "send_message", lambda text, *a: (ok, "msg-out"))
    monkeypatch.setattr(config, "load_env", lambda *a, **k: None)  # never load a real .env
    monkeypatch.setattr(db, "init_db", lambda *a, **k: pytest.fail("init_db called"))
    monkeypatch.setattr(sys, "argv", ["prog", "--telegram-test"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == code and "msg-out" in capsys.readouterr().out


def test_non_dict_json_is_a_failure_not_a_crash(monkeypatch):
    _updates(monkeypatch, [1, 2])
    assert telegram.send_message("hi")[0] is False
    assert telegram.find_chat_id(TOKEN)[0] is None


def test_daily_lock_timeout_logs_and_notifies_once(synthetic_db, monkeypatch, capsys):
    from contextlib import contextmanager

    from switch_cart_hunter.runlock import RunBusy

    @contextmanager
    def busy(**k):
        raise RunBusy()
        yield

    sent = []
    monkeypatch.setattr(watcher, "run_lock", busy)
    monkeypatch.setattr(telegram, "send_message", lambda text, *a: sent.append(text) or (True, ""))
    with pytest.raises(RunBusy):
        watcher.run_daily()
    assert sent == ["ο ημερήσιος έλεγχος απέτυχε: RunBusy"]
    assert capsys.readouterr().out.count("[Daily]") == 1
