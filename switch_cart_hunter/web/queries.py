import csv
import io
from datetime import datetime, timezone

from switch_cart_hunter.config import DB_NAME, DEFAULT_CACHE_TTL_SECONDS
from switch_cart_hunter import db
from switch_cart_hunter import state
from switch_cart_hunter import text

def fetch_all_stores() -> list[dict]:
    with state.DB_LOCK:
        conn = db.get_db_connection(DB_NAME)
        stores = [dict(s) for s in conn.execute("SELECT id, name, condition_type FROM stores ORDER BY id ASC").fetchall()]
        conn.close()
    return stores


def format_cache_age(checked_at_str: str | None, now_utc_ts: float) -> tuple[str | None, bool]:
    ts = db.parse_sqlite_utc_ts(checked_at_str)
    if not ts:
        return None, False
    age_sec = max(0.0, now_utc_ts - ts)
    with state.STATE_LOCK:
        ttl = int(state.RUNTIME_STATE.get("cache_ttl_seconds", DEFAULT_CACHE_TTL_SECONDS))
    is_fresh = age_sec < ttl
    if age_sec < 60:
        return f"{int(age_sec)}s", is_fresh
    if age_sec < 3600:
        return f"{int(age_sec // 60)}m", is_fresh
    return f"{age_sec / 3600:.1f}h", is_fresh


def fetch_game_detail_and_history(game_id: int) -> dict:
    with state.DB_LOCK:
        conn = db.get_db_connection(DB_NAME)
        game_row = conn.execute(
            """
            SELECT g.id, g.title, g.status AS release_status, g.release_date, g.metascore,
                   g.size_mb, g.local_players, g.online_players, g.summary,
                   g.playtime_main_hours, g.playtime_main_sides_hours, g.playtime_completionist_hours,
                   dev.name AS developer, pub.name AS publisher,
                   GROUP_CONCAT(DISTINCT p.name) AS platforms,
                   MAX(r.cart_type) AS cart_type, MAX(r.cart_code) AS cart_code, MAX(r.msrp_amount) AS msrp_amount,
                   COALESCE(uc.status, 'none') AS user_status, uc.target_price, COALESCE(uc.notes, '') AS notes
            FROM games g
            LEFT JOIN companies dev ON g.developer_id = dev.id
            LEFT JOIN companies pub ON g.publisher_id = pub.id
            LEFT JOIN game_platforms gp ON g.id = gp.game_id
            LEFT JOIN platforms p ON gp.platform_id = p.id
            LEFT JOIN game_releases r ON g.id = r.game_id
            LEFT JOIN user_collection uc ON g.id = uc.game_id
            WHERE g.id = ?
            GROUP BY g.id
            """,
            (game_id,),
        ).fetchone()

        if not game_row:
            conn.close()
            return {}

        current_listings = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sl.store_id, sl.condition_type, sl.listing_title, sl.price_eur, sl.listing_url,
                       sl.last_status, sl.checked_at, s.name AS store_name
                FROM store_listings sl
                JOIN stores s ON sl.store_id = s.id
                WHERE sl.game_id = ?
                ORDER BY CASE WHEN sl.price_eur > 0 THEN 0 ELSE 1 END, sl.price_eur ASC, s.id ASC
                """,
                (game_id,),
            ).fetchall()
        ]

        hist_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ph.id, ph.condition_type, ph.price_eur, ph.listing_url, ph.recorded_at,
                       s.name AS store_name
                FROM price_history ph
                JOIN stores s ON ph.store_id = s.id
                WHERE ph.game_id = ? AND ph.price_eur > 0
                ORDER BY ph.recorded_at DESC, ph.id DESC
                LIMIT 100
                """,
                (game_id,),
            ).fetchall()
        ]
        conn.close()

    return {
        "game": dict(game_row),
        "listings": current_listings,
        "history": hist_rows,
    }


