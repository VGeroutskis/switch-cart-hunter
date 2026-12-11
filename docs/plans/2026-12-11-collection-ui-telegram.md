# Switch Cart Hunter v2: UI συλλογής, Telegram, scheduler, wizard, Docker, open source: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Εφαρμογή που τρέχει σε Docker ή native σε Linux, ξεκινά με άδεια βάση, στήνεται από wizard στον browser και έχει UI «μπάρα, λίστα, πλαϊνό πάνελ» χωρίς ρυθμίσεις. Έχει ημερήσιο έλεγχο της watchlist μέσα στην εφαρμογή, ειδοποιήσεις Telegram όταν μια τιμή πιάσει τον στόχο, και είναι έτοιμη για δημόσιο repo.

**Architecture:** Ένας φάκελος δεδομένων (`SWITCH_DATA_DIR`) με `.env`, βάση και profile. Το `.env` είναι η μόνη πηγή ρυθμίσεων. Ο server δίνει JSON API, στατική σελίδα και wizard (μόνο όσο λείπει το `.env`), με Host allowlist και CSRF έλεγχο. Ένα thread scheduler και ένα κλείδωμα αρχείου συντονίζουν όλες τις σαρώσεις. Το `telegram.py` στέλνει ειδοποιήσεις με κανόνα μη-επανάληψης.

**Tech Stack:** Python ≥3.12 stdlib (http.server, sqlite3, urllib, fcntl, threading), Playwright 1.65.3, BeautifulSoup, pydantic-ai, vanilla HTML/CSS/JS, Docker (Playwright Python image).

**Spec:** `docs/specs/2026-12-11-collection-ui-telegram-design.md`

## Global Constraints

- Εντολές από τη ρίζα του repo. `PY=<pipenv venv>/bin/python` (`pipenv --py`). Tests: `$PY -m pytest -q`.
- **Τα tests δεν διαβάζουν τη βάση του χρήστη.** Από το Task 1 κάθε test χρησιμοποιεί συνθετικές βάσεις σε `tmp_path`.
- Ποτέ κώδικας πάνω στο `data/` ή στο `nswitchex_normalized.db` του χρήστη. Μόνο ο controller στο Task 9.
- Καμία νέα runtime εξάρτηση. Ο κώδικας τρέχει σε Python ≥3.12.
- Καμία ρύθμιση στο UI μετά τον wizard. Το `.env` είναι η μόνη πηγή.
- Tokens και κλειδιά δεν εμφανίζονται ποτέ σε log, απάντηση API, test output, image ή git.
- Host allowlist: `localhost`, `127.0.0.1`, `[::1]` και ό,τι είναι στο `SWITCH_ALLOWED_HOSTS`. Κάθε άλλο → 403.
- Ελληνικά σε UI, wizard και μηνύματα.
- Commits μόνο με τα αρχεία του task, κατά path.

## Review Focus

1. **Wizard μετά τη δημιουργία `.env`:** τα `GET /setup` και `POST /api/setup/save` δίνουν 404 και το `.env` δεν αλλάζει. Test στο Task 5 (`test_setup_disabled_after_env_exists`).
2. **DNS rebinding / άλλο Host:** αίτημα με `Host: evil.example` → 403 σε όλα τα routes. Test στο Task 4 (`test_foreign_host_rejected`).
3. **Τιμή ίση με τον στόχο, αγγελία που ξαναμπαίνει, αποτυχία αποστολής:** στέλνει, στέλνει, δεν καταγράφει. Tests στο Task 3.
4. **Εφαρμογή κλειστή στην ώρα του ελέγχου:** τρέχει μία φορά στην εκκίνηση (catch-up) και όχι δεύτερη. Test στο Task 2 (`test_catch_up_runs_once`).
5. **Πρώτη εκκίνηση με άδεια βάση στο Docker:** wizard → κατάλογος → λίστα, χωρίς σφάλμα δικαιωμάτων στο `/data`. Έλεγχος στο Task 7 και στο Task 9.

---

### Task 1: Φάκελος δεδομένων, `.env` ως μόνη πηγή, καθάρισμα CLI και scheduler, συνθετικά fixtures

**Review:** per-task — persisted format (DROP TABLE, νέες διαδρομές δεδομένων)

