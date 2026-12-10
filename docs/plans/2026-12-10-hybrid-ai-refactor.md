# Υβριδικό AI + σπάσιμο σε αρχεία + εικόνες στη SQLite: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Το price watcher να βρίσκει σωστές τιμές (φθηνότερη έγκυρη αγγελία Switch 1 ανά κατάστημα), με κώδικα σε πακέτο `switch_watch/` και εικόνες μέσα στη SQLite.

**Architecture:** Πρώτα μεταφέρεται ο κώδικας του `SwitchExclusiveGames_freellmapi.py` αυτούσιος σε πακέτο, με αποδεδειγμένα ίδιο HTML. Μετά: εικόνες σε πίνακα `game_images`, καθαρές συναρτήσεις τιμών και εξαγωγής υποψηφίων με offline fixtures, και νέα ροή `search_store` όπου ο κώδικας βγάζει links και τιμές και το AI μόνο ταξινομεί.

**Tech Stack:** Python 3.15 (pipenv venv), SQLite 3.54, Playwright 1.65.3, BeautifulSoup 4.15.0, pydantic-ai-slim 2.80.0, pydantic-evals 2.80.0, pytest.

**Spec:** `docs/specs/2026-12-10-hybrid-ai-refactor-design.md`

## Global Constraints

- Μεταβλητές για όλες τις εντολές: `ROOT=<repo>` και `PY=<venv>/bin/python` (το pipenv venv). Οι εντολές τρέχουν από το `$ROOT`, εκτός αν λένε αλλιώς. Το `.env` φορτώνεται από τον ίδιο τον κώδικα.
- **Ποτέ** μην τρέξεις κώδικα πάνω στο `nswitchex_normalized.db` της ρίζας. Tests και scripts δουλεύουν σε `tmp_path` ή σε αντίγραφο στο `/tmp`. Μόνο ο controller στο Task 7 αγγίζει την πραγματική βάση, μετά από backup.
- Καμία νέα runtime εξάρτηση. Dev: μόνο `pytest`.
- Τα CLI flags του `main()` και τα API endpoints του UI μένουν ίδια. Νέα: `--check-game`, `--check-store`, `GET /img/<game_id>`, `GET /static/<file>`. Αφαιρείται: `GET /images/...`.
- `MIN_VALID_PRICE_EUR = 8.0`, `MAX_VALID_PRICE_EUR = 250.0`, `MAX_DETAIL_CHECKS = 5`, ελάχιστη σχετικότητα `0.6`.
- Οι αλλαγές δεν παρακάμπτουν captcha, security check ή IP block.
- Κανένα API key σε log, test ή fixture.
- Οι commits γίνονται μόνο με τα αρχεία του task, κατά path (ποτέ `git add -A`).

## Review Focus

1. **Σελίδα αναζήτησης χωρίς αποτελέσματα ή με «0 results» και προτεινόμενα προϊόντα.** Πρέπει να δώσει `not_found`, όχι αποδοχή άσχετου προτεινόμενου. Test στο Task 4 (`test_irrelevant_candidates_filtered`) και στο Task 5 (`test_no_candidates_is_not_found`).
2. **Τίτλοι με σύμβολα και τόνους** (`Pokémon`, `™`, `:`, `–`). Το query και η σχετικότητα να δουλεύουν. Test στο Task 4 (`test_build_queries_cleans_symbols`, `test_relevance_accents`).
3. **Access wall στη σελίδα λεπτομέρειας** μετά από απόρριψη άλλων. Status `error`, όχι `not_found`. Test στο Task 5 (`test_wall_without_accept_is_error`).
4. **Δεύτερο τρέξιμο του migration εικόνων** ή βάση χωρίς φάκελο `images/`. Χωρίς σφάλμα και χωρίς απώλεια. Test στο Task 3 (`test_migration_idempotent`, `test_migration_missing_files`).
5. **Τιμή σε άλλο νόμισμα στο JSON-LD** (Vinted RON). Δεν γίνεται δεκτή ως EUR. Test στο Task 4 (`test_detail_price_vinted_ron_ignored`).

---

### Task 1: Πακέτο `switch_watch/` με αυτούσια μεταφορά κώδικα

