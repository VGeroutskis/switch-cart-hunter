import csv
import io
from datetime import datetime, timezone

from switch_cart_hunter import config
from switch_cart_hunter import db
from switch_cart_hunter import schedule
from switch_cart_hunter import state
from switch_cart_hunter import text

STATUSES = ("none", "owned", "wanted")
MAX_TARGET_EUR = 1_000_000


def _trend(cur: float, old: float | None) -> str | None:
    if old is None:
        return None
    return "flat" if abs(cur - old) < 0.005 else ("down" if cur < old else "up")


def _items(conn, game_id: int | None = None) -> tuple[list[dict], dict]:
    """Collection items in list shape, plus the current listings grouped by game id (cheapest first)."""
    gw, params = ("WHERE g.id = ?", (game_id,)) if game_id is not None else ("", ())
    rows = conn.execute(
        f"""
        SELECT g.id, g.title, g.release_date, g.metascore, g.playtime_main_hours, g.image_url,
               EXISTS(SELECT 1 FROM game_images gi WHERE gi.game_id = g.id) AS has_image,
               COALESCE(uc.status, 'none') AS status, uc.target_price
        FROM games g LEFT JOIN user_collection uc ON uc.game_id = g.id
        {gw}
        ORDER BY g.title COLLATE NOCASE
        """,
        params,
    ).fetchall()
    lw = "AND game_id = ?" if game_id is not None else ""
    listings: dict[int, list[dict]] = {}
    for r in conn.execute(
        f"""
        SELECT sl.game_id, sl.store_id, s.name AS store, sl.condition_type AS condition, sl.listing_title AS title,
               sl.price_eur AS price, sl.listing_url AS url, sl.checked_at
        FROM store_listings sl JOIN stores s ON s.id = sl.store_id
        WHERE sl.last_status = 'found' AND sl.price_eur > 0 {lw}
        ORDER BY sl.price_eur, s.id
        """,
        params,
    ):
        listings.setdefault(r["game_id"], []).append(dict(r))
    old: dict[tuple, float] = {}  # latest price that is >= 30 days old, per (game, store, condition)
    for r in conn.execute(
        f"""
        SELECT game_id, store_id, condition_type, price_eur FROM price_history ph
        WHERE price_eur > 0 AND recorded_at <= datetime('now', '-30 days') {lw}
        ORDER BY recorded_at, id
        """,
        params,
    ):
        old[(r["game_id"], r["store_id"], r["condition_type"])] = r["price_eur"]

    items = []
    for r in rows:
        best = {}
        for l in listings.get(r["id"], []):  # cheapest first: first per condition wins
            best.setdefault(l["condition"], {
                "price": l["price"], "store": l["store"],
                "trend": _trend(l["price"], old.get((r["id"], l["store_id"], l["condition"]))),
            })
        prices = [b["price"] for b in best.values()]
        target = r["target_price"]
        items.append({
            "id": r["id"],
            "title": r["title"],
            "year": (r["release_date"] or "")[:4] or None,
            "metascore": r["metascore"],
            "main_hours": r["playtime_main_hours"],
            "has_image": bool(r["has_image"]),
            "image_url": f"/img/{r['id']}" if r["has_image"] else r["image_url"],
            "status": r["status"],
            "target_price": target,
            "best_new": best.get("New"),
            "best_used": best.get("Used"),
            "below_target": r["status"] == "wanted" and target is not None and bool(prices) and min(prices) <= target,
        })
    return items, listings


def list_games() -> list[dict]:
    with state.DB_LOCK:
        conn = db.get_db_connection()
        try:
            return _items(conn)[0]
        finally:
            conn.close()


def _now() -> datetime:
    return datetime.now().astimezone()  # local time, tz-aware; patched in tests


def _ai_cost(conn, where: str, *args) -> tuple[int, float | None]:
    """(rows, SUM(cost_usd)); the sum is None when no row has a known cost."""
    n, total = conn.execute(f"SELECT COUNT(*), SUM(cost_usd) FROM ai_usage WHERE {where}", args).fetchone()
    return n, total