**Step 0 (πρώτο commit του task): μετονομασία πακέτου.** `git mv switch_watch switch_cart_hunter`, και όλα τα imports και οι αναφορές σε `switch_watch` μέσα σε `switch_cart_hunter/`, `tests/`, `.env.example` γίνονται `switch_cart_hunter`. Επαλήθευση: `git grep -n switch_watch -- ':!docs'` κενό, `$PY -m switch_cart_hunter --help` δουλεύει, `$PY -m pytest -q` περνά. Commit `refactor: rename package to switch_cart_hunter`. Τα υπόλοιπα βήματα του task γίνονται πάνω στο νέο όνομα.

**Files:**
- Modify: `switch_cart_hunter/config.py`, `switch_cart_hunter/state.py`, `switch_cart_hunter/db.py`, `switch_cart_hunter/ai/providers.py`, `switch_cart_hunter/ai/retrieval.py`, `switch_cart_hunter/__main__.py`, `switch_cart_hunter/watcher.py`, `switch_cart_hunter/web/server.py` (μόνο `run_ui_server` χωρίς παραμέτρους scheduler, σβήσιμο `/api/ai-settings` και `/api/auto-watch`), `.gitignore` (`data/`), `Pipfile` (`python_version = "3.12"`)
- Modify: `tests/conftest.py`: το `tmp_db` γίνεται `synthetic_db` (βάση από `init_db` σε `tmp_path` με 10 καταστήματα και N συνθετικά games), και όλα τα tests που χρησιμοποιούσαν `tmp_db` μεταφέρονται σε αυτό
- Test: `tests/test_config.py`

**Interfaces:**
- Produces (`config.py`):
  - `DATA_DIR` (`SWITCH_DATA_DIR` από το περιβάλλον, default `<repo>/data`, δημιουργείται αν λείπει), `ENV_PATH`, `DB_PATH` (`switch.db`), `PROFILE_DIR` (`profile/`), `LOCK_PATH` (`.run.lock`).
  - `load_env() -> bool`: φορτώνει το `ENV_PATH` στο `os.environ` χωρίς να σβήνει υπάρχουσες μεταβλητές OS, και επιστρέφει αν υπήρχε.
  - `reload() -> None`: ξαναϋπολογίζει όλες τις σταθερές από το περιβάλλον.
  - `env_int(name, default, lo, hi) -> int`, `parse_daily_at(value) -> str` (`HH:MM`, αλλιώς `"09:00"`).
  - Σταθερές: `HOST`, `PORT`, `WORKERS`, `CACHE_TTL_SECONDS`, `DAILY_AT`, `CATALOG_EVERY_DAYS`, `ALLOWED_HOSTS: frozenset[str]`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, defaults όπως στο design §1.
  - Σβήνονται: `DB_NAME`, `USER_DATA_DIR`, `_load_project_dotenv`, `DEFAULT_HOST`, `DEFAULT_PORT`, `DEFAULT_WORKERS`, `DEFAULT_CACHE_TTL_SECONDS`, `DEFAULT_CATALOG_HOURS`, `DEFAULT_PRICE_MINUTES`, `DEFAULT_AUTO_WATCH`, `DEFAULT_AUTO_CATALOG`, `DEFAULT_STORES_CHECKED`. Όλες οι χρήσεις μεταφέρονται.
  - **Οι σταθερές διαβάζονται ως `config.X` τη στιγμή της χρήσης, όχι με `from config import X`**, ώστε το `reload()` να ισχύει παντού.
- Produces (`providers.load_ai_runtime_settings`): μόνο από το περιβάλλον, χωρίς βάση. Το migration κάνει `DROP TABLE IF EXISTS ai_runtime_settings`.
- CLI που μένει: `--only-prices`, `--only-catalog`, `--run-ai-evals`, `--fb-login`, `--profile-login`, `--visible`, `--check-game`, `--check-store`. Σβήνονται τα setting-flags του design §1, ο `scheduler_loop` και τα `RUNTIME_STATE["auto_*"]`, `cache_ttl_seconds`, `next_*`.

