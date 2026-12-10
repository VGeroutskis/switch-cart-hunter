# Νέο UI συλλογής + Telegram + ημερήσιος έλεγχος: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Σελίδα «μπάρα + λίστα + πλαϊνό πάνελ» χωρίς καμία ρύθμιση στο UI, ρυθμίσεις μόνο στο `.env`, ημερήσιος έλεγχος της watchlist με systemd timer, και ειδοποίηση στο Telegram όταν μια τιμή πιάσει τον στόχο.

**Architecture:** Το `.env` γίνεται η μόνη πηγή ρυθμίσεων και φεύγουν setting-flags και scheduler. Ένα κλείδωμα αρχείου συντονίζει το `--daily` με το χειροκίνητο έλεγχο. Το νέο module `telegram.py` στέλνει ειδοποιήσεις με καταγραφή για μη-επανάληψη. Ο server δίνει JSON API και η σελίδα είναι στατική (`index.html`/`app.js`/`app.css`).

**Tech Stack:** Python 3.15 stdlib (http.server, sqlite3, urllib, fcntl), Playwright (μόνο για UI smoke test), vanilla JS/CSS, systemd user units.

**Spec:** `docs/specs/2026-12-11-collection-ui-telegram-design.md`

## Global Constraints

- `ROOT=<repo>`, `PY=<venv>/bin/python`. Τα tests τρέχουν με `$PY -m pytest -q` από το `$ROOT`.
- Ποτέ κώδικας πάνω στο `$ROOT/nswitchex_normalized.db`. Tests με `tmp_db`/`tmp_path`. Μόνο ο controller στο Task 6 αγγίζει την πραγματική βάση και το systemd.
- Καμία νέα runtime εξάρτηση. Καμία ρύθμιση στο UI. Το `.env` είναι η μόνη πηγή.
- Το `TELEGRAM_BOT_TOKEN` δεν εμφανίζεται ποτέ σε log, απάντηση API, test output ή git.
- Ελληνικά σε όλα τα κείμενα του UI και των μηνυμάτων.
- Ο server ακούει στο `SWITCH_HOST` (default `127.0.0.1`).
- Commits μόνο με τα αρχεία του task, κατά path.

## Review Focus

1. **Στόχος ακριβώς ίσος με την τιμή** (π.χ. στόχος 40,00, τιμή 40,00): πρέπει να στείλει. Test στο Task 3 (`test_price_equal_target_notifies`).
2. **Αποτυχία αποστολής Telegram** (δίκτυο, λάθος token): δεν καταγράφεται ειδοποίηση, ώστε να ξαναδοκιμάσει, και το token δεν τυπώνεται. Test στο Task 3 (`test_failed_send_records_nothing`, `test_error_output_hides_token`).
3. **Μη έγκυρος στόχος από το UI** (`"abc"`, `-5`, άγνωστο status): απάντηση 400, η βάση δεν αλλάζει. Test στο Task 4 (`test_update_rejects_bad_input`).
4. **Χειροκίνητος έλεγχος ενώ τρέχει ο ημερήσιος** (άλλο process): 409, όχι δεύτερη σάρωση. Test στο Task 2 (`test_lock_is_exclusive_across_processes`) και Task 4 (`test_check_conflict_returns_409`).
5. **Παιχνίδι χωρίς καμία τιμή ή ιστορικό** στο πάνελ: «Δεν υπάρχει ιστορικό ακόμα», χωρίς σφάλμα JS. Test στο Task 5 (`test_panel_without_history`).

---

### Task 1: `.env` ως μόνη πηγή ρυθμίσεων, καθάρισμα CLI και scheduler

**Review:** per-task — persisted format (DROP TABLE ai_runtime_settings)

**Files:**
- Modify: `switch_watch/config.py`, `switch_watch/state.py`, `switch_watch/ai/providers.py`, `switch_watch/ai/retrieval.py` (CREATE του `ai_runtime_settings` → `DROP TABLE IF EXISTS`), `switch_watch/__main__.py`, `switch_watch/watcher.py` (σβήσιμο `scheduler_loop`), `switch_watch/web/server.py` (`run_ui_server()` χωρίς παραμέτρους scheduler. Τα routes `/api/ai-settings` και `/api/auto-watch` σβήνονται εδώ, γιατί γράφουν σε ό,τι φεύγει.)
- Test: `tests/test_config.py`