**Files:**
- Create: `switch_watch/__init__.py` (κενό), `switch_watch/__main__.py`, `switch_watch/config.py`, `switch_watch/state.py`, `switch_watch/db.py`, `switch_watch/text.py`, `switch_watch/ai/__init__.py` (κενό), `switch_watch/ai/models.py`, `switch_watch/ai/providers.py`, `switch_watch/ai/retrieval.py`, `switch_watch/ai/listing.py`, `switch_watch/ai/discovery.py`, `switch_watch/ai/evals.py`, `switch_watch/catalog.py`, `switch_watch/stores/__init__.py` (κενό), `switch_watch/stores/search.py`, `switch_watch/watcher.py`, `switch_watch/web/__init__.py` (κενό), `switch_watch/web/queries.py`, `switch_watch/web/render.py`, `switch_watch/web/server.py`, `tests/__init__.py` (κενό), `tests/test_golden_html.py`, `tests/conftest.py`
- Modify: `SwitchExclusiveGames_freellmapi.py` (γίνεται launcher), `Pipfile`

**Interfaces:**
- Produces: όλα τα ονόματα του παλιού αρχείου, ίδια signatures, στα modules του πίνακα. `switch_watch.__main__.main()`. Fixture `tmp_db` στο `tests/conftest.py`: αντιγράφει το `nswitchex_normalized.db` σε `tmp_path`, κάνει `monkeypatch.chdir(tmp_path)` και επιστρέφει το path (το `DB_NAME` είναι σχετικό με το cwd).

Χάρτης (γραμμές του παλιού αρχείου, commit `33ae38a`):

| module | περιεχόμενο |
|---|---|
| `config.py` | 1–19 (όσα imports χρειάζεται), 22–66 dotenv, 107–173 σταθερές. Το `_load_project_dotenv` ψάχνει το `.env` στο `Path(__file__).resolve().parents[1]` αντί για τον φάκελο του script. |
| `state.py` | 175–198 locks + `RUNTIME_STATE`, 1494–1533 `utc_now*`, progress, `format_duration` |
| `ai/models.py` | 68–105 προαιρετικά imports, 255–323 μοντέλα + instructions |
| `ai/providers.py` | 204–253 και 326–606 (`ai_is_*`, αλυσίδα, rate limits, agents), 711–871 (`_run_async_sync`, `_run_ai_agent_sync`, `_safe_ai_exception_message`) |
| `ai/retrieval.py` | 608–708 (FTS, schema AI, embedder), 874–970, 973–1000 (`_save_ai_listing_evidence`) |
| `ai/listing.py` | 1005–1191 |
| `ai/evals.py` | 1194–1333 |
| `db.py` | 1335–1491 schema + `INITIAL_STORES` + `GENERAL_MARKETPLACES`, 1536–1648 σύνδεση, migrations, meta, cache, `get_or_create_id` |
| `text.py` | 1651–1689 `normalize_text`, `clean_listing_title`, `parse_date_string`, 2126–2177 τιμές |
| `catalog.py` | 1692–2023 |
| `stores/search.py` | 2026–2123, 2181–2738 |
| `watcher.py` | 2740–3222 |
| `web/queries.py` | 3225–3603 |
| `web/render.py` | 3606–5617 |
| `web/server.py` | 5620–5966 |
| `__main__.py` | 5969–6025 |

- [ ] **Step 1: Golden HTML του παλιού κώδικα, πριν από οποιαδήποτε αλλαγή**

```bash
mkdir -p /tmp/golden && cp $ROOT/nswitchex_normalized.db /tmp/golden/ && cd /tmp/golden && $PY -c "
import importlib.util
from datetime import datetime, timezone
spec=importlib.util.spec_from_file_location('old','$ROOT/SwitchExclusiveGames_freellmapi.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.utc_now = lambda: datetime(2026,12,10,12,0,tzinfo=timezone.utc)
open('golden.html','w').write(m.render_html(m.fetch_games_with_stores(), m.fetch_all_stores()))"; cd $ROOT
cp /tmp/golden/golden.html tests/fixtures/golden_before.html.local
```
Expected: αρχείο εκατοντάδων KB. Το `utc_now` παγώνει γιατί οι ηλικίες cache («1.2h») εξαρτώνται από την ώρα. Δεν γίνεται commit: πρόσθεσε `*.local` στο `.gitignore`.