- [ ] **Step 1: Tests (`tests/test_config.py`)**
  - `test_data_dir_paths(tmp_path, monkeypatch)`: `SWITCH_DATA_DIR=tmp_path`, `config.reload()` → `DB_PATH == tmp_path/"switch.db"`, `PROFILE_DIR == tmp_path/"profile"`, `ENV_PATH == tmp_path/".env"`.
  - `test_load_env_does_not_override_os(tmp_path, monkeypatch)`: `.env` με `SWITCH_PORT=9000`, OS `SWITCH_PORT=7000` → μετά από `load_env()` + `reload()` το `PORT == 7000`.
  - `test_env_int_bounds` και `test_parse_daily_at`, με τις τιμές του προηγούμενου πλάνου.
  - `test_allowed_hosts`: `SWITCH_ALLOWED_HOSTS="nas.local, foo"` → `{"localhost","127.0.0.1","[::1]","nas.local","foo"}`.
  - `test_ai_settings_from_env_only` και `test_init_db_drops_ai_runtime_settings` (στο `synthetic_db`).
  - `test_init_db_creates_empty_db(tmp_path)`: νέα βάση → 10 καταστήματα, 0 games.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση.** Με grep για κάθε όνομα που σβήνεται, ώστε να μη μείνει καμία αναφορά. Το `test_list_games_fast` (Task 4) θα χρειαστεί 196 συνθετικά games, οπότε το fixture παίρνει παράμετρο `n_games`.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass σε **καθαρό clone χωρίς `data/` και χωρίς τη βάση του χρήστη**: `git stash -u` δεν χρειάζεται, αρκεί `SWITCH_DATA_DIR=$(mktemp -d) $PY -m pytest -q`. `--help` χωρίς τα σβησμένα flags.
- [ ] **Step 5: Commit** `refactor: data dir + .env as single source; drop setting flags, UI scheduler, ai_runtime_settings`

### Task 2: Κλείδωμα, `run_daily`, scheduler μέσα στην εφαρμογή, `--daily`

**Files:**
- Create: `switch_cart_hunter/runlock.py`, `switch_cart_hunter/schedule.py`
- Modify: `switch_cart_hunter/watcher.py`, `switch_cart_hunter/__main__.py`, `switch_cart_hunter/web/server.py` (εκκίνηση scheduler thread στο `run_ui_server`)
- Test: `tests/test_daily.py`

**Interfaces:**
- Consumes: Task 1 `config.LOCK_PATH`, `config.DAILY_AT`, `config.CATALOG_EVERY_DAYS`.
- Produces:
  - `runlock.RunBusy(Exception)`, `runlock.run_lock(path=None, wait_seconds: float = 0)`: context manager με `fcntl.flock(LOCK_EX|LOCK_NB)` και retry κάθε 5 δευτ. μέχρι το όριο.
  - `schedule.next_run(now: datetime, daily_at: str) -> datetime`, `schedule.last_scheduled(now, daily_at) -> datetime`, `schedule.should_catch_up(last_run_ts: float | None, now, daily_at) -> bool`, `schedule.start_scheduler(run: Callable[[], None], stop: threading.Event) -> threading.Thread` (έλεγχος κάθε 30 δευτ. Τρέχει το `run` όταν περάσει το `next_run`, και μία φορά στην εκκίνηση αν `should_catch_up`).
  - `watcher.run_daily(notify: Callable[[], int] | None = None) -> None` (design §4, μέσα σε `run_lock(wait_seconds=7200)`), ~~`watcher.run_watchlist_check`~~ (αφαιρέθηκε στο Task 4· ο έλεγχος της watchlist ξεκινά από το `POST /api/check` με `run_lock(wait_seconds=0)`). Τα `run_catalog_scrape` και `run_parallel_price_watcher` τρέχουν μέσα σε lock όταν καλούνται από το CLI.
  - CLI `--daily` → `run_daily`, exit 1 σε `RunBusy` ή εξαίρεση. Το `--profile-login` καλεί πρώτα `app_is_running(port: int) -> bool` (HTTP GET `http://127.0.0.1:<port>/`, timeout 2 δευτ., `True` σε οποιαδήποτε HTTP απάντηση). Αν τρέχει, τυπώνει το μήνυμα του design §4 και τερματίζει με exit 1. Μετά παίρνει `run_lock(wait_seconds=0)`, και σε `RunBusy` τυπώνει «Τρέχει σάρωση, δοκίμασε σε λίγο» με exit 1.
  - Test `test_profile_login_refuses_when_app_running`: ένας `ThreadingHTTPServer` σε port 0 → `app_is_running(port) is True`, και το `main()` με `--profile-login` και `SWITCH_PORT=<port>` κάνει exit 1 χωρίς να ανοίξει browser (monkeypatch στο `watcher.profile_login_flow` που αποτυγχάνει αν κληθεί). Χωρίς server → `app_is_running` επιστρέφει `False`.