def summary() -> dict:
    games = list_games()
    wanted = [g for g in games if g["status"] == "wanted"]
    last = db.get_meta_ts("last_prices_run")
    run_id = int(db.get_meta_ts("last_prices_run_id"))
    # naive first, then astimezone(): the 1st gets its own UTC offset (DST can differ from today)
    month_start = _now().replace(tzinfo=None, day=1, hour=0, minute=0, second=0, microsecond=0).astimezone()
    with state.DB_LOCK:
        conn = db.get_db_connection()
        try:
            n, last_cost = _ai_cost(conn, "run_id = ?", run_id)
            _, month_cost = _ai_cost(conn, "created_at >= ?", month_start.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
        finally:
            conn.close()
    if run_id and not n:
        last_cost = 0.0  # the run made no AI calls (all cached): free, not unknown
    return {
        "ai_cost_last_run_usd": last_cost if run_id else None,
        "ai_cost_month_usd": month_cost,
        "owned": sum(g["status"] == "owned" for g in games),
        "total": len(games),
        "watching": len(wanted),
        "below_target": sum(g["below_target"] for g in wanted),
        "watchlist_cost": round(sum(min(b["price"] for b in (g["best_new"], g["best_used"]) if b) for g in wanted if g["best_new"] or g["best_used"]), 2),
        "last_check": datetime.fromtimestamp(last).isoformat(timespec="seconds") if last else None,
        "next_check": schedule.next_run(schedule.now(), config.DAILY_AT).isoformat(timespec="seconds"),
        "catalog_ready": bool(games),
    }


def game_detail(game_id: int) -> dict | None:
    with state.DB_LOCK:
        conn = db.get_db_connection()
        try:
            items, listings = _items(conn, game_id)
            if not items:
                return None
            extra = conn.execute(
                """
                SELECT g.summary, g.local_players, g.online_players, dev.name AS developer, pub.name AS publisher,
                       (SELECT MAX(cart_code) FROM game_releases WHERE game_id = g.id) AS cart_code,
                       (SELECT MAX(msrp_amount) FROM game_releases WHERE game_id = g.id) AS msrp
                FROM games g
                LEFT JOIN companies dev ON dev.id = g.developer_id
                LEFT JOIN companies pub ON pub.id = g.publisher_id
                WHERE g.id = ?
                """,
                (game_id,),
            ).fetchone()
            history = [
                dict(r) for r in conn.execute(
                    """
                    SELECT s.name AS store, ph.condition_type AS condition, ph.price_eur AS price, ph.recorded_at
                    FROM price_history ph JOIN stores s ON s.id = ph.store_id
                    WHERE ph.game_id = ? AND ph.price_eur > 0
                    ORDER BY ph.recorded_at, ph.id
                    """,
                    (game_id,),
                )
            ]
            _, last_cost = _ai_cost(conn, "game_id = ? AND run_id = (SELECT MAX(run_id) FROM ai_usage WHERE game_id = ?)", game_id, game_id)
            _, total_cost = _ai_cost(conn, "game_id = ?", game_id)
        finally:
            conn.close()
    current = [
        {"store": l["store"], "condition": l["condition"], "title": text.clean_listing_title(l["title"]),
         "price": l["price"], "url": l["url"], "checked_at": l["checked_at"]}
        for l in listings.get(game_id, [])
    ]
    seen = [h["price"] for h in history] + [l["price"] for l in current]
    return {
        **items[0],
        "summary": extra["summary"],
        "developer": extra["developer"],
        "publisher": extra["publisher"],
        "cart_code": extra["cart_code"],
        "msrp": extra["msrp"],
        "players": {"local": extra["local_players"], "online": extra["online_players"]},
        "listings": current,
        "history": history,
        "lowest_ever": min(seen) if seen else None,
        "ai_cost_last_usd": last_cost,
        "ai_cost_total_usd": total_cost,
    }


def update_game(game_id: int, status: str | None, target_price: float | None, set_target: bool) -> dict | None:
    """Set status and/or target. `set_target` False leaves the target alone; True with None clears it. ValueError on bad input."""
    if status is not None and status not in STATUSES:
        raise ValueError("status")
    if set_target and target_price is not None:
        if isinstance(target_price, bool) or not isinstance(target_price, (int, float)) or not 0 <= target_price <= MAX_TARGET_EUR:
            raise ValueError("target_price")  # the range check also rejects nan/inf
        target_price = float(target_price)
    with state.DB_LOCK:
        conn = db.get_db_connection()
        try:
            if not conn.execute("SELECT 1 FROM games WHERE id = ?", (game_id,)).fetchone():
                return None
            cur = conn.execute("SELECT status, target_price, notes FROM user_collection WHERE game_id = ?", (game_id,)).fetchone()
            new_status = status or (cur["status"] if cur else "none")
            if status == "none" and not set_target:
                set_target, target_price = True, None  # explicit "none" drops the target instead of flipping back to wanted
            new_target = target_price if set_target else (cur["target_price"] if cur else None)
            if new_status == "none" and new_target is not None:
                new_status = "wanted"
            notes = cur["notes"] if cur else None
            if new_status == "none" and not (notes or "").strip():
                conn.execute("DELETE FROM user_collection WHERE game_id = ?", (game_id,))
            else:
                conn.execute(
                    """
                    INSERT INTO user_collection (game_id, status, target_price, notes, updated_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(game_id) DO UPDATE SET status = excluded.status, target_price = excluded.target_price,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (game_id, new_status, new_target, notes),
                )
            conn.commit()
        finally:
            conn.close()
    return game_detail(game_id)


def build_export_csv() -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "title", "year", "metascore", "status", "target_price_eur", "best_new_eur", "best_new_store",
                     "best_used_eur", "best_used_store", "below_target"])
    for g in list_games():
        new, used = g["best_new"] or {}, g["best_used"] or {}
        writer.writerow([
            g["id"], g["title"], g["year"] or "", "" if g["metascore"] is None else g["metascore"], g["status"],
            "" if g["target_price"] is None else f"{g['target_price']:.2f}",
            f"{new['price']:.2f}" if new else "", new.get("store", ""),
            f"{used['price']:.2f}" if used else "", used.get("store", ""),
            "1" if g["below_target"] else "0",
        ])
    return buf.getvalue()