- [ ] **Step 2: Γράψε `tests/test_golden_html.py::test_render_matches_golden`**: με το fixture `tmp_db` και `monkeypatch.setattr(switch_watch.state, "utc_now", lambda: datetime(2026,12,10,12,0,tzinfo=timezone.utc))` (οι καλούντες χρησιμοποιούν `state.utc_now()`, όχι αντίγραφο του ονόματος), `render_html(fetch_games_with_stores(), fetch_all_stores()) == open('tests/fixtures/golden_before.html.local').read()`. `pytest.skip` αν λείπει το golden αρχείο. Αν εμφανιστεί κι άλλη έξοδος που εξαρτάται από την ώρα, πάγωσέ τη με τον ίδιο τρόπο και στις δύο πλευρές.
- [ ] **Step 3: Τρέξε το, πρέπει να αποτύχει** με `ModuleNotFoundError: switch_watch`.
- [ ] **Step 4: Μετακίνησε τον κώδικα κατά τον χάρτη, αυτούσιο.** Κάθε module κάνει import από τα άλλα με `from switch_watch import db` κ.λπ. Πάρε `from x import name` μόνο για σταθερές. Τα module-level globals που αλλάζουν (`_AI_EMBEDDER`, `_AI_ASYNC_LOOP*`, `_LOGFIRE_CONFIGURED`, `AI_RUNTIME`, `RUNTIME_STATE`) ζουν μόνο στο module που τα ορίζει. Το `SwitchExclusiveGames_freellmapi.py` γίνεται:
  ```python
  from switch_watch.__main__ import main
  main()
  ```
  `Pipfile [packages]`: `pydantic-ai-slim = {version = "==2.80.0", extras = ["openai", "google", "groq"]}`, `pydantic-evals = "==2.80.0"`, `playwright = "==1.65.3"`, `beautifulsoup4 = "==4.15.0"`, `logfire-api = "==6.2.0"`. `[dev-packages]`: `pytest = "*"`. `[requires] python_version = "3.15"`. Εγκατάσταση του `pytest` με `pipenv install --dev pytest`.
- [ ] **Step 5: Επαλήθευση**
  Run: `$PY -m pytest tests/test_golden_html.py -q && $PY -m switch_watch --help && $PY SwitchExclusiveGames_freellmapi.py --help`
  Expected: `1 passed`, και τα δύο `--help` τυπώνουν τα ίδια flags με το baseline.
- [ ] **Step 6: Commit** `refactor: split monolith into switch_watch package`

### Task 2: Στατικά CSS/JS και template

**Files:**
- Create: `switch_watch/web/templates/index.html`, `switch_watch/web/static/app.css`, `switch_watch/web/static/app.js`
- Modify: `switch_watch/web/render.py`, `switch_watch/web/server.py`, `tests/test_golden_html.py`
- Create: `tests/test_server.py`

**Interfaces:**
- Consumes: Task 1 `render_html(games, all_stores) -> str`.
- Produces: `GET /static/app.css` (`text/css; charset=utf-8`), `GET /static/app.js` (`application/javascript; charset=utf-8`). Μόνο αυτά τα δύο ονόματα σερβίρονται (allowlist, όχι path από τον χρήστη).