**Interfaces:**
- Produces (`config.py`): `env_int(name: str, default: int, lo: int, hi: int) -> int`, `env_str(name: str, default: str) -> str`. Σταθερές: `HOST` (`SWITCH_HOST`, `127.0.0.1`), `PORT` (`SWITCH_PORT`, 8080, 1–65535), `WORKERS` (`SWITCH_WORKERS`, 10, 1–12), `CACHE_TTL_SECONDS` (`SWITCH_CACHE_TTL_SECONDS`, 3600, 0–604800), `DAILY_AT` (`SWITCH_DAILY_AT`, `"09:00"`, επικυρωμένο `HH:MM`, αλλιώς `"09:00"` με προειδοποίηση), `CATALOG_EVERY_DAYS` (`SWITCH_CATALOG_EVERY_DAYS`, 7, 1–365), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (strings, κενά αν λείπουν). Σβήνονται: `DEFAULT_HOST`, `DEFAULT_PORT`, `DEFAULT_WORKERS`, `DEFAULT_CACHE_TTL_SECONDS`, `DEFAULT_CATALOG_HOURS`, `DEFAULT_PRICE_MINUTES`, `DEFAULT_AUTO_WATCH`, `DEFAULT_AUTO_CATALOG`, `DEFAULT_STORES_CHECKED`. Όλες οι χρήσεις τους μεταφέρονται στα νέα ονόματα.
- Produces (`providers.py`): `load_ai_runtime_settings()` διαβάζει μόνο `SWITCH_AI_MODELS` (ή το παλιό `SWITCH_AI_MODEL`) και `SWITCH_AI_ENABLED`, χωρίς πρόσβαση στη βάση.
- Produces (`state.RUNTIME_STATE`): χωρίς `auto_watch_enabled`, `auto_catalog_enabled`, `cache_ttl_seconds`, `next_catalog_run`, `next_prices_run`. Ο κώδικας που τα διάβαζε χρησιμοποιεί `config.CACHE_TTL_SECONDS`.
- CLI που μένει: `--only-prices`, `--only-catalog`, `--run-ai-evals`, `--fb-login`, `--profile-login`, `--visible`, `--check-game`, `--check-store`. Σβήνονται: `--no-scheduler`, `--auto-watch`, `--auto-catalog`, `--catalog-hours`, `--price-minutes`, `--cache-ttl`, `--host`, `--port`, `--workers`. Τα `--daily`, `--install-timer` και `--telegram-test` έρχονται στα Tasks 2–3.

- [ ] **Step 1: Tests (`tests/test_config.py`)**
  - `test_env_int_bounds`: με `monkeypatch.setenv("X","50")`, `env_int("X",10,1,12) == 12`. Με `"abc"` δίνει `10`. Χωρίς τη μεταβλητή δίνει `10`.
  - `test_daily_at_validation`: `config.parse_daily_at("07:30") == "07:30"`, `parse_daily_at("25:00") == "09:00"`, `parse_daily_at("") == "09:00"`.
  - `test_ai_settings_from_env_only` (με `tmp_db`): βάλε `SWITCH_AI_MODELS="groq:x"` και `SWITCH_AI_ENABLED="0"`, κάλεσε `load_ai_runtime_settings()`, και τότε `AI_RUNTIME["model"] == "groq:x"` και `AI_RUNTIME["enabled"] is False`.
  - `test_init_db_drops_ai_runtime_settings` (με `tmp_db`, όπου ο πίνακας υπάρχει): μετά το `init_db` ο πίνακας δεν υπάρχει στο `sqlite_master`.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση.** Πρόσθεσε `parse_daily_at(value: str) -> str` στο `config.py`. Με grep στο `switch_watch/` για κάθε όνομα που σβήνεται, ώστε να μη μείνει καμία αναφορά.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass. `$PY SwitchExclusiveGames_freellmapi.py --help` → δεν δείχνει κανένα από τα σβησμένα flags. `$PY -m compileall -q switch_watch` → σιωπηλό.
