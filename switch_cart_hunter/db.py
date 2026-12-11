import os
import sqlite3
from datetime import datetime, timedelta, timezone

from switch_cart_hunter import config
from switch_cart_hunter.config import MIN_IMAGE_BYTES
from switch_cart_hunter.ai import retrieval
from switch_cart_hunter import state

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    nswitchex_url TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('Released', 'Upcoming', 'Unknown')),
    release_date TEXT,
    metascore INTEGER CHECK(metascore BETWEEN 0 AND 100),
    summary TEXT,
    size_mb REAL,
    local_players TEXT,
    online_players TEXT,
    playtime_main_hours REAL,
    playtime_main_sides_hours REAL,
    playtime_completionist_hours REAL,
    playtime_all_styles_hours REAL,
    publisher_id INTEGER,
    developer_id INTEGER,
    image_url TEXT,
    raw_json_ld TEXT,
    raw_page_text TEXT,
    scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (publisher_id) REFERENCES companies(id) ON DELETE SET NULL,
    FOREIGN KEY (developer_id) REFERENCES companies(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS game_images (
    game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
    mime TEXT NOT NULL,
    data BLOB NOT NULL,
    source_url TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS platforms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS game_platforms (
    game_id INTEGER NOT NULL,
    platform_id INTEGER NOT NULL,
    PRIMARY KEY (game_id, platform_id),
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
    FOREIGN KEY (platform_id) REFERENCES platforms(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS game_tags (
    game_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    PRIMARY KEY (game_id, tag_id),
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS game_releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL,
    region_code TEXT NOT NULL DEFAULT 'EUR',
    cart_type TEXT NOT NULL DEFAULT 'Physical (Unspecified)',
    cart_code TEXT,
    version_on_cart TEXT,
    latest_update_version TEXT,
    update_size_mb REAL,
    msrp_amount REAL,
    currency TEXT DEFAULT 'EUR',
    UNIQUE(game_id, region_code),
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS game_specifications (
    game_id INTEGER NOT NULL,
    spec_key TEXT NOT NULL,
    spec_value TEXT NOT NULL,
    PRIMARY KEY (game_id, spec_key),
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_collection (
    game_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'none' CHECK(status IN ('none', 'owned', 'wanted')),
    target_price REAL,
    notes TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    condition_type TEXT NOT NULL CHECK(condition_type IN ('New', 'Used')),
    base_url TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS store_listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL,
    store_id INTEGER NOT NULL,
    condition_type TEXT NOT NULL CHECK(condition_type IN ('New', 'Used')),
    listing_title TEXT NOT NULL,
    price_eur REAL NOT NULL,
    listing_url TEXT NOT NULL,
    last_status TEXT NOT NULL DEFAULT 'not_found',
    checked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(game_id, store_id, condition_type),
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
    FOREIGN KEY (store_id) REFERENCES stores(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL,
    store_id INTEGER NOT NULL,
    condition_type TEXT NOT NULL CHECK(condition_type IN ('New', 'Used')),
    price_eur REAL NOT NULL,
    listing_url TEXT NOT NULL,
    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
    FOREIGN KEY (store_id) REFERENCES stores(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_games_status ON games(status);
CREATE INDEX IF NOT EXISTS idx_collection_status ON user_collection(status);
CREATE INDEX IF NOT EXISTS idx_listings_game ON store_listings(game_id, condition_type, price_eur);
CREATE INDEX IF NOT EXISTS idx_listings_cache ON store_listings(game_id, store_id, condition_type, checked_at);
CREATE INDEX IF NOT EXISTS idx_history_game ON price_history(game_id, recorded_at);

CREATE TABLE IF NOT EXISTS telegram_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    price_eur REAL NOT NULL,
    listing_url TEXT NOT NULL,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_tg_game_store_url ON telegram_notifications(game_id, store_id, listing_url, price_eur);

CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL,
    game_id INTEGER,
    store_id INTEGER,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_usd REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ai_usage_game_run ON ai_usage(game_id, run_id);
CREATE INDEX IF NOT EXISTS idx_ai_usage_run ON ai_usage(run_id);
CREATE INDEX IF NOT EXISTS idx_ai_usage_created ON ai_usage(created_at);
"""

INITIAL_STORES = [
    ("Skroutz", "New", "https://www.skroutz.gr"),
    ("BestPrice", "New", "https://www.bestprice.gr"),
    ("Amazon.de", "New", "https://www.amazon.de"),
    ("Vendora", "Used", "https://vendora.gr"),
    ("Insomnia", "Used", "https://www.insomnia.gr"),
    ("Vinted", "Used", "https://www.vinted.gr"),
    ("Facebook Marketplace", "Used", "https://www.facebook.com/marketplace"),
    ("Car.gr", "Used", "https://www.car.gr"),
    ("Xe.gr", "Used", "https://www.xe.gr"),
    ("eBay.de", "Used", "https://www.ebay.de"),
]


def get_db_connection(db_name: str | None = None) -> sqlite3.Connection:
    target_db = db_name or config.DB_PATH
    conn = sqlite3.connect(target_db, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def ensure_schema_migrations(conn: sqlite3.Connection):
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(store_listings)").fetchall()}
    if "last_status" not in cols:
        conn.execute("ALTER TABLE store_listings ADD COLUMN last_status TEXT NOT NULL DEFAULT 'not_found'")
    conn.execute("DROP TABLE IF EXISTS ai_runtime_settings")


IMAGE_MIMES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def save_game_image(conn: sqlite3.Connection, game_id: int, data: bytes, mime: str, source_url: str | None) -> None:
    conn.execute(
        """
        INSERT INTO game_images (game_id, mime, data, source_url) VALUES (?, ?, ?, ?)
        ON CONFLICT(game_id) DO UPDATE SET
            mime = excluded.mime, data = excluded.data,
            source_url = excluded.source_url, updated_at = CURRENT_TIMESTAMP
        """,
        (game_id, mime, data, source_url),
    )
    conn.commit()


def has_game_image(conn: sqlite3.Connection, game_id: int) -> bool:
    return conn.execute("SELECT 1 FROM game_images WHERE game_id = ?", (game_id,)).fetchone() is not None


def load_game_image(conn: sqlite3.Connection, game_id: int) -> tuple[bytes, str] | None:
    row = conn.execute("SELECT data, mime FROM game_images WHERE game_id = ?", (game_id,)).fetchone()
    return (bytes(row[0]), row[1]) if row else None


def migrate_images_to_db(conn: sqlite3.Connection, images_root: str = ".") -> int:
    """Import images/ files into game_images, then drop games.image_local_path. Returns rows imported."""
    if "image_local_path" not in {r[1] for r in conn.execute("PRAGMA table_info(games)")}:
        return 0
    conn.commit()
    imported = 0
    conn.execute("BEGIN")
    try:
        rows = conn.execute(
            """
            SELECT g.id, g.image_url, g.image_local_path FROM games g
            WHERE g.image_local_path IS NOT NULL AND g.image_local_path != ''
              AND NOT EXISTS (SELECT 1 FROM game_images gi WHERE gi.game_id = g.id)
            """
        ).fetchall()
        for game_id, image_url, rel_path in rows:
            path = os.path.join(images_root, rel_path)
            if not os.path.isfile(path) or os.path.getsize(path) <= MIN_IMAGE_BYTES:
                continue
            with open(path, "rb") as f:
                data = f.read()
            mime = IMAGE_MIMES.get(os.path.splitext(path)[1].lower(), "image/jpeg")
            conn.execute(
                "INSERT INTO game_images (game_id, mime, data, source_url) VALUES (?, ?, ?, ?)",
                (game_id, mime, data, image_url),
            )
            imported += 1
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("ALTER TABLE games DROP COLUMN image_local_path")
    return imported


def init_db(db_name: str | None = None):
    with state.DB_LOCK:
        conn = get_db_connection(db_name)
        conn.executescript(SCHEMA_SQL)
        ensure_schema_migrations(conn)
        migrate_images_to_db(conn)
        retrieval.ensure_ai_schema(conn)
        for name, cond, url in INITIAL_STORES:
            conn.execute(
                "INSERT OR IGNORE INTO stores (name, condition_type, base_url) VALUES (?, ?, ?)",
                (name, cond, url),
            )
        conn.commit()
        conn.close()
    try:
        retrieval.rebuild_ai_indexes()
    except Exception as exc:
        print(f"[AI Index] Initial indexing skipped: {type(exc).__name__}: {exc}")


def get_meta_ts(key: str) -> float:
    with state.DB_LOCK:
        conn = get_db_connection()
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        conn.close()
    if not row or not row["value"]:
        return 0.0
    try:
        return float(row["value"])
    except ValueError:
        return 0.0


def set_meta_ts(key: str, ts: float):
    with state.DB_LOCK:
        conn = get_db_connection()
        conn.execute(
            "INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(ts)),
        )
        conn.commit()
        conn.close()


def fmt_ts(ts: float | None) -> str:
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts).strftime("%d/%m %H:%M:%S")


def parse_sqlite_utc_ts(raw_ts: str | None) -> float | None:
    if not raw_ts:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(raw_ts[:19], fmt).replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            continue
    return None


def get_cached_pairs(pairs: list[tuple[int, int, str]], ttl_seconds: int) -> set[tuple[int, int, str]]:
    if not pairs or ttl_seconds <= 0:
        return set()

    cutoff_str = (state.utc_now() - timedelta(seconds=ttl_seconds)).strftime("%Y-%m-%d %H:%M:%S")
    game_ids = sorted({gid for gid, _, _ in pairs})
    cached = set()

    with state.DB_LOCK:
        conn = get_db_connection()
        g_ph = ",".join("?" for _ in game_ids)
        rows = conn.execute(
            f"""
            SELECT game_id, store_id, condition_type, checked_at
            FROM store_listings
            WHERE game_id IN ({g_ph}) AND checked_at >= ?
            """,
            tuple(game_ids) + (cutoff_str,),
        ).fetchall()
        conn.close()

    wanted_set = set(pairs)
    for r in rows:
        key = (int(r["game_id"]), int(r["store_id"]), str(r["condition_type"]))
        if key in wanted_set:
            cached.add(key)
    return cached


def get_or_create_id(cursor: sqlite3.Cursor, table: str, name: str | None) -> int | None:
    if not name or not name.strip():
        return None
    clean = name.strip()
    cursor.execute(f"INSERT OR IGNORE INTO {table} (name) VALUES (?)", (clean,))
    cursor.execute(f"SELECT id FROM {table} WHERE name = ?", (clean,))
    row = cursor.fetchone()
    return row[0] if row else None