- [ ] **Step 1: Test** `test_render_matches_golden_after_inlining`: πάρε το νέο HTML. Αντικατέστησε το `<link rel="stylesheet" href="/static/app.css">` με `<style>` + περιεχόμενο του `app.css` + `</style>`. Αντικατέστησε το `<script src="/static/app.js"></script>` με `<script>` + περιεχόμενο του `app.js` + `</script>`. Αντικατέστησε τη γραμμή `const STORES_MAP = JSON.parse(document.getElementById('stores-map').textContent);` με `const STORES_MAP = <json>;` και αφαίρεσε το block `<script type="application/json" id="stores-map">…</script>`. Το αποτέλεσμα πρέπει να ισούται με το golden. Αντικαθιστά το test του Task 1.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχει.**
- [ ] **Step 3: Υλοποίηση.** CSS από τις γρ. 3856–4809 του παλιού (μέσα στο `<style>`), JS από 5032–5615, με `{{`→`{` και `}}`→`}`. `STORES_MAP` όπως στο design §1. Το HTML σκελετό γίνεται `templates/index.html` με `string.Template` (`$placeholders`) ή μένει f-string στο `render.py`: διάλεξε το ένα. Οι στατικοί φάκελοι επιλύονται από `Path(__file__).parent`.
- [ ] **Step 4: Test** `tests/test_server.py::test_static_routes` με πραγματικό `ThreadingHTTPServer(("127.0.0.1", 0), CollectionHandler)` σε thread: `/static/app.css` → 200 και σωστό content-type. `/static/../db.py` → 404.
- [ ] **Step 5: Επαλήθευση:** `$PY -m pytest -q` → όλα pass. Μετά άνοιξε το UI από αντίγραφο της βάσης (`cd /tmp/golden && $PY $ROOT/SwitchExclusiveGames_freellmapi.py --no-scheduler --port 8091`) σε browser. Η σελίδα φορτώνει, φίλτρα και modal ιστορικού δουλεύουν, κανένα σφάλμα στην κονσόλα.
- [ ] **Step 6: Commit** `refactor: move UI css/js to static files`

### Task 3: Εικόνες στη SQLite

**Review:** per-task — data migration

**Files:**
- Modify: `switch_watch/db.py` (SCHEMA_SQL χωρίς `image_local_path`), `switch_watch/catalog.py` (και το upsert των games), `switch_watch/web/queries.py`, `switch_watch/web/render.py`, `switch_watch/web/server.py`, `switch_watch/config.py` (αφαίρεση `IMAGES_DIR`)
- Delete: `tests/test_golden_html.py`: η δουλειά του τελείωσε, και οι εικόνες αλλάζουν το HTML εκ σχεδιασμού.
- Test: `tests/test_images.py`

**Interfaces:**
- Produces (`db.py`): `migrate_images_to_db(conn: sqlite3.Connection, images_root: str = ".") -> int` (πόσες εισήχθησαν, καλείται από `init_db`), `save_game_image(conn, game_id: int, data: bytes, mime: str, source_url: str | None) -> None` (upsert), `has_game_image(conn, game_id: int) -> bool`, `load_game_image(conn, game_id: int) -> tuple[bytes, str] | None`. Το `fetch_games_with_stores` γυρίζει `has_image: bool` στη θέση του `image_local_path`.

- [ ] **Step 1: Tests** σε `tmp_path` (μετά από `monkeypatch.chdir(tmp_path)`). Φτιάξε βάση με το νέο `SCHEMA_SQL` και μετά `ALTER TABLE games ADD COLUMN image_local_path TEXT`, ώστε να μοιάζει με την παλιά. Βάλε 2 games (ο 1 με `image_local_path='images/a.jpg'` και αρχείο 2000 bytes, ο 2 χωρίς), 1 `user_collection`.
  - `test_migration_imports_and_drops_column`: επιστρέφει 1. `load_game_image` δίνει τα ίδια bytes και `image/jpeg`. Το `PRAGMA table_info(games)` δεν έχει `image_local_path`. Το `user_collection` είναι ίδιο.
  - `test_migration_idempotent`: δεύτερη κλήση → 0, χωρίς σφάλμα.
  - `test_migration_missing_files`: path που δεν υπάρχει → παραλείπεται, η στήλη αφαιρείται, κανένα σφάλμα.
  - `test_img_route`: server σε port 0 πάνω στη βάση. `/img/1` → 200, σωστά bytes, `Content-Type: image/jpeg`, `Cache-Control: max-age=86400`. `/img/2` → 404. `/img/abc` → 404. `/images/x.jpg` → 404.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση** κατά το design §2. Migration μέσα σε μία transaction (`BEGIN`…`COMMIT`). Σε σφάλμα γίνεται `ROLLBACK` και δεν γίνεται drop. Mime από κατάληξη: `.jpg/.jpeg→image/jpeg`, `.png→image/png`, `.webp→image/webp`. Το `download_image(page, image_url, slug)` γίνεται `download_image(page, conn, game_id, image_url) -> bool`: παραλείπει αν `has_game_image`, αλλιώς κατεβάζει και κάνει `save_game_image`. Mime από το header της απάντησης. Δεν γίνεται αποθήκευση αν `len(body) <= MIN_IMAGE_BYTES`. Στο `render.py`, `img_src = f"/img/{g['id']}" if g["has_image"] else (g["image_url"] or "")`. Το `ON DELETE CASCADE` χρειάζεται `PRAGMA foreign_keys=ON`, που υπάρχει ήδη στο `get_db_connection`: επιβεβαίωσέ το.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → pass. Μετά, σε αντίγραφο: `mkdir -p /tmp/imgcheck && cp nswitchex_normalized.db /tmp/imgcheck/ && ln -sfn $ROOT/images /tmp/imgcheck/images && cd /tmp/imgcheck && $PY -c "from switch_watch.db import init_db; init_db('nswitchex_normalized.db')" && sqlite3 nswitchex_normalized.db 'SELECT COUNT(*) FROM game_images'`, με `PYTHONPATH=$ROOT`. Expected: `195`. Το cwd είναι στο `/tmp/imgcheck`, γιατί κάποιες συναρτήσεις (π.χ. `rebuild_ai_indexes`) ανοίγουν το προεπιλεγμένο `DB_NAME` σχετικά με το cwd.
