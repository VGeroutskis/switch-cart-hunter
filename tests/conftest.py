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