- [ ] **Step 1: Tests (`tests/test_daily.py`)**
  - `test_lock_is_exclusive_across_processes`: όπως στο προηγούμενο πλάνο.
  - `test_next_run` / `test_last_scheduled`: `next_run(11/12 08:00, "09:00") == 11/12 09:00`, `next_run(11/12 09:00, "09:00") == 12/12 09:00`, `last_scheduled(11/12 08:00, "09:00") == 10/12 09:00`.
  - `test_catch_up_runs_once`: `should_catch_up(None, …) is True`. Με `last_run` μετά το `last_scheduled` → `False`. Με `start_scheduler` και ψεύτικο ρολόι (`schedule.now` monkeypatched) και `last_run` χθες στις 08:00 → το `run` καλείται ακριβώς 1 φορά στα πρώτα 2 ticks.
  - `test_run_daily_refreshes_stale_catalog`: όπως στο προηγούμενο πλάνο, στο `synthetic_db`.
- [ ] **Step 2–4:** Τρέξε (fail), υλοποίησε, `$PY -m pytest -q` → pass.
- [ ] **Step 5: Commit** `feat: in-app daily scheduler with catch-up and cross-process run lock`

### Task 3: Telegram

**Review:** per-task — persisted format + secret handling

**Files:**
- Create: `switch_cart_hunter/telegram.py`
- Modify: `switch_cart_hunter/db.py` (πίνακας και index του design §5), `switch_cart_hunter/__main__.py` (`--telegram-test`, `notify` στο `--daily` και στον scheduler)
- Test: `tests/test_telegram.py`

**Interfaces:**
- Consumes: Task 1 `config.TELEGRAM_*`. Task 2 `run_daily(notify=…)`.
- Produces: `is_configured() -> bool`, `send_message(text, token=None, chat_id=None) -> tuple[bool, str]` (ok και μήνυμα για τον χρήστη, χωρίς token), `find_chat_id(token) -> tuple[str | None, str]`, `format_hits(title, target, hits) -> str`, `notify_targets_hit(send=…) -> int`.

- [ ] **Step 1: Tests (`tests/test_telegram.py`)**, στο `synthetic_db` με ψεύτικο `send`:
  - `test_hit_below_target_sends_one_message_per_game`, `test_price_equal_target_notifies`, `test_no_repeat_same_price`, `test_repeat_only_on_lower_price_same_url`, `test_ignores_owned_none_and_missing_target`, `test_ignores_not_found_listings`, `test_failed_send_records_nothing`, `test_html_escaped`, `test_error_output_hides_token`: όπως στο προηγούμενο πλάνο.
  - `test_relisted_url_notifies_again`: έχει σταλεί URL A στα 37 €. Τώρα η γραμμή έχει URL B στα 38 € (≤ στόχου) → 1 μήνυμα.
  - `test_find_chat_id`: monkeypatched `urlopen` που επιστρέφει `{"ok":true,"result":[{"message":{"chat":{"id":123}}},{"message":{"chat":{"id":456}}}]}` → `"456"`. Με `result: []` → `None` και μήνυμα «Στείλε πρώτα ένα μήνυμα στο bot σου».
- [ ] **Step 2–4:** Τρέξε (fail), υλοποίησε (`POST https://api.telegram.org/bot{token}/sendMessage`, JSON, timeout 15, HTML escape με `html.escape`), `$PY -m pytest -q` → pass.
- [ ] **Step 5: Commit** `feat: Telegram notifications when a watched game hits its target`

### Task 4: JSON API, security middleware, αυτόματος κατάλογος στο πρώτο run, σβήσιμο παλιού backend

**Review:** per-task — security (Host allowlist, CSRF, input validation)