- [ ] **Step 5: Commit** `feat: store game images in sqlite`

### Task 4: Καθαρές συναρτήσεις τιμών, query και υποψηφίων

**Files:**
- Create: `switch_watch/stores/specs.py`, `switch_watch/stores/extract.py`, `tests/fixtures/*.html.gz`, `tests/fixtures/evidence.json`, `tests/make_fixtures.py`
- Modify: `switch_watch/text.py`
- Test: `tests/test_prices.py`, `tests/test_extract.py`

**Interfaces:**
- Produces (`text.py`): `extract_eur_prices(text: str, min_price: float = MIN_VALID_PRICE_EUR) -> list[float]` (νέα μορφή `150 00 €`), `verify_ai_price(ai_price: float | None, quote: str | None, detail_text: str) -> float | None` (κανόνας design §3 «ανεκτικός έλεγχος παραθέματος»).
- Produces (`stores/specs.py`): `@dataclass(frozen=True) class StoreSpec: name: str; search_url: str; listing_url_re: str | None; append_platform: bool; price_selectors: tuple[str, ...] = (); form_search: bool = False`, και `STORE_SPECS: dict[str, StoreSpec]` για τα 10 καταστήματα της `INITIAL_STORES`, με τα `search_url` του σημερινού `search_store` και τα patterns του design.
- Produces (`stores/extract.py`): `@dataclass class Candidate: title: str; url: str; price: float | None; relevance: float; price_evidence: str | None = None; discovery_context: str = ""`. `@dataclass(frozen=True) class PriceFinding: price: float; source: Literal["jsonld", "meta", "selector"]`. Συναρτήσεις: `build_queries(game_title: str, spec: StoreSpec) -> list[str]`, `title_tokens(game_title: str) -> list[str]`, `relevance(game_title: str, listing_title: str) -> float`, `canonical_url(url: str, spec: StoreSpec) -> str`, `extract_candidates(html: str, base_url: str, spec: StoreSpec, game_title: str) -> list[Candidate]` (φιλτραρισμένοι ≥0.6 και ταξινομημένοι), `detail_price(html: str, spec: StoreSpec) -> PriceFinding | None`.