- [ ] **Step 5: Commit** `refactor: .env is the single source of settings; drop UI scheduler and setting flags`

### Task 2: Κλείδωμα μεταξύ processes, `--daily`, `--install-timer`

**Files:**
- Create: `switch_watch/runlock.py`, `switch_watch/schedule.py`
- Modify: `switch_watch/watcher.py`, `switch_watch/__main__.py`, `.gitignore` (`.switch-watch.lock`)
- Test: `tests/test_daily.py`

**Interfaces:**
- Consumes: Task 1 `config.DAILY_AT`, `config.CATALOG_EVERY_DAYS`.
- Produces (`runlock.py`): `class RunBusy(Exception)`, `run_lock(path: str = LOCK_PATH, wait_seconds: float = 0) -> ContextManager[None]`. Παίρνει `fcntl.flock(LOCK_EX)`. Με `wait_seconds=0` δεν περιμένει και ρίχνει `RunBusy` αν το lock είναι πιασμένο. Με >0 δοκιμάζει ξανά κάθε 5 δευτ. μέχρι το όριο, μετά `RunBusy`. `LOCK_PATH = <repo>/.switch-watch.lock`.
- Produces (`schedule.py`): `next_run(now: datetime, daily_at: str) -> datetime` (τοπική ώρα), `timer_units(repo: str, python: str, daily_at: str) -> tuple[str, str]` (κείμενα service και timer), `install_timer() -> int` (γράφει στο `~/.config/systemd/user/`, τρέχει `systemctl --user daemon-reload` και `enable --now switch-watch.timer`, τυπώνει `list-timers`, επιστρέφει exit code).
- Produces (`watcher.py`): `run_daily(notify: Callable[[], int] | None = None) -> None`. Βήματα 1–3 του design §2. Το `notify` είναι hook για το Task 3 και η default τιμή του είναι `None`. Τα `run_parallel_price_watcher`, `run_catalog_scrape` και το νέο `run_watchlist_check(force_refresh: bool) -> None` (που καλείται και από το `POST /api/check` στο Task 4) τρέχουν μέσα σε `run_lock`.
- CLI: `--daily` → `run_lock(wait_seconds=7200)` + `run_daily`. Σε `RunBusy` ή εξαίρεση δίνει exit 1. `--install-timer` → `install_timer()`.

- [ ] **Step 1: Tests (`tests/test_daily.py`)**
  - `test_lock_is_exclusive_across_processes`: ένα subprocess (`$PY -c` με `run_lock` και `sleep 3`) κρατά το lock σε `tmp_path/l.lock`. Στο parent, `run_lock(path, wait_seconds=0)` → `RunBusy`. Μετά το τέλος του subprocess το lock πιάνεται κανονικά.
  - `test_next_run`: `next_run(datetime(2026,12,11,8,0), "09:00") == datetime(2026,12,11,9,0)`. `next_run(datetime(2026,12,11,9,0), "09:00") == datetime(2026,12,12,9,0)`.
  - `test_timer_units`: το timer περιέχει `OnCalendar=*-*-* 07:30:00` και `Persistent=true`. Το service περιέχει `Type=oneshot`, `WorkingDirectory=<repo>` και `ExecStart=<python> <repo>/SwitchExclusiveGames_freellmapi.py --daily`.
  - `test_run_daily_refreshes_stale_catalog` (με `tmp_db`, monkeypatch στα `watcher.run_catalog_scrape` και `watcher.run_parallel_price_watcher` ώστε να καταγράφουν κλήσεις): με `last_catalog_run` πριν από 8 μέρες καλείται ο κατάλογος και μετά οι τιμές με `scope="wanted", force_refresh=True`. Με `last_catalog_run` πριν από 1 μέρα καλούνται μόνο οι τιμές. Το `notify` καλείται μία φορά.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση.**
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass. **Μην** τρέξεις `--install-timer` ή `--daily` εδώ· αυτό γίνεται στο Task 6.
- [ ] **Step 5: Commit** `feat: daily watchlist run with cross-process lock and systemd timer installer`

### Task 3: Telegram

**Review:** per-task — persisted format (`telegram_notifications`) + secret handling