**Files:**
- Modify: `switch_cart_hunter/web/server.py`, `switch_cart_hunter/web/queries.py`, `switch_cart_hunter/watcher.py` (σβήσιμο `run_queue_price_watcher` και ό,τι μένει αχρησιμοποίητο), `switch_cart_hunter/ai/evals.py` (σβήσιμο `start_ai_eval_thread`)
- Delete: `switch_cart_hunter/web/render.py`
- Test: `tests/test_api.py`. Ενημέρωση των `tests/test_server.py` και `tests/test_images.py`.

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces (`queries.py`): `summary()`, `list_games()`, `game_detail(id)`, `update_game(id, status, target_price, set_target)` (`ValueError` σε άκυρη είσοδο), `build_export_csv()`. Σχήματα όπως στο design §6.
- Produces (`server.py`):
  - routes του design §6,
  - `_guard()` πριν από κάθε request: Host allowlist → 403. Για POST: `Content-Type` → 415, `Origin` ≠ `Host` → 403,
  - όταν λείπει το `.env`: `/` σερβίρει `setup.html` και κάθε άλλο `/api/*` (εκτός `/api/setup/*`) δίνει 503 `{"setup_required":true}`,
  - όταν υπάρχει `.env` και ο πίνακας `games` είναι άδειος, στην εκκίνηση ξεκινά thread καταλόγου (μέσα σε lock), και το `GET /api/check` αναφέρει `task:"catalog"`.

- [ ] **Step 1: Tests (`tests/test_api.py`)**, με server σε port 0 στο fixture `small_db` (2 games, όπως στο προηγούμενο πλάνο) και ένα `.env` στο `DATA_DIR`:
  - `test_summary`, `test_list_games_shape`, `test_game_detail`, `test_update_target_makes_wanted`, `test_update_rejects_bad_input`, `test_owned_target_ignored`, `test_check_conflict_returns_409`, `test_removed_routes_404`: όπως στο προηγούμενο πλάνο.
  - `test_list_games_fast`: `synthetic_db(n_games=196)` → `list_games()` < 0.3 s.
  - `test_foreign_host_rejected`: `Host: evil.example` σε `GET /api/games` και `GET /` → 403. Με `SWITCH_ALLOWED_HOSTS=nas.local` + `reload()` → `Host: nas.local` δίνει 200.
  - `test_post_requires_json_and_same_origin`: POST με `text/plain` → 415. Με `Origin: http://evil.example` → 403.
  - `test_setup_required_without_env`: χωρίς `.env` → `GET /api/games` δίνει 503 με `setup_required`, και το `GET /` περιέχει τον wizard.
  - `test_first_run_starts_catalog`: `.env` και 0 games, με monkeypatched `watcher.run_catalog_scrape` ώστε να καταγράφει την κλήση → μετά την εκκίνηση του server η κλήση έγινε μία φορά.
- [ ] **Step 2–4:** Τρέξε (fail), υλοποίησε, grep ότι δεν μένουν αναφορές σε σβησμένα ονόματα, `$PY -m pytest -q` → pass.
- [ ] **Step 5: Commit** `feat: JSON API with host/CSRF guards; first-run catalog; remove legacy UI backend`

### Task 5: Wizard πρώτης εκτέλεσης

**Review:** per-task — security + secrets (γράφει `.env`)

**Files:**
- Create: `switch_cart_hunter/setup_wizard.py`, `switch_cart_hunter/web/static/setup.html`, `switch_cart_hunter/web/static/setup.js` (μοιράζεται το `app.css`)
- Modify: `switch_cart_hunter/web/server.py` (routes `/api/setup/*`)
- Test: `tests/test_setup.py`

**Interfaces:**
- Consumes: Task 1 `config.ENV_PATH`, `config.reload()`. Task 3 `telegram.send_message`, `telegram.find_chat_id`. Task 4 `_guard`, setup mode.
- Produces (`setup_wizard.py`):
  - `ALLOWED_KEYS: dict[str, str]`: κλειδί → validator (`int_range`, `hhmm`, `tz`, `secret`, `url`, `models`).
  - `validate(payload: dict) -> dict[str, str]`: `ValueError` με ελληνικό μήνυμα. Απορρίπτει άγνωστα κλειδιά και τιμές με `\n`, `\r` ή `=` στο όνομα.
  - `render_env(values: dict) -> str`: με σχόλια ανά ενότητα, ίδια σειρά με το `.env.example`.
  - `write_env(values) -> None`: atomic, δηλαδή temp αρχείο, `os.chmod 0600` και `os.replace`. Αποτυγχάνει αν το `ENV_PATH` υπάρχει ήδη.
  - `test_ai_key(provider, key, base_url=None) -> tuple[bool, str]`: μία ελάχιστη κλήση. Το μήνυμα δεν περιέχει το κλειδί.