- [ ] **Step 1: Fixtures.** Το `tests/make_fixtures.py` διαβάζει `tests/fixtures/raw/*.html` (recon, gitignored), αφαιρεί `<script>` (εκτός από `type="application/ld+json"`), `<style>`, `<svg>`, `<noscript>` και γράφει `tests/fixtures/<Store>_search.html.gz` / `<Store>_detail.html.gz` για Skroutz, Amazon.de, Vendora, Vinted, Insomnia. Το `evidence.json` εξάγεται από **αντίγραφο** της βάσης: `SELECT id, store_name, game_title, listing_title, detail_text, price_evidence FROM ai_listing_evidence WHERE decision='accept' ORDER BY id`. Πρόσθετο πεδίο `expected_price` ανά id: 2→76.46, 9→49.99, 14→150.00, 24→150.00, 25→55.00, 26→60.00, 29→60.00, 37→99.00. Η γραμμή 2 (Amazon) είχε παράθεμα από DOM evidence (`[class*='price']: …`) που ίσως δεν είναι στο `detail_text`. Αν δεν είναι, αφαίρεσέ την από το fixture και γράψε τον λόγο στο report.
- [ ] **Step 2: Tests (`test_prices.py`)**
  - `test_extract_sup_cents`: `extract_eur_prices("150 00 €") == [150.0]`, `extract_eur_prices("Τιμή 99 00 €") == [99.0]`.
  - `test_extract_existing_formats`: `"39,99 €"→[39.99]`, `"€39,99"→[39.99]`, `"129,90 €"→[129.9]`, `"1.299,00 €"→[]` (πάνω από το MAX), `"54,18€"→[54.18]`, `"76,46€ 76 , 46 €"` περιέχει `76.46`.
  - `test_verify_ai_price_evidence_rows`: για κάθε γραμμή του `evidence.json`, `verify_ai_price(expected_price, price_evidence, detail_text) == expected_price`.
  - `test_verify_rejects_number_not_in_quote`: quote `"55,00 €"`, ai_price `60.0` → `None`.
  - `test_verify_rejects_quote_not_in_text`: quote `"45,00 €"` που δεν υπάρχει στο κείμενο → `None`.
- [ ] **Step 3: Tests (`test_extract.py`)**, game `The Legend of Zelda: Echoes of Wisdom`:
  - `test_skroutz_candidates`: ≥1 υποψήφιος. Πρώτος URL `https://www.skroutz.gr/s/54530977/The-Legend-of-Zelda-Echoes-of-Wisdom-Switch-Game.html`. Κανένα URL με `?` ή `#`. URLs μοναδικά.
  - `test_amazon_candidates`: όλα τα URLs ταιριάζουν στο `^https://www\.amazon\.de/dp/[A-Z0-9]{10}$`. Ανάμεσά τους υπάρχει το `B0D7J3PC7H`.
  - `test_vinted_candidates`, `test_insomnia_candidates`: όλα τα URLs ταιριάζουν στο pattern. Κάθε τίτλος έχει relevance ≥ 0.6.
  - `test_irrelevant_candidates_filtered`: στο Vendora δεν περνά κανένας υποψήφιος με «Ocarina» στον τίτλο. Στο Insomnia (σελίδα κατηγορίας) δεν περνά το `ocarina-of-time` και το `skyward-sword`.
  - `test_sorted_by_card_price`: οι τιμές κάρτας είναι αύξουσες, με τα `None` στο τέλος.
  - `test_detail_price_per_store`: Skroutz `PriceFinding(55.0,"jsonld")`, Vendora `35.0`, Insomnia `75.0`, Amazon.de `PriceFinding(54.18,"selector")`.
  - `test_detail_price_vinted_ron_ignored`: Vinted → `None`.
  - `test_build_queries_cleans_symbols`: `build_queries("The Legend of Zelda: Echoes of Wisdom", STORE_SPECS["Vinted"]) == ["The Legend of Zelda Echoes of Wisdom switch", "Echoes of Wisdom switch"]`. `build_queries("Pokémon™ Legends: Z-A", STORE_SPECS["Vinted"]) == ["Pokémon Legends Z A switch"]`: το κομμάτι μετά την `:` χρειάζεται ≥2 tokens μήκους ≥3 για δεύτερο query. `build_queries("Super Mario Bros. Wonder", STORE_SPECS["Skroutz"]) == ["Super Mario Bros. Wonder"]`.
  - `test_relevance_accents`: `relevance("Pokémon Legends: Z-A", "POKEMON LEGENDS Z-A Nintendo Switch") == 1.0`. `relevance("The Legend of Zelda: Echoes of Wisdom", "Zelda Breath of the Wild") < 0.6`.
- [ ] **Step 4: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 5: Υλοποίηση** κατά το design §3. Στο `extract_eur_prices`, πρόσθεσε το pattern `(\d{1,3})\s(\d{2})\s*€` πριν από τα υπάρχοντα, ώστε να μην πιάνει το `00 €` ως 0. Καμία υπάρχουσα κλήση του `extract_eur_prices` δεν αλλάζει signature.
- [ ] **Step 6: Επαλήθευση:** `$PY -m pytest tests/test_prices.py tests/test_extract.py -q` → pass.
- [ ] **Step 7: Commit** `feat: deterministic query, candidate and price extraction`