**Files:**
- Create: `switch_watch/telegram.py`
- Modify: `switch_watch/db.py` (πίνακας και index του design §3 στο `SCHEMA_SQL`), `switch_watch/__main__.py` (`--telegram-test`, σύνδεση `notify=telegram.notify_targets_hit` στο `--daily`)
- Test: `tests/test_telegram.py`

**Interfaces:**
- Consumes: Task 1 `config.TELEGRAM_BOT_TOKEN`, `config.TELEGRAM_CHAT_ID`. Task 2 `watcher.run_daily(notify=…)`.
- Produces: `telegram.is_configured() -> bool`, `telegram.send_message(text: str) -> bool`, `telegram.notify_targets_hit(send: Callable[[str], bool] = send_message) -> int`, `telegram.format_hits(title: str, target: float, hits: list[dict]) -> str` (κάθε `hit = {store, condition, price, url}`). Το `run_daily` στέλνει μήνυμα αποτυχίας μέσω `send_message` αν `is_configured()`.

- [ ] **Step 1: Tests (`tests/test_telegram.py`)**, με `tmp_db`, βάση με 1 game `wanted` και στόχο 40, 2 stores, ψεύτικο `send` που καταγράφει κείμενα και επιστρέφει `True`:
  - `test_hit_below_target_sends_one_message_per_game`: listings Vinted 37.84 και Skroutz 39.90 (found) → 1 μήνυμα που περιέχει «37,84 €» πριν από «39,90 €», και 2 γραμμές στο `telegram_notifications`.
  - `test_price_equal_target_notifies`: τιμή 40.00 → 1 μήνυμα.
  - `test_no_repeat_same_price`: δεύτερη κλήση χωρίς αλλαγές → 0 μηνύματα.
  - `test_repeat_only_on_lower_price`: Vinted πέφτει στα 35 → 1 μήνυμα μόνο με το Vinted.
  - `test_ignores_owned_none_and_missing_target`: owned με στόχο, none με στόχο, wanted χωρίς στόχο → 0.
  - `test_ignores_not_found_listings`: `last_status='error'` με τιμή 30 → 0.
  - `test_failed_send_records_nothing`: `send` επιστρέφει `False` → 0 γραμμές στον πίνακα, και η επόμενη κλήση με επιτυχές `send` στέλνει.
  - `test_html_escaped`: τίτλος αγγελίας ή κατάστημα με `<b>&` → εμφανίζεται ως `&lt;b&gt;&amp;`.
  - `test_error_output_hides_token`: `send_message` με monkeypatched `urllib.request.urlopen` που ρίχνει `HTTPError` με body `{"ok":false,"description":"Unauthorized"}`. Το `capsys` περιέχει «Unauthorized» και **όχι** το token (`"123:SECRET"`).
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση** κατά το design §3. Το `send_message` στέλνει JSON στο `https://api.telegram.org/bot{token}/sendMessage` με `{"chat_id", "text", "parse_mode":"HTML", "link_preview_options":{"is_disabled":true}}`, timeout 15. Όταν δεν είναι ρυθμισμένο επιστρέφει `False` και τυπώνει μία γραμμή. Το `--telegram-test` δίνει exit 0 ή 1.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass.
- [ ] **Step 5: Commit** `feat: Telegram notifications when a watched game hits its target`

### Task 4: JSON API και σβήσιμο του παλιού UI backend

**Files:**
- Modify: `switch_watch/web/server.py`, `switch_watch/web/queries.py`, `switch_watch/watcher.py` (σβήσιμο `run_queue_price_watcher`, `execute_pair_tasks` αν δεν χρησιμοποιείται αλλού), `switch_watch/ai/evals.py` (σβήσιμο `start_ai_eval_thread`)
- Delete: `switch_watch/web/render.py`
- Test: `tests/test_api.py`, ενημέρωση `tests/test_server.py`, `tests/test_images.py` όπου χρειάζεται