- Routes: `GET /api/setup/state`, `POST /api/setup/telegram/chat-id`, `POST /api/setup/telegram/test`, `POST /api/setup/ai/test`, `POST /api/setup/save`. Όλα δίνουν 404 όταν υπάρχει `.env`. Το `save` καλεί `write_env`, `config.load_env()`, `config.reload()` και `providers.load_ai_runtime_settings()`, ξεκινά τον scheduler και τον κατάλογο, και απαντά `{ok:true}`.
- Σελίδα: τα 6 βήματα του design §3 με όλο το κείμενο οδηγιών, links στα: https://t.me/BotFather, https://aistudio.google.com/apikey, https://console.groq.com/keys, https://openrouter.ai/keys, https://cloud.cerebras.ai, https://platform.openai.com/api-keys, https://console.anthropic.com. Κουμπιά «Πίσω / Επόμενο», δείκτης βήματος, κλειδιά σε `type=password` με «εμφάνιση». Μετά το save, redirect στο `/` (οθόνη προόδου καταλόγου).

- [ ] **Step 1: Tests (`tests/test_setup.py`)**, με server χωρίς `.env` σε `tmp_path`:
  - `test_state_needed`: `GET /api/setup/state` → `needed: true`, defaults με `SWITCH_DAILY_AT == "09:00"`.
  - `test_validate_rejects`: `{"SWITCH_PORT":"99999"}`, `{"SWITCH_DAILY_AT":"9am"}`, `{"FOO":"x"}`, `{"TELEGRAM_BOT_TOKEN":"a\nB=c"}` → `ValueError`.
  - `test_save_writes_env_0600_and_reloads`: POST save με Telegram και ένα κλειδί Groq → το αρχείο υπάρχει με mode `0o600`, περιέχει `SWITCH_AI_ENABLED=1`, `config.TELEGRAM_CHAT_ID` ενημερώθηκε, και το `GET /api/games` δεν δίνει πια 503.
  - `test_save_without_ai_disables_ai`: χωρίς κλειδί → `SWITCH_AI_ENABLED=0`.
  - `test_setup_disabled_after_env_exists`: μετά το save, `GET /api/setup/state` και δεύτερο `POST /api/setup/save` → 404, το `.env` αμετάβλητο (ίδιο hash).
  - `test_secrets_not_echoed`: καμία απάντηση setup δεν περιέχει το token ή το κλειδί που στάλθηκε, ούτε σε μήνυμα σφάλματος (ψεύτικο `urlopen` που αποτυγχάνει).
  - `test_wizard_page_smoke` (Playwright headless): η σελίδα φορτώνει χωρίς console errors, και τα 6 βήματα περνούν με «Επόμενο» χωρίς Telegram και AI. Το τελευταίο δείχνει την προειδοποίηση για AI και στη σύνοψη τα κλειδιά κρυμμένα.
- [ ] **Step 2–4:** Τρέξε (fail), υλοποίησε, `$PY -m pytest -q` → pass.
- [ ] **Step 5: Commit** `feat: first-run setup wizard that writes .env with guided instructions`

### Task 6: Νέα σελίδα (`index.html`, `app.js`, `app.css`)

**Files:**
- Create: `switch_cart_hunter/web/static/index.html`
- Modify (ξαναγράφονται): `switch_cart_hunter/web/static/app.js`, `switch_cart_hunter/web/static/app.css`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: Task 4 API, μόνο αυτό.
- Produces: η σελίδα του design §6 (mockup: `layout-v3`), συν η οθόνη προόδου καταλόγου όταν `catalog_ready == false`.

- [ ] **Step 1: Tests (`tests/test_ui.py`)**, Playwright headless στο `small_db` με `.env`: `test_list_and_tabs`, `test_search_filters`, `test_panel_with_history`, `test_panel_without_history`, `test_set_target_and_watch`, `test_mobile_panel_fullscreen`, `test_no_settings_in_ui`, όπως στο προηγούμενο πλάνο. Επιπλέον `test_catalog_progress_screen`: με 0 games και monkeypatched πρόοδο (`RUNTIME_STATE` task catalog 5/196) εμφανίζεται «Κατεβαίνει ο κατάλογος» και «5/196». Κάθε test τελειώνει με `errors == []`.
- [ ] **Step 2–4:** Τρέξε (fail), υλοποίησε, `$PY -m pytest -q` → pass. Screenshots desktop 1440×900 και κινητού 390×844, με ανοιχτό πάνελ, από server σε **αντίγραφο** της βάσης του χρήστη σε `/tmp/ui`, με `SWITCH_DATA_DIR=/tmp/ui` και ένα `.env` με `SWITCH_PORT=8097`. Αποθήκευση στο `/tmp/ui/*.png` και αναφορά στο report.
- [ ] **Step 5: Commit** `feat: collection UI — top bar, cover list, side panel with price history`