def fetch_games_with_stores(game_ids: list[int] | None = None) -> list[dict]:
    now_utc_ts = state.utc_now().timestamp()
    with state.DB_LOCK:
        conn = db.get_db_connection(DB_NAME)
        rel_cols = {row["name"] for row in conn.execute("PRAGMA table_info(game_releases)").fetchall()}
        cart_col = "cart_type" if "cart_type" in rel_cols else ("cartridge_type" if "cartridge_type" in rel_cols else "NULL")
        price_col = "msrp_amount" if "msrp_amount" in rel_cols else ("price_amount" if "price_amount" in rel_cols else "NULL")
        code_col = "cart_code" if "cart_code" in rel_cols else "NULL"

        where_clause = ""
        params = ()
        if game_ids:
            placeholders = ",".join("?" for _ in game_ids)
            where_clause = f"WHERE g.id IN ({placeholders})"
            params = tuple(game_ids)

        query = f"""
            SELECT
                g.id,
                g.slug,
                g.title,
                g.status AS release_status,
                g.release_date,
                g.metascore,
                EXISTS(SELECT 1 FROM game_images gi WHERE gi.game_id = g.id) AS has_image,
                g.image_url,
                dev.name AS developer,
                pub.name AS publisher,
                GROUP_CONCAT(DISTINCT p.name) AS platforms,
                GROUP_CONCAT(DISTINCT t.name) AS tags,
                MAX(r.{cart_col}) AS cart_type,
                MAX(r.{code_col}) AS cart_code,
                MAX(r.{price_col}) AS msrp_amount,
                COALESCE(uc.status, 'none') AS user_status,
                uc.target_price,
                COALESCE(uc.notes, '') AS notes
            FROM games g
            LEFT JOIN companies dev ON g.developer_id = dev.id
            LEFT JOIN companies pub ON g.publisher_id = pub.id
            LEFT JOIN game_platforms gp ON g.id = gp.game_id
            LEFT JOIN platforms p ON gp.platform_id = p.id
            LEFT JOIN game_tags gt ON g.id = gt.game_id
            LEFT JOIN tags t ON gt.tag_id = t.id
            LEFT JOIN game_releases r ON g.id = r.game_id
            LEFT JOIN user_collection uc ON g.id = uc.game_id
            {where_clause}
            GROUP BY g.id
            ORDER BY g.title ASC
        """
        rows = conn.execute(query, params).fetchall()

        all_stores = [
            dict(s)
            for s in conn.execute("SELECT id, name, condition_type FROM stores ORDER BY id ASC").fetchall()
        ]

        if game_ids:
            placeholders = ",".join("?" for _ in game_ids)
            listings_rows = conn.execute(
                f"""
                SELECT game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status, checked_at
                FROM store_listings
                WHERE game_id IN ({placeholders})
                """,
                tuple(game_ids),
            ).fetchall()
            hist_rows = conn.execute(
                f"""
                SELECT game_id, store_id, condition_type, price_eur, recorded_at, id
                FROM price_history
                WHERE game_id IN ({placeholders}) AND price_eur > 0
                ORDER BY id DESC
                """,
                tuple(game_ids),
            ).fetchall()
        else:
            listings_rows = conn.execute(
                """
                SELECT game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status, checked_at
                FROM store_listings
                """
            ).fetchall()
            hist_rows = conn.execute(
                """
                SELECT game_id, store_id, condition_type, price_eur, recorded_at, id
                FROM price_history
                WHERE price_eur > 0
                ORDER BY id DESC
                """
            ).fetchall()
        conn.close()

    listings_map = {}
    for lr in listings_rows:
        listings_map[(lr["game_id"], lr["store_id"])] = dict(lr)

    prev_price_map = {}
    seen_latest = set()
    for hr in hist_rows:
        key = (int(hr["game_id"]), int(hr["store_id"]), str(hr["condition_type"]))
        p_val = float(hr["price_eur"])
        if key not in seen_latest:
            seen_latest.add(key)
        elif key not in prev_price_map:
            prev_price_map[key] = p_val

    result = []
    for r in rows:
        item = dict(r)
        gid = item["id"]
        target_num = item["target_price"]
        msrp_num = item["msrp_amount"]

        store_entries = []
        best_new_price = None
        best_used_price = None
        has_deal = False
        has_fresh_cache = False
        has_price_drop = False
        latest_checked_ts = None

        for st in all_stores:
            found = listings_map.get((gid, st["id"]))
            raw_price = found["price_eur"] if found else None
            price_val = float(raw_price) if (raw_price is not None and float(raw_price) > 0) else None
            checked_at_val = found["checked_at"] if found else None
            last_status_val = found["last_status"] if found and "last_status" in found else ("found" if price_val else "not_found")
            age_label, is_fresh = format_cache_age(checked_at_val, now_utc_ts)
            if is_fresh:
                has_fresh_cache = True

            ts_num = db.parse_sqlite_utc_ts(checked_at_val)
            if ts_num and (latest_checked_ts is None or ts_num > latest_checked_ts):
                latest_checked_ts = ts_num

            prev_key = (int(gid), int(st["id"]), str(st["condition_type"]))
            prev_p = prev_price_map.get(prev_key)
            dropped = price_val is not None and prev_p is not None and price_val < prev_p
            if dropped:
                has_price_drop = True

            if price_val is not None:
                if st["condition_type"] == "New":
                    if best_new_price is None or price_val < best_new_price:
                        best_new_price = price_val
                else:
                    if best_used_price is None or price_val < best_used_price:
                        best_used_price = price_val
                if target_num is not None and price_val <= target_num:
                    has_deal = True

            store_entries.append({
                "store_id": st["id"],
                "store_name": st["name"],
                "condition_type": st["condition_type"],
                "price_eur": price_val,
                "prev_price_eur": prev_p,
                "price_dropped": dropped,
                "listing_title": text.clean_listing_title(found["listing_title"]) if found and price_val is not None else None,
                "listing_url": found["listing_url"] if found and price_val is not None else None,
                "last_status": last_status_val,
                "checked_at": checked_at_val,
                "cache_age": age_label,
                "is_fresh": is_fresh,
            })

        for se in store_entries:
            p_val = se["price_eur"]
            se["is_best"] = (
                p_val is not None
                and (
                    (se["condition_type"] == "New" and p_val == best_new_price)
                    or (se["condition_type"] == "Used" and p_val == best_used_price)
                )
            )
            se["is_deal"] = p_val is not None and target_num is not None and p_val <= target_num

        all_prices = [x for x in (best_new_price, best_used_price) if x is not None]
        min_p = min(all_prices) if all_prices else None
        discount_pct = None
        if min_p is not None and msrp_num and msrp_num > min_p:
            discount_pct = round(((msrp_num - min_p) / msrp_num) * 100)

        last_checked_age, _ = format_cache_age(
            datetime.fromtimestamp(latest_checked_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            if latest_checked_ts
            else None,
            now_utc_ts,
        )

        item["stores"] = store_entries
        item["has_deal"] = has_deal
        item["has_price_drop"] = has_price_drop
        item["discount_pct"] = discount_pct
        item["last_checked_age"] = last_checked_age
        item["has_fresh_cache"] = has_fresh_cache
        item["best_new_price"] = best_new_price
        item["best_used_price"] = best_used_price
        item["min_price"] = min_p
        result.append(item)
    return result


def save_user_item(game_id: int, status: str, target_price, notes: str):
    with state.DB_LOCK:
        conn = db.get_db_connection(DB_NAME)
        if status == "none" and not target_price and not notes.strip():
            conn.execute("DELETE FROM user_collection WHERE game_id = ?", (game_id,))
        else:
            conn.execute(
                """
                INSERT INTO user_collection (game_id, status, target_price, notes, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(game_id) DO UPDATE SET
                    status = excluded.status,
                    target_price = excluded.target_price,
                    notes = excluded.notes,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (game_id, status, target_price, notes.strip()),
            )
        conn.commit()
        conn.close()


def bulk_update_user_items(game_ids: list[int], status: str | None = None, target_price=None, has_target: bool = False):
    if not game_ids:
        return
    with state.DB_LOCK:
        conn = db.get_db_connection(DB_NAME)
        for gid in game_ids:
            existing = conn.execute(
                "SELECT status, target_price, notes FROM user_collection WHERE game_id = ?",
                (gid,),
            ).fetchone()
            cur_status = status if status is not None else (existing["status"] if existing else "none")
            cur_target = target_price if has_target else (existing["target_price"] if existing else None)
            cur_notes = existing["notes"] if existing else ""

            if cur_status == "none" and cur_target is None and not (cur_notes or "").strip():
                conn.execute("DELETE FROM user_collection WHERE game_id = ?", (gid,))
            else:
                conn.execute(
                    """
                    INSERT INTO user_collection (game_id, status, target_price, notes, updated_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(game_id) DO UPDATE SET
                        status = excluded.status,
                        target_price = excluded.target_price,
                        notes = excluded.notes,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (gid, cur_status, cur_target, cur_notes),
                )
        conn.commit()
        conn.close()


def build_export_csv() -> str:
    games = fetch_games_with_stores()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "title", "status", "platforms", "release_date", "metascore",
        "msrp_eur", "best_new_eur", "best_used_eur", "min_price_eur",
        "discount_vs_msrp_pct", "target_price_eur", "has_deal", "has_price_drop",
        "last_checked_age", "notes"
    ])
    for g in games:
        writer.writerow([
            g["id"],
            g["title"],
            g["user_status"],
            g["platforms"] or "",
            g["release_date"] or "",
            g["metascore"] if g["metascore"] is not None else "",
            f"{g['msrp_amount']:.2f}" if g["msrp_amount"] else "",
            f"{g['best_new_price']:.2f}" if g["best_new_price"] is not None else "",
            f"{g['best_used_price']:.2f}" if g["best_used_price"] is not None else "",
            f"{g['min_price']:.2f}" if g["min_price"] is not None else "",
            g["discount_pct"] if g["discount_pct"] is not None else "",
            f"{g['target_price']:.2f}" if g["target_price"] is not None else "",
            "1" if g["has_deal"] else "0",
            "1" if g["has_price_drop"] else "0",
            g["last_checked_age"] or "",
            g["notes"] or "",
        ])
    return buf.getvalue()