**Interfaces:**
- Consumes: Task 2 `watcher.run_watchlist_check(force_refresh)`, `runlock.RunBusy`, `schedule.next_run`. Task 3 `telegram.notify_targets_hit`.
- Produces (`queries.py`): `summary() -> dict`, `list_games() -> list[dict]`, `game_detail(game_id: int) -> dict | None`, `update_game(game_id: int, status: str | None, target_price: float | None, set_target: bool) -> dict | None` (ρίχνει `ValueError` σε άκυρη είσοδο), `build_export_csv() -> str` (πάνω στο `list_games`). Σχήματα JSON: ακριβώς όπως στον πίνακα του design §4. Σβήνονται: `fetch_games_with_stores`, `fetch_game_detail_and_history`, `save_user_item`, `bulk_update_user_items`, `fetch_all_stores`, `format_cache_age`.
- Produces (`server.py`): ακριβώς τα routes του design §4. Το `STATIC_TYPES` γίνεται `{"index.html","app.js","app.css"}`. Το `POST /api/check` τρέχει `run_watchlist_check(force_refresh=False)` και μετά `notify_targets_hit()` σε thread, μέσα σε `run_lock(wait_seconds=0)`. Σε `RunBusy` δίνει 409 `{"ok":false,"message":"Τρέχει ήδη έλεγχος"}`.

- [ ] **Step 1: Tests (`tests/test_api.py`)**, με πραγματικό `ThreadingHTTPServer` σε port 0. Νέο fixture `small_db` στο `tests/conftest.py`, που χρησιμοποιεί και το Task 5: προσωρινή βάση από `init_db` με τα 10 καταστήματα και 2 games. Το πρώτο είναι `wanted` με στόχο 60, listings Skroutz 56.23 νέο και Vendora 95 μεταχ., ιστορικό 3 εγγραφών και περιγραφή. Το δεύτερο δεν έχει τίποτα. Κάνει `monkeypatch.chdir` και επιστρέφει τα ids τους. Το `test_list_games_fast` χρησιμοποιεί το `tmp_db`, δηλαδή αντίγραφο της πραγματικής βάσης με 196 games.
  - `test_summary`: `owned`, `total`, `watching == 1`, `below_target == 1`, `watchlist_cost == 56.23`, `next_check` ISO string.
  - `test_list_games_shape`: κάθε στοιχείο έχει τα κλειδιά του design. Για το πρώτο: `best_new == {"price":56.23,"store":"Skroutz","trend":…}` και `below_target is True`.
  - `test_game_detail`: `listings` σε αύξουσα τιμή, `history` με 3 εγγραφές, `lowest_ever == 56.23`. Άγνωστο id → 404.
  - `test_update_target_makes_wanted`: POST `{"target_price": 50}` σε παιχνίδι `none` → `status == "wanted"`.
  - `test_update_rejects_bad_input`: `{"status":"x"}`, `{"target_price":"abc"}`, `{"target_price":-5}` → 400, η βάση αμετάβλητη.
  - `test_owned_target_ignored`: owned με στόχο πάνω από την τιμή → `below_target is False` και δεν μετρά στο `summary`.
  - `test_check_conflict_returns_409`: κράτα `run_lock` στο ίδιο path από το test → `POST /api/check` → 409.
  - `test_removed_routes_404`: `/api/ai-status`, `/api/history?game_id=1`, `POST /api/bulk-update` → 404.
  - `test_list_games_fast`: με τη βάση του `tmp_db` (196 games) το `list_games()` τρέχει σε < 0.3 s.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση.** Βεβαιώσου με grep ότι δεν μένει καμία αναφορά στα σβησμένα ονόματα στο `switch_watch/` και στο `tests/`.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass.
- [ ] **Step 5: Commit** `feat: JSON API for the collection UI; remove legacy UI backend`

### Task 5: Νέα σελίδα (`index.html`, `app.js`, `app.css`)

**Files:**
- Create: `switch_watch/web/static/index.html`
- Modify (ξαναγράφονται): `switch_watch/web/static/app.js`, `switch_watch/web/static/app.css`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: Task 4 API (μόνο αυτό, κανένα άλλο endpoint).
- Produces: η σελίδα του design §5. Το mockup αναφοράς είναι το `.superpowers/brainstorm/1073742500-1796945699/content/layout-v3.html`.