### Task 7: Docker

**Files:**
- Create: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `requirements.txt` (ίδιες ακριβείς εκδόσεις με το `Pipfile`), `.github/workflows/docker.yml`
- Test: `tests/test_docker_files.py` (στατικός έλεγχος)

**Interfaces:**
- Produces: image που τρέχει τον UI server ως non-root `app` (UID 1000), `ENV SWITCH_DATA_DIR=/data SWITCH_HOST=0.0.0.0`, `VOLUME /data`, `EXPOSE 8080`, `HEALTHCHECK` (curl ή python στο `/`). Το entrypoint περνά τα ορίσματα στο CLI. Compose όπως στο design §7.

- [ ] **Step 1: Test (`tests/test_docker_files.py`)**:
  - το compose δημοσιεύει **μόνο** `127.0.0.1:8080:8080` και έχει `image: ${SWITCH_IMAGE:-ghcr.io/…/switch-cart-hunter:latest}`, `build: .`, `./data:/data`, **χωρίς** `TZ` στο `environment` (έρχεται από το `.env`), `restart: unless-stopped` και `shm_size`,
  - το `.dockerignore` περιέχει `data/`, `.env`, `*.db*`, `.git`,
  - οι εκδόσεις στο `requirements.txt` ταιριάζουν με το `Pipfile`,
  - το workflow έχει jobs `test` και `image` με `needs: test`, `platforms: linux/amd64,linux/arm64`, `permissions` με `packages: write`, και trigger σε `push` στο `main` και σε tags `v*`.
  - Έλεγχος με απλό text/regex, χωρίς νέα εξάρτηση YAML.
- [ ] **Step 2: Υλοποίηση.** Διάλεξε το tag του Playwright image που ταιριάζει με `playwright==1.65.3`. Τρέξε `playwright install chromium` στο build.
- [ ] **Step 3: Επαλήθευση με πραγματικό Docker (δικό σου, με άδειο φάκελο):**
  ```bash
  docker compose build
  mkdir -p /tmp/dk-data && DATA=/tmp/dk-data docker compose -p switchtest run -d --service-ports -v /tmp/dk-data:/data app
  ```
  (ή ισοδύναμο `docker run` με `-v $(mktemp -d):/data -p 127.0.0.1:18080:8080`). Μετά:
  - `curl -s -H 'Host: localhost' http://127.0.0.1:18080/` περιέχει τον wizard,
  - `curl -s -H 'Host: evil.example' …` → 403,
  - `docker inspect --format '{{.State.Health.Status}}'` → `healthy`,
  - `ls -ln` στον φάκελο δεδομένων δείχνει αρχεία με UID 1000.

  Σταμάτα και σβήσε το container. **Μην** χρησιμοποιήσεις το `./data` του χρήστη. Σημείωση για Docker Desktop: ο φάκελος πρέπει να είναι σε shared path, π.χ. κάτω από το `$HOME`, όχι στο `/tmp`.
- [ ] **Step 3b: Pull-αλλιώς-build:** σε προσωρινό φάκελο με αντίγραφο του `docker-compose.yml` και `SWITCH_IMAGE=ghcr.io/nosuchowner<random πεζά ψηφία>/switch-cart-hunter:latest`, δηλαδή **έγκυρο** αλλά ανύπαρκτο όνομα (όχι `<…>` ή κεφαλαία, που είναι διαφορετική αποτυχία), το `docker compose up -d` πρέπει να **χτίσει** το image αντί να αποτύχει. Το output περιέχει `Building` ή `build`, και το container γίνεται healthy. Επιπλέον, το `docker compose config` με το **default** `image` του αρχείου περνά χωρίς σφάλμα. Μετά `docker compose down`.
- [ ] **Step 3c: Multi-arch build:** `docker buildx build --platform linux/amd64,linux/arm64 .` (χωρίς push) ολοκληρώνεται. Αν δεν υπάρχει QEMU/buildx στο μηχάνημα, γράψε στο report ότι δεν έγινε και γιατί.
- [ ] **Step 4: Commit** `feat: Docker image (GHCR with local-build fallback) and compose`

### Task 8: Open source: README, LICENSE, CONTRIBUTING, AGENTS, `.env.example`, καθάρισμα

