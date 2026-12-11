import os
import tempfile

# Before any switch_cart_hunter import: the package resolves its data dir at import time and must never touch the user's real one.
os.environ["SWITCH_DATA_DIR"] = tempfile.mkdtemp(prefix="switch-test-")

import pytest

from switch_cart_hunter import config, db


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Every test gets its own empty data dir (db, profile, .env paths)."""
    monkeypatch.setenv("SWITCH_DATA_DIR", str(tmp_path))
    config.reload()
    return tmp_path


@pytest.fixture
def synthetic_db(data_dir, request):
    """Fresh init_db database with the 10 stores and N synthetic games (indirect param, default 5)."""
    n_games = getattr(request, "param", 5)
    db.init_db()
    conn = db.get_db_connection()
    conn.executemany(
        "INSERT INTO games (slug, title, nswitchex_url, status) VALUES (?, ?, ?, 'Released')",
        [(f"game-{i}", f"Game {i}", f"https://example.invalid/game-{i}") for i in range(n_games)],
    )
    conn.commit()
    conn.close()
    return config.DB_PATH


@pytest.fixture
def env_file(data_dir):
    """An (empty) .env in the data dir: the app leaves setup mode."""
    config.ENV_PATH.write_text("# test\n", encoding="utf-8")
    return config.ENV_PATH


@pytest.fixture
def small_db(data_dir):
    """init_db database with 2 games: #1 wanted (target 60, Skroutz 56.23 new, Vendora 95 used, 3 history rows), #2 empty."""
    db.init_db()
    conn = db.get_db_connection()
    conn.execute(
        "INSERT INTO games (id, slug, title, nswitchex_url, status, release_date, metascore, summary, playtime_main_hours) "
        "VALUES (1, 'zelda', 'Zelda Test', 'https://example.invalid/zelda', 'Released', '2019-09-20', 90, 'Περιγραφή', 12)"
    )
    conn.execute(
        "INSERT INTO games (id, slug, title, nswitchex_url, status) VALUES (2, 'two', 'Game Two', 'https://example.invalid/two', 'Released')"
    )
    conn.execute("INSERT INTO user_collection (game_id, status, target_price) VALUES (1, 'wanted', 60)")
    skroutz, vendora = (conn.execute("SELECT id FROM stores WHERE name = ?", (n,)).fetchone()[0] for n in ("Skroutz", "Vendora"))
    for store, cond, price, title in ((skroutz, "New", 56.23, "Zelda Test Switch"), (vendora, "Used", 95, "Zelda Test used")):
        conn.execute(
            "INSERT INTO store_listings (game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status) "
            "VALUES (1, ?, ?, ?, ?, ?, 'found')",
            (store, cond, title, price, f"https://shop.invalid/{store}"),
        )
    conn.executemany(
        "INSERT INTO price_history (game_id, store_id, condition_type, price_eur, listing_url, recorded_at) VALUES (1, ?, 'New', ?, 'https://shop.invalid/1', ?)",
        [(skroutz, 70, "2020-01-01 10:00:00"), (skroutz, 60, "2026-12-01 10:00:00"), (skroutz, 56.23, "2026-12-10 10:00:00")],
    )
    conn.commit()
    conn.close()
    return {"wanted": 1, "empty": 2}