- [ ] **Step 1: Tests (`tests/test_ui.py`)**, με Playwright headless (`chromium`) και τον server σε port 0 πάνω στο `small_db` του Task 4. Καταγράφεται κάθε `pageerror` και `console` error, και κάθε test τελειώνει με `assert errors == []`:
  - `test_list_and_tabs`: φορτώνει. Η μπάρα δείχνει «/ 196» ή το σύνολο του fixture. Η καρτέλα «Παρακολουθώ» δείχνει 1 γραμμή, η «Όλα» όλες.
  - `test_search_filters`: γράφεις ένα κομμάτι του τίτλου → μένει 1 γραμμή.
  - `test_panel_with_history`: κλικ στη γραμμή → `role=dialog` ορατό, περιγραφή, ένα `<svg>` με ≥1 `polyline` ή `path` ανά κατάστημα και πίνακας τιμών με «56,23 €» πρώτο. `Esc` κλείνει και η εστίαση επιστρέφει στη γραμμή.
  - `test_panel_without_history`: στο δεύτερο παιχνίδι εμφανίζεται «Δεν υπάρχει ιστορικό ακόμα».
  - `test_set_target_and_watch`: στο πάνελ βάζεις στόχο 50 + Enter → το `GET /api/games/<id>` δίνει `target_price == 50` και `status == "wanted"`. Το «✓ Το έχω» → `status == "owned"`.
  - `test_mobile_panel_fullscreen`: viewport 390×844, το πάνελ ανοίγει με πλάτος ≥ 380px.
  - `test_no_settings_in_ui`: η σελίδα δεν περιέχει τις λέξεις «AI», «API key», «Auto-Watch», «Ρυθμίσεις».
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση** κατά το design §5. Γράφημα: SVG, step-γραμμές ανά (κατάστημα, κατάσταση), διακεκομμένες για μεταχειρισμένα, γραμμή στόχου, διαστήματα 1Μ/3Μ/1Χ/Όλα, υπόμνημα και «χαμηλότερη ποτέ». Ποσά σε μορφή `56,23 €` (`Intl.NumberFormat('el-GR',{style:'currency',currency:'EUR'})`). Καρτέλα και ταξινόμηση στο `localStorage`.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass. Μετά, server πάνω σε **αντίγραφο** της πραγματικής βάσης (`mkdir -p /tmp/ui && cp $ROOT/nswitchex_normalized.db /tmp/ui/ && cd /tmp/ui && $PY $ROOT/SwitchExclusiveGames_freellmapi.py` με `SWITCH_PORT=8097`) και screenshots desktop 1440×900 και κινητού 390×844, με ανοιχτό πάνελ για το Link's Awakening. Αποθήκευσέ τα στο `/tmp/ui/*.png` και ανάφερέ τα στο report.
- [ ] **Step 5: Commit** `feat: collection UI — top bar, cover list, side panel with price history`

### Task 6 (controller): Ενεργοποίηση και ζωντανός έλεγχος

- [ ] **Step 1:** Ενημέρωση του `.env.example` με τις μεταβλητές του design §1 (με σχόλια) και commit.
- [ ] **Step 2:** Ο χρήστης δημιουργεί bot στον @BotFather και βάζει `TELEGRAM_BOT_TOKEN` και `TELEGRAM_CHAT_ID` στο `.env`. Για το chat id: στέλνει ένα μήνυμα στο bot και ο controller διαβάζει το `getUpdates`. `--telegram-test` → μήνυμα στο κινητό του.
- [ ] **Step 3:** `--install-timer` → `systemctl --user list-timers switch-watch.timer` δείχνει επόμενη εκτέλεση στις 09:00.
- [ ] **Step 4:** Για δοκιμή, βάζει στόχο σε δύο Zelda λίγο πάνω από την τρέχουσα τιμή, και τρέχει `systemctl --user start switch-watch.service` → έρχεται ένα μήνυμα ανά παιχνίδι. Ένα δεύτερο start δεν στέλνει τίποτα (μη-επανάληψη). `journalctl --user -u switch-watch` χωρίς σφάλματα.
- [ ] **Step 5:** Το UI στην πραγματική βάση, έλεγχος με το μάτι σε desktop και κινητό.