**Files:**
- Create: `LICENSE` (MIT, κάτοχος από `git config user.name`, έτος 2026), `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `AGENTS.md`, `CLAUDE.md` (μόνο `@AGENTS.md`), `.github/pull_request_template.md`, `.github/ISSUE_TEMPLATE/bug_report.md`, `.github/ISSUE_TEMPLATE/feature_request.md`. Το περιεχόμενο ακολουθεί το design §8.
- Modify: `.env.example` (όλες οι μεταβλητές του design §1 με σχόλια, ίδια μορφή με το `render_env`), `docs/specs/*`, `docs/plans/*` (προσωπικές απόλυτες διαδρομές `/home/...` → `<repo>` / `<venv>`)
- Test: `tests/test_repo_hygiene.py`

**Interfaces:**
- Produces: README με όλες τις ενότητες του design §8, με εντολές που δοκιμάστηκαν στο Task 7 και ένα screenshot (`docs/screenshot.png` από το Task 6, πάνω σε συνθετικά ή δικά σου δεδομένα χωρίς προσωπικές σημειώσεις).

- [ ] **Step 1: Test (`tests/test_repo_hygiene.py`)**:
  - κανένα tracked αρχείο (`git ls-files`) δεν ταιριάζει με `*.db`, `.env`, `data/`, `profile/`,
  - κανένα tracked αρχείο δεν περιέχει απόλυτη προσωπική διαδρομή (regex `/home/[a-z]`, `/Users/[A-Za-z]`, `[A-Z]:\\\\Users`) ή patterns κλειδιών (`sk-[A-Za-z0-9]{20,}`, `AIza[0-9A-Za-z_-]{30,}`, `gsk_[A-Za-z0-9]{20,}`, `\d{8,10}:[A-Za-z0-9_-]{30,}` για token Telegram). Εξαίρεση μόνο το ίδιο το `tests/test_repo_hygiene.py` (ορίζει τα patterns).
  - υπάρχουν τα `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `AGENTS.md`, `CLAUDE.md` και το PR template. Το `CLAUDE.md` περιέχει `@AGENTS.md`. Το `AGENTS.md` αναφέρει `.env`, `data/`, `pytest` και «απόλυτ».
  - κάθε μεταβλητή που διαβάζει το `config.py` υπάρχει στο `.env.example`,
  - κάθε flag του `--help` αναφέρεται στο README.
- [ ] **Step 2: Υλοποίηση.** Έλεγχος ιστορικού: `git log --all -p | grep -E '<τα patterns>'` → κενό. Καταγράφεται στο report.
- [ ] **Step 3: Επαλήθευση:** `$PY -m pytest -q` → pass.
- [ ] **Step 4: Commit** `docs: README, license, contributing/security/agent rules, complete .env.example`

### Task 9 (controller): Μεταφορά των δεδομένων του χρήστη και ζωντανός έλεγχος

- [ ] **Step 1:** Μεταφορά: `nswitchex_normalized.db` → `data/switch.db`, `.playwright_profile/` → `data/profile/`, `.env` → `data/.env`. Επαλήθευση ότι το UI φορτώνει τη συλλογή, 196 games, 195 εικόνες.
- [ ] **Step 2:** `docker compose up -d --build` με το `./data` του χρήστη → `http://localhost:8080` δείχνει τη λίστα και το `healthy`. Μία σάρωση από το container (`docker compose run --rm app --check-game "The Legend of Zelda: Echoes of Wisdom" --check-store Skroutz`) → `found`. Αυτό επιβεβαιώνει ότι τα cookies του profile ισχύουν και από το container.
- [ ] **Step 3:** Wizard σε ξεχωριστό, άδειο φάκελο δεδομένων: περπάτημα και των 6 βημάτων και screenshots. Αν ο χρήστης δώσει token, γίνεται και «Βρες το chat id» και «Στείλε δοκιμαστικό».
- [ ] **Step 4:** Telegram στο κανονικό setup του χρήστη, με τις μεταβλητές στο `data/.env` και `--telegram-test`. Για δοκιμή, στόχος σε ένα Zelda λίγο πάνω από την τρέχουσα τιμή και `docker compose run --rm app --daily` → ένα μήνυμα. Δεύτερο τρέξιμο → κανένα.
- [ ] **Step 5:** Έλεγχος με το μάτι σε desktop και κινητό.
