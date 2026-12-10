import contextlib
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from switch_watch.config import BASE_URL, CATALOG_PAGE_TIMEOUT_MS, DEFAULT_CACHE_TTL_SECONDS, DEFAULT_VISIBLE, DEFAULT_WORKERS, SCHEDULER_POLL_SEC, USER_AGENT, USER_DATA_DIR, VIEWPORT_HEIGHT, VIEWPORT_WIDTH
from switch_watch.ai import models
from switch_watch.ai import providers
from switch_watch.ai import retrieval
from switch_watch import catalog
from switch_watch import db
from switch_watch import state
from switch_watch.stores import search
from switch_watch.stores.specs import STORE_SPECS
from switch_watch import text

# Display-currency preference (not a bypass): keeps Amazon.de prices in EUR.
AMAZON_EUR_COOKIE = [{"name": "i18n-prefs", "value": "EUR", "domain": ".amazon.de", "path": "/"}]

def save_store_result(game: dict, store: dict, best: dict | None, status_code: str = "not_found"):
    store_id = store["id"]
    store_name = store["name"]
    cond = store["condition_type"]
    now_utc = state.utc_now_str()

    with state.DB_LOCK:
        conn = db.get_db_connection()
        cursor = conn.cursor()
        if best and best["price"] > 0:
            clean_t = text.clean_listing_title(best["title"])
            cursor.execute(
                """
                INSERT INTO store_listings (game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status, checked_at)
                VALUES (?, ?, ?, ?, ?, ?, 'found', ?)
                ON CONFLICT(game_id, store_id, condition_type) DO UPDATE SET
                    listing_title = excluded.listing_title,
                    price_eur = excluded.price_eur,
                    listing_url = excluded.listing_url,
                    last_status = 'found',
                    checked_at = excluded.checked_at
                """,
                (game["id"], store_id, cond, clean_t, best["price"], best["url"], now_utc),
            )
            cursor.execute(
                """
                INSERT INTO price_history (game_id, store_id, condition_type, price_eur, listing_url, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (game["id"], store_id, cond, best["price"], best["url"], now_utc),
            )
            is_deal = game.get("target_price") is not None and best["price"] <= game["target_price"]
            flag = " [DEAL <= TARGET!]" if is_deal else ""
            print(
                f"  [{store_name}] {game['title']} -> {best['price']:.2f}€ "
                f"({clean_t[:50]}){flag} | URL={best['url']}"
            )
        else:
            st_val = "error" if status_code == "error" else "not_found"
            if st_val == "error":
                # A challenge, timeout or network failure is not proof that
                # an offer disappeared. Preserve the last known good price.
                cursor.execute(
                    """
                    INSERT INTO store_listings (game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status, checked_at)
                    VALUES (?, ?, ?, '', 0.0, '', 'error', ?)
                    ON CONFLICT(game_id, store_id, condition_type) DO UPDATE SET
                        last_status = 'error',
                        checked_at = excluded.checked_at
                    """,
                    (game["id"], store_id, cond, now_utc),
                )
                msg = "Σφάλμα / Timeout — διατηρήθηκε η τελευταία γνωστή τιμή."
            else:
                cursor.execute(
                    """
                    INSERT INTO store_listings (game_id, store_id, condition_type, listing_title, price_eur, listing_url, last_status, checked_at)
                    VALUES (?, ?, ?, '', 0.0, '', 'not_found', ?)
                    ON CONFLICT(game_id, store_id, condition_type) DO UPDATE SET
                        listing_title = '',
                        price_eur = 0.0,
                        listing_url = '',
                        last_status = 'not_found',
                        checked_at = excluded.checked_at
                    """,
                    (game["id"], store_id, cond, now_utc),
                )
                msg = "Δεν βρέθηκε αγγελία."
            print(f"  [{store_name}] {game['title']} -> {msg}")
        conn.commit()
        conn.close()


def needs_profile(store_name: str) -> bool:
    spec = STORE_SPECS.get(store_name)
    return bool(spec and spec.use_profile)


def worker_scan_chunk(chunk: list[tuple[dict, dict]], visible: bool):
    regular_tasks = [(g, st) for g, st in chunk if not needs_profile(st["name"])]
    profile_tasks = [(g, st) for g, st in chunk if needs_profile(st["name"])]

    if regular_tasks:
        with models.sync_playwright() as p:
            browser = p.chromium.launch(headless=not visible)
            context = browser.new_context(
                viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
                user_agent=USER_AGENT,
            )
            context.add_cookies(AMAZON_EUR_COOKIE)
            page = context.new_page()
            try:
                for game, store in regular_tasks:
                    task_started = time.monotonic()
                    try:
                        best, st_code = search.search_store(page, store["name"], store["condition_type"], game["title"])
                        save_store_result(game, store, best, st_code)
                    except Exception as e:
                        st_code = "error"
                        print(f"  [!] Σφάλμα στο {game['title']} ({store['name']}): {e}")
                        save_store_result(game, store, None, "error")
                    finally:
                        print(f"  [Timing] {store['name']} | {game['title'][:55]} | {time.monotonic() - task_started:.1f}s")
                        state.step_progress()
            finally:
                context.close()
                browser.close()

    if profile_tasks:
        with state.PROFILE_LOCK:
            with models.sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    user_data_dir=USER_DATA_DIR,
                    headless=not visible,
                    viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
                    user_agent=USER_AGENT,
                )
                page = context.pages[0] if context.pages else context.new_page()
                try:
                    for game, store in profile_tasks:
                        task_started = time.monotonic()
                        try:
                            best, st_code = search.search_store(page, store["name"], store["condition_type"], game["title"])
                            save_store_result(game, store, best, st_code)
                        except Exception as e:
                            print(f"  [!] Σφάλμα στο {game['title']} ({store['name']}): {e}")
                            save_store_result(game, store, None, "error")
                        finally:
                            print(f"  [Timing] {store['name']} | {game['title'][:55]} | {time.monotonic() - task_started:.1f}s")
                            state.step_progress()
                finally:
                    context.close()

def check_pair(game_title: str, store_name: str, visible: bool) -> int:
    """Run the pipeline for one pair with the same browser setup as the scheduler; never writes to the DB. Returns exit code."""
    conn = db.get_db_connection()
    game = conn.execute("SELECT id, title FROM games WHERE title = ? COLLATE NOCASE", (game_title,)).fetchone()
    store = conn.execute("SELECT id, name, condition_type FROM stores WHERE name = ? COLLATE NOCASE", (store_name,)).fetchone()
    conn.close()
    if not game or not store:
        print(f"Δεν βρέθηκε {'παιχνίδι' if not game else 'κατάστημα'}: {game_title if not game else store_name}", file=sys.stderr)
        return 2

    profile = needs_profile(store["name"])
    try:
        with state.PROFILE_LOCK if profile else contextlib.nullcontext():  # same setup as worker_scan_chunk
            with models.sync_playwright() as p:
                browser = None
                if profile:
                    context = p.chromium.launch_persistent_context(
                        user_data_dir=USER_DATA_DIR,
                        headless=not visible,
                        viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
                        user_agent=USER_AGENT,
                    )
                    page = context.pages[0] if context.pages else context.new_page()
                else:
                    browser = p.chromium.launch(headless=not visible)
                    context = browser.new_context(viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT}, user_agent=USER_AGENT)
                    context.add_cookies(AMAZON_EUR_COOKIE)
                    page = context.new_page()
                try:
                    best, st_code = search.search_store(page, store["name"], store["condition_type"], game["title"], persist=False)
                finally:
                    context.close()
                    if browser:
                        browser.close()
    except Exception as exc:
        print(f"Live check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    price = f"{best['price']:.2f}" if best else "-"
    url = best["url"] if best else "-"
    print(f"RESULT status={st_code} price={price} url={url}")
    return 0



def split_into_chunks(items: list, num_chunks: int) -> list[list]:
    if not items:
        return []
    k = max(1, min(num_chunks, len(items)))
    q, r = divmod(len(items), k)
    chunks = []
    idx = 0
    for i in range(k):
        size = q + (1 if i < r else 0)
        chunks.append(items[idx:idx + size])
        idx += size
    return [c for c in chunks if c]


def execute_pair_tasks(
    tasks: list[tuple[dict, dict]],
    workers: int = DEFAULT_WORKERS,
    visible: bool = DEFAULT_VISIBLE,
    update_global_ts: bool = False,
    force_refresh: bool = False,
):
    if not tasks:
        return

    with state.STATE_LOCK:
        ttl_sec = 0 if force_refresh else int(state.RUNTIME_STATE.get("cache_ttl_seconds", DEFAULT_CACHE_TTL_SECONDS))

    pair_keys = [(int(g["id"]), int(st["id"]), str(st["condition_type"])) for g, st in tasks]
    cached_keys = db.get_cached_pairs(pair_keys, ttl_sec)

    pending_tasks = []
    cached_count = 0
    for g, st in tasks:
        key = (int(g["id"]), int(st["id"]), str(st["condition_type"]))
        if key in cached_keys:
            cached_count += 1
        else:
            pending_tasks.append((g, st))

    started_at = time.time()
    with providers._AI_RUN_DECISIONS_LOCK:
        providers._AI_RUN_DECISIONS.clear()
    with state._RUN_BLOCKED_STORES_LOCK:
        state._RUN_BLOCKED_STORES.clear()
    mode_tag = " [FORCE]" if force_refresh else ""
    print(
        f"\n[{datetime.now().strftime('%H:%M:%S')}] [Watcher{mode_tag}] Σύνολο {len(tasks)} tasks | "
        f"Από cache: {cached_count} | Προς έλεγχο: {len(pending_tasks)}"
    )

    if not pending_tasks:
        elapsed = time.time() - started_at
        print(
            f"[{datetime.now().strftime('%H:%M:%S')}] [Watcher] Όλα εξυπηρετήθηκαν από τη βάση σε {state.format_duration(elapsed)}."
        )
        if update_global_ts:
            now_ts = time.time()
            db.set_meta_ts("last_prices_run", now_ts)
            with state.STATE_LOCK:
                state.RUNTIME_STATE["last_prices_run"] = now_ts
        return

    max_w = max(1, min(12, workers, len(pending_tasks)))
    # Keep both games for the same marketplace on one worker. This reuses its
    # browser context and lets the run-level access-wall circuit breaker skip
    # the second game immediately if the host has blocked the session/IP.
    store_groups = {}
    for task in pending_tasks:
        store_id = int(task[1]["id"])
        store_groups.setdefault(store_id, []).append(task)
    chunks = [[] for _ in range(max_w)]
    for group in sorted(store_groups.values(), key=len, reverse=True):
        target_chunk = min(range(max_w), key=lambda idx: len(chunks[idx]))
        chunks[target_chunk].extend(group)
    chunks = [chunk for chunk in chunks if chunk]
    state.begin_progress(f"Έλεγχος τιμών ({len(chunks)} παράλληλοι workers, ομαδοποίηση ανά marketplace)", len(pending_tasks))

    try:
        with ThreadPoolExecutor(max_workers=len(chunks)) as executor:
            futures = [executor.submit(worker_scan_chunk, ch, visible) for ch in chunks]
            for fut in as_completed(futures):
                try:
                    fut.result()
                except Exception as e:
                    print(f"[!] Worker error: {e}")

        elapsed = time.time() - started_at
        print(
            f"[{datetime.now().strftime('%H:%M:%S')}] [Watcher] Ολοκληρώθηκαν {len(pending_tasks)} νέα checks "
            f"(+{cached_count} cached) σε {state.format_duration(elapsed)}."
        )

        if update_global_ts:
            now_ts = time.time()
            db.set_meta_ts("last_prices_run", now_ts)
            with state.STATE_LOCK:
                state.RUNTIME_STATE["last_prices_run"] = now_ts
    finally:
        state.end_progress()


def run_queue_price_watcher(
    queue_entries: list[dict],
    workers: int = DEFAULT_WORKERS,
    visible: bool = DEFAULT_VISIBLE,
    force_refresh: bool = False,
):
    with state.PRICES_LOCK:
        with state.STATE_LOCK:
            state.RUNTIME_STATE["prices_running"] = True
        try:
            game_ids = list({int(e["game_id"]) for e in queue_entries if e.get("store_ids")})
            store_ids = list({int(sid) for e in queue_entries for sid in e.get("store_ids", [])})
            if not game_ids or not store_ids:
                return

            with state.DB_LOCK:
                conn = db.get_db_connection()
                g_ph = ",".join("?" for _ in game_ids)
                games_map = {
                    r["id"]: dict(r)
                    for r in conn.execute(
                        f"""
                        SELECT g.id, g.title, uc.target_price
                        FROM games g
                        LEFT JOIN user_collection uc ON g.id = uc.game_id
                        WHERE g.id IN ({g_ph})
                        """,
                        tuple(game_ids),
                    ).fetchall()
                }
                s_ph = ",".join("?" for _ in store_ids)
                stores_map = {
                    r["id"]: dict(r)
                    for r in conn.execute(
                        f"SELECT id, name, condition_type FROM stores WHERE id IN ({s_ph}) ORDER BY id ASC",
                        tuple(store_ids),
                    ).fetchall()
                }
                conn.close()

            seen_pairs = set()
            tasks = []
            for entry in queue_entries:
                gid = int(entry["game_id"])
                game = games_map.get(gid)
                if not game:
                    continue
                for sid in entry.get("store_ids", []):
                    sid_int = int(sid)
                    store = stores_map.get(sid_int)
                    if not store:
                        continue
                    pair_key = (gid, sid_int)
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        tasks.append((game, store))

            execute_pair_tasks(
                tasks,
                workers=workers,
                visible=visible,
                update_global_ts=False,
                force_refresh=force_refresh,
            )
        finally:
            with state.STATE_LOCK:
                state.RUNTIME_STATE["prices_running"] = False


def run_parallel_price_watcher(
    workers: int = DEFAULT_WORKERS,
    visible: bool = DEFAULT_VISIBLE,
    game_ids: list[int] | None = None,
    store_ids: list[int] | None = None,
    scope: str = "wanted",
    update_global_ts: bool = True,
    force_refresh: bool = False,
):
    with state.PRICES_LOCK:
        with state.STATE_LOCK:
            state.RUNTIME_STATE["prices_running"] = True
        try:
            with state.DB_LOCK:
                conn = db.get_db_connection()
                if game_ids:
                    placeholders = ",".join("?" for _ in game_ids)
                    target_games = [
                        dict(r)
                        for r in conn.execute(
                            f"""
                            SELECT g.id, g.title, uc.target_price
                            FROM games g
                            LEFT JOIN user_collection uc ON g.id = uc.game_id
                            WHERE g.id IN ({placeholders})
                            """,
                            tuple(game_ids),
                        ).fetchall()
                    ]
                elif scope == "all":
                    target_games = [
                        dict(r)
                        for r in conn.execute("""
                            SELECT g.id, g.title, uc.target_price
                            FROM games g
                            LEFT JOIN user_collection uc ON g.id = uc.game_id
                            ORDER BY g.title ASC
                        """).fetchall()
                    ]
                else:
                    target_games = [
                        dict(r)
                        for r in conn.execute("""
                            SELECT g.id, g.title, uc.target_price
                            FROM games g
                            JOIN user_collection uc ON g.id = uc.game_id
                            WHERE uc.status = 'wanted'
                        """).fetchall()
                    ]

                if store_ids:
                    s_placeholders = ",".join("?" for _ in store_ids)
                    stores = [
                        dict(r)
                        for r in conn.execute(
                            f"SELECT id, name, condition_type FROM stores WHERE id IN ({s_placeholders}) ORDER BY id ASC",
                            tuple(store_ids),
                        ).fetchall()
                    ]
                else:
                    stores = [
                        dict(r)
                        for r in conn.execute("SELECT id, name, condition_type FROM stores ORDER BY id ASC").fetchall()
                    ]
                conn.close()

            if not target_games or not stores:
                print(f"\n[{datetime.now().strftime('%H:%M:%S')}] [Watcher] Δεν βρέθηκαν games ή καταστήματα για έλεγχο.")
                if update_global_ts:
                    db.set_meta_ts("last_prices_run", time.time())
                return

            tasks = [(g, st) for g in target_games for st in stores]
            execute_pair_tasks(
                tasks,
                workers=workers,
                visible=visible,
                update_global_ts=update_global_ts,
                force_refresh=force_refresh,
            )
        finally:
            with state.STATE_LOCK:
                state.RUNTIME_STATE["prices_running"] = False


def run_catalog_scrape(workers: int = DEFAULT_WORKERS, visible: bool = DEFAULT_VISIBLE):
    with state.CATALOG_LOCK:
        with state.STATE_LOCK:
            state.RUNTIME_STATE["catalog_running"] = True
        try:
            print(f"\n[{datetime.now().strftime('%H:%M:%S')}] [Catalog] Φόρτωση καταλόγου...")
            state.begin_progress("Φόρτωση λίστας καταλόγου", 1)
            with models.sync_playwright() as p:
                browser = p.chromium.launch(headless=not visible)
                page = browser.new_page()
                page.goto(BASE_URL, wait_until="networkidle", timeout=CATALOG_PAGE_TIMEOUT_MS)
                search.dismiss_cookies(page)
                games_index = catalog.collect_game_links(page)
                browser.close()

            total_games = len(games_index)
            chunks = split_into_chunks(games_index, workers)
            print(f"[Catalog] Βρέθηκαν {total_games} παιχνίδια. Εκκίνηση scraping σε {len(chunks)} workers...")
            state.begin_progress(f"Ενημέρωση καταλόγου ({len(chunks)} workers)", total_games)

            with ThreadPoolExecutor(max_workers=max(1, len(chunks))) as executor:
                futures = [executor.submit(catalog.worker_scrape_catalog_chunk, ch, visible) for ch in chunks]
                for fut in as_completed(futures):
                    try:
                        fut.result()
                    except Exception as e:
                        print(f"[!] Catalog worker error: {e}")

            try:
                retrieval.rebuild_ai_indexes()
            except Exception as exc:
                print(f"[AI Index] Catalog reindex failed: {type(exc).__name__}: {exc}")
            now_ts = time.time()
            db.set_meta_ts("last_catalog_run", now_ts)
            with state.STATE_LOCK:
                state.RUNTIME_STATE["last_catalog_run"] = now_ts
        finally:
            state.end_progress()
            with state.STATE_LOCK:
                state.RUNTIME_STATE["catalog_running"] = False


def scheduler_loop(
    workers: int,
    visible: bool,
    catalog_interval_sec: float,
    price_interval_sec: float,
    stop_event: threading.Event,
):
    while not stop_event.is_set():
        now = time.time()
        last_cat = db.get_meta_ts("last_catalog_run")
        last_prc = db.get_meta_ts("last_prices_run")

        next_cat = last_cat + catalog_interval_sec if last_cat else now
        next_prc = last_prc + price_interval_sec if last_prc else now

        with state.STATE_LOCK:
            state.RUNTIME_STATE["last_catalog_run"] = last_cat or None
            state.RUNTIME_STATE["last_prices_run"] = last_prc or None
            state.RUNTIME_STATE["next_catalog_run"] = next_cat
            state.RUNTIME_STATE["next_prices_run"] = next_prc
            auto_cat = state.RUNTIME_STATE["auto_catalog_enabled"]
            auto_watch = state.RUNTIME_STATE["auto_watch_enabled"]

        if auto_cat and now >= next_cat and not state.CATALOG_LOCK.locked():
            threading.Thread(
                target=run_catalog_scrape,
                args=(workers, visible),
                daemon=True,
            ).start()

        if auto_watch and now >= next_prc and not state.PRICES_LOCK.locked():
            threading.Thread(
                target=run_parallel_price_watcher,
                kwargs={
                    "workers": workers,
                    "visible": visible,
                    "scope": "wanted",
                    "update_global_ts": True,
                },
                daemon=True,
            ).start()

        stop_event.wait(timeout=SCHEDULER_POLL_SEC)


def fb_login_flow():
    print("Άνοιγμα browser για σύνδεση στο Facebook Marketplace...")
    with models.sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=USER_DATA_DIR,
            headless=False,
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.facebook.com/marketplace", wait_until="domcontentloaded")
        input("\n>>> Κάνε login στο Facebook στον browser που άνοιξε και πάτα ENTER εδώ μόλις είσαι έτοιμος... ")
        context.close()
    print("Το Facebook session αποθηκεύτηκε επιτυχώς!")
