import sqlite3
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from switch_cart_hunter import db
from switch_cart_hunter.web.server import CollectionHandler

DATA = bytes(range(256)) * 8  # 2048 bytes


@pytest.fixture
def old_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.jpg").write_bytes(DATA)
    conn = db.get_db_connection("nswitchex_normalized.db")
    conn.executescript(db.SCHEMA_SQL)
    conn.execute("ALTER TABLE games ADD COLUMN image_local_path TEXT")
    for i, path in ((1, "images/a.jpg"), (2, None)):
        conn.execute(
            "INSERT INTO games (id, slug, title, nswitchex_url, status, image_local_path) VALUES (?, ?, ?, ?, 'Released', ?)",
            (i, f"g{i}", f"G{i}", f"u{i}", path),
        )
    conn.execute("INSERT INTO user_collection (game_id, status, target_price) VALUES (1, 'wanted', 20)")
    conn.commit()
    yield conn
    conn.close()


def cols(conn):
    return {r[1] for r in conn.execute("PRAGMA table_info(games)")}


def test_migration_imports_and_drops_column(old_db):
    before = old_db.execute("SELECT * FROM user_collection").fetchall()
    assert db.migrate_images_to_db(old_db) == 1
    assert db.load_game_image(old_db, 1) == (DATA, "image/jpeg")
    assert db.load_game_image(old_db, 2) is None
    assert "image_local_path" not in cols(old_db)
    assert old_db.execute("SELECT * FROM user_collection").fetchall() == before


def test_migration_idempotent(old_db):
    assert db.migrate_images_to_db(old_db) == 1
    assert db.migrate_images_to_db(old_db) == 0


def test_migration_missing_files(old_db):
    old_db.execute("UPDATE games SET image_local_path = 'images/nope.jpg' WHERE id = 1")
    old_db.commit()
    assert db.migrate_images_to_db(old_db) == 0
    assert "image_local_path" not in cols(old_db)


def test_migration_rollback_keeps_column(old_db, monkeypatch):
    monkeypatch.setattr(db.os.path, "getsize", lambda p: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        db.migrate_images_to_db(old_db)
    assert "image_local_path" in cols(old_db)
    assert not old_db.in_transaction


def test_img_route(old_db):
    db.migrate_images_to_db(old_db)
    db.save_game_image(old_db, 1, DATA, "image/jpeg", None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), CollectionHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        with urllib.request.urlopen(base + "/img/1") as r:
            assert r.status == 200 and r.read() == DATA
            assert r.headers["Content-Type"] == "image/jpeg"
            assert r.headers["Cache-Control"] == "max-age=86400"
        for bad in ("/img/2", "/img/abc", "/img/99999999999999999999", "/images/x.jpg"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + bad)
            assert e.value.code == 404
    finally:
        srv.shutdown()
        srv.server_close()