### Task 5: Νέα ροή `search_store`

**Files:**
- Modify: `switch_watch/stores/search.py`, `switch_watch/ai/listing.py`, `switch_watch/ai/discovery.py`, `switch_watch/ai/models.py`, `switch_watch/ai/retrieval.py`, `switch_watch/ai/evals.py`, `switch_watch/db.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: Task 4 (`STORE_SPECS`, `build_queries`, `extract_candidates`, `detail_price`, `relevance`, `verify_ai_price`, `Candidate`).
- Produces:
  - `stores/search.py`: `choose_best(candidates: list[Candidate], inspect: Callable[[Candidate], Inspection], max_checks: int = MAX_DETAIL_CHECKS) -> tuple[Candidate | None, str]` (καθαρή), με `@dataclass class Inspection: status: Literal["accept", "reject", "error"]; price: float | None`. Επιστρέφει τη φθηνότερη `accept` με τιμή και `"found"`. Αλλιώς `(None, "error")` αν υπήρξε `error`, αλλιώς `(None, "not_found")`. Επίσης `search_store(page, store_name: str, condition_type: str, game_title: str, persist: bool = True) -> tuple[dict | None, str]`: ίδιο return με σήμερα, το dict έχει `title`, `price`, `url`.
  - `ai/listing.py`: `analyze_listing_with_ai(game_title, store_name, candidate: Candidate, html: str, code_price: PriceFinding | None, persist: bool = True) -> tuple[bool | None, float | None, dict | None]`. Το `persist=False` δεν διαβάζει cache και δεν γράφει evidence/embeddings.
  - `ai/discovery.py`: `ai_discover_candidates(html: str, target_url: str, store_name: str, game_title: str) -> list[Candidate]`.

- [ ] **Step 1: Tests (`test_pipeline.py`)** με ψεύτικο `inspect`:
  - `test_picks_cheapest_accepted`: 3 υποψήφιοι. inspect: A accept 40, B reject, C accept 35. Αποτέλεσμα C και `"found"`.
  - `test_checks_at_most_five`: 8 υποψήφιοι, όλοι reject. Το `inspect` καλείται ακριβώς 5 φορές. Αποτέλεσμα `"not_found"`.
  - `test_wall_without_accept_is_error`: reject, error → `(None, "error")`.
  - `test_accept_without_price_skipped`: accept με `price=None` → δεν επιλέγεται.
  - `test_no_candidates_is_not_found`: `[]` → `(None, "not_found")`.
  - `test_analyze_listing_accept_uses_code_price`: `FunctionModel` (pydantic-ai) που επιστρέφει `ListingAIResult(decision="accept", item_type="game", platform="switch_1", sale_status="for_sale", confidence=0.9, price_eur=99.0, price_evidence="99,00 €")`. Με `code_price=PriceFinding(55.0,"jsonld")` και `persist=False` → `(True, 55.0, …)`. Κανένα νέο row στο `ai_listing_evidence` (με `tmp_db`).
  - `test_analyze_listing_reject_platform`: ίδιο μοντέλο με `platform="switch_2"` → `ok is False`.
  Για τη χρήση `FunctionModel` στο 2.80 κοίτα τα docs του pydantic-ai (Context7). Το agent αντικαθίσταται με `monkeypatch` στο `_get_ai_agent`, ή με `agent.override(model=…)`.
- [ ] **Step 2: Τρέξε, πρέπει να αποτύχουν.**
- [ ] **Step 3: Υλοποίηση** κατά το design §3: queries από `build_queries` (το δεύτερο μόνο αν το πρώτο δώσει 0 υποψήφιους), `extract_candidates`, discovery fallback, `choose_best` με `inspect` = `is_valid_listing_body` + `detail_price` + `analyze_listing_with_ai`. Μένουν: τα blocked markers, ο circuit breaker, η ροή φόρμας Car.gr/Insomnia. Η σελιδοποίηση από το AI μένει μόνο στο discovery fallback. Το AI discovery inventory: anchors που το κείμενο ή το URL τους περιέχει κάποιο `title_tokens`, έως 40. Το `body_hash` παίρνει πρόθεμα `hybrid-v1`. Το detail text για το AI ξεκινά από την πρώτη εμφάνιση του τίτλου ή ενός token, έως 6000 χαρακτήρες. Σβήσε: `generate_search_queries`, `generate_ai_search_queries`, `SearchPlan`, `AI_SEARCH_INSTRUCTIONS`, το kind `"search"` στο `_agent_for_model`, `_verified_ai_price`, `_parse_cards`, `parse_*`, `SITE_PARSERS`, `SITE_CARD_SELECTORS`, `GENERAL_MARKETPLACES`, `MAX_BODY_CHECKS_PER_STORE`, `AI_MAX_DETAIL_ANALYSES_PER_STORE`. Το `_wait_for_search_results` περιμένει anchor που ταιριάζει στο `spec.listing_url_re` (ή timeout), όχι `SITE_CARD_SELECTORS`. Στο `ensure_ai_schema`: `DROP TABLE IF EXISTS ai_search_cache` και αφαίρεση του CREATE. Στο `evals.py`: αφαίρεση του search-plan suite και των πεδίων `search_plan_*` από το summary. Το price suite καλεί `verify_ai_price(out.price_eur, out.price_evidence, body)`. Ψάξε με grep το `web/render.py` και το `app.js` για `search_plan` και αφαίρεσέ το αν υπάρχει.
- [ ] **Step 4: Επαλήθευση:** `$PY -m pytest -q` → όλα pass. `$PY -m compileall -q switch_watch` → χωρίς έξοδο.
- [ ] **Step 5: Commit** `feat: hybrid search pipeline picks cheapest verified listing`

### Task 6: Εντολή ζωντανού ελέγχου και `.env.example`

**Files:**
- Modify: `switch_watch/__main__.py`, `switch_watch/watcher.py` (αν χρειάζεται βοηθός για ανοιχτό browser context), `.env.example`

**Interfaces:**
- Consumes: Task 5 `search_store(..., persist=False)`.
- Produces: `--check-game TITLE --check-store NAME [--visible]`. Τυπώνει τα logs της ροής και στο τέλος μια γραμμή `RESULT status=<found|not_found|error> price=<x|-> url=<url|->`. Exit code 0 εκτός αν το κατάστημα ή το παιχνίδι δεν υπάρχει στη βάση (exit 2 με μήνυμα).

- [ ] **Step 1: Υλοποίηση.** Χρησιμοποιεί τον persistent profile (`USER_DATA_DIR`) όπως το `worker_scan_chunk`, για τα ίδια cookies. Το `condition_type` έρχεται από τον πίνακα `stores`. `.env.example`: γρ. 1 → `SwitchExclusiveGames_freellmapi.py`. Το `SWITCH_AI_MODELS` ίδιο με το `DEFAULT_AI_MODELS`.
- [ ] **Step 2: Επαλήθευση** (σε αντίγραφο βάσης, cwd `/tmp/golden`): `$PY $ROOT/SwitchExclusiveGames_freellmapi.py --check-game "Nope" --check-store Skroutz; echo $?` → μήνυμα και `2`. Ο έλεγχος με δίκτυο γίνεται στο Task 7.
- [ ] **Step 3: Commit** `feat: --check-game live pipeline check`

### Task 7 (controller): Ζωντανή αποδοχή και πραγματική βάση

- [ ] **Step 1:** `cp nswitchex_normalized.db nswitchex_normalized.db.bak-20261210`
- [ ] **Step 2:** Για τα 3 παιχνίδια × Skroutz, Amazon.de, Vendora, Vinted, Insomnia: `$PY SwitchExclusiveGames_freellmapi.py --check-game "<τίτλος>" --check-store <κατάστημα>`. Για κάθε `found`: άνοιξε το URL και επιβεβαίωσε τίτλο, Switch 1 και τιμή. Γράψε πίνακα παιχνίδι × κατάστημα (status, τιμή, σωστό ναι/όχι).
- [ ] **Step 3:** Ένα `--only-prices` στην πραγματική βάση **μόνο αν** ο πίνακας δεν έχει κανένα λάθος `found`. Έλεγχος με `SELECT last_status, COUNT(*) FROM store_listings GROUP BY 1`.
- [ ] **Step 4:** Άνοιξε το UI πάνω στην πραγματική βάση. Οι εικόνες φορτώνουν από `/img/…`.
