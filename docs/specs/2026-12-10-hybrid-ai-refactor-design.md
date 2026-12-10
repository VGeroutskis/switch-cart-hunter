# Switch Exclusive Games: υβριδικό AI, σπάσιμο σε αρχεία, εικόνες στη SQLite

## Γιατί

Το price watcher δεν βρίσκει τιμές. Στη βάση (`nswitchex_normalized.db`) υπάρχουν 350 εγγραφές `store_listings` και **καμία** με `last_status='found'`. Ο χρήστης θέλει σωστά αποτελέσματα και δοκιμές που το αποδεικνύουν. Επίσης θέλει τον κώδικα (ένα αρχείο 6025 γραμμών, `SwitchExclusiveGames_freellmapi.py`) σπασμένο σε αρχεία και τις εικόνες μέσα στη SQLite.

Ο χρήστης διάλεξε **υβριδική** προσέγγιση: ο κώδικας βγάζει links και τιμές από τη δομή της σελίδας, το AI κρίνει μόνο αν η αγγελία είναι το σωστό παιχνίδι, για Switch 1, προς πώληση.

## Αίτια που βρέθηκαν (με απόδειξη)

1. **Discovery τυφλό.** `_ai_discover_candidates` στέλνει στο LLM μόνο τα πρώτα 32 `<a>` της σελίδας (`AI_DISCOVERY_MAX_LINKS`) και 3000 χαρακτήρες κειμένου. Live recon (10/12/2026, query "zelda echoes of wisdom"): το πρώτο link αγγελίας είναι στη θέση 36 στο Skroutz, 111 στο Amazon.de, 83 στο Insomnia, 4282 στο Vendora. Το LLM δεν βλέπει ποτέ τις αγγελίες.
2. **Ο έλεγχος τιμής πετάει σωστές τιμές.** `_verified_ai_price` απαιτεί το παράθεμα του AI να υπάρχει αυτούσιο στο κείμενο. Από 8 αγγελίες που το AI δέχτηκε, οι 6 έχασαν την τιμή τους: παράθεμα με `“…”`, ή `150 00 €` (το Skroutz βάζει τα λεπτά σε `<sup>`), το οποίο το `extract_eur_prices` διαβάζει λάθος.
3. **Κακά queries.** Ο AI search planner βγάζει queries με εισαγωγικά, «cartridge», «physical», ρουμάνικο «joc», σκόπιμα ορθογραφικά λάθη. Τα σάιτ επιστρέφουν μηδέν. Αποθηκεύονται για πάντα στο `ai_search_cache`.
4. **Δεν διαλέγει τη φθηνότερη.** `search_store` επιστρέφει την πρώτη αποδεκτή από το πολύ 3 (`AI_MAX_DETAIL_ANALYSES_PER_STORE`).
5. **Crash.** Γραμμή ~2734: `f"{candidate['price']:.2f}"` με `price=None` όταν απορρίπτεται αγγελία χωρίς τιμή στην κάρτα.

Recon σελίδων λεπτομέρειας: JSON-LD `Offer` με `price` και `priceCurrency` υπάρχει σε Skroutz (55.0 EUR), Vendora (35.00 EUR, και `meta product:price:amount`), Insomnia (75 EUR), Vinted (179.99 **RON**: αγγελία από Ρουμανία, η σελίδα δείχνει μετατροπή σε €). Amazon.de: όχι JSON-LD, τιμή στο `#corePrice_feature_div .a-offscreen` (54,18€). Σε headless νέο context: BestPrice δείχνει «Έλεγχος ασφαλείας», eBay.de «Error Page», Car.gr «Σφάλμα».

## Στόχοι

- Για κάθε (παιχνίδι, κατάστημα): η **φθηνότερη** έγκυρη αγγελία φυσικού αντιτύπου Switch 1 προς πώληση, μεταξύ των 5 πιο σχετικών/φθηνών υποψηφίων, με σωστή τιμή σε EUR.
- Ο κώδικας σε πακέτο με αρχεία μίας ευθύνης.
- Οι εικόνες των παιχνιδιών αποθηκεύονται και σερβίρονται από τη SQLite.
- Tests που τρέχουν χωρίς internet και χωρίς LLM, και μια εντολή για ζωντανό έλεγχο ενός ζεύγους (παιχνίδι, κατάστημα).

## Μη-στόχοι

- Παράκαμψη captcha, security check ή IP block (BestPrice, eBay.de, Car.gr). Μένουν `error`, όπως σήμερα.
- Αλλαγή εμφάνισης ή λειτουργιών του UI.
- Νέα καταστήματα.
- Αλλαγή στο σχήμα δεδομένων χρήστη (`user_collection`, `price_history`, `store_listings`).

## Αντι-στόχοι (αποτυχία ακόμα κι αν «δουλεύει»)

- Λάθος τιμή αποθηκευμένη ως `found`. Το `not_found` είναι προτιμότερο από ψεύτικο `found`.
- Απώλεια δεδομένων χρήστη (συλλογή, ιστορικό τιμών) ή εικόνων.
- API keys σε logs ή στο git.

## Περιορισμοί

- Python από το pipenv venv (`pipenv run python`, 3.15, SQLite 3.54). Βιβλιοθήκες ήδη εγκατεστημένες: pydantic-ai-slim 2.80.0, pydantic-evals 2.80.0, playwright 1.65.3, beautifulsoup4 4.15.0, logfire-api 6.2.0. Το `Pipfile` είναι άδειο: δηλώνονται αυτές και το `pytest` (dev).
- Χωρίς νέες runtime εξαρτήσεις.
- Τα υπάρχοντα CLI flags του `main()` και τα API endpoints του UI μένουν ίδια.
- Git: baseline commit `33ae38a` υπάρχει. `.env`, `*.db`, `images/`, `.playwright_profile/` είναι στο `.gitignore`.

## Προσεγγίσεις που εξετάστηκαν

- **Α. Υβριδικό (επιλέχθηκε από τον χρήστη).** Ο κώδικας εξάγει υποψήφιες αγγελίες (URL pattern ανά κατάστημα) και τιμές (JSON-LD, meta, selector ανά κατάστημα). Το AI ταξινομεί (σωστό παιχνίδι / πλατφόρμα / προς πώληση). Το AI δίνει τιμή μόνο όταν ο κώδικας δεν βρει, και ελέγχεται αριθμητικά. Αξιόπιστο, φθηνό σε κλήσεις, testable. Κόστος: συντήρηση όταν αλλάζει ένα σάιτ.
- **Β. Μόνο AI με διορθώσεις.** Λιγότερος κώδικας ανά σάιτ, αλλά τα αποτελέσματα εξαρτώνται από το μοντέλο και δεν ελέγχονται με offline tests. Απορρίφθηκε.

## Σχεδιασμός

### 1. Δομή αρχείων (απόφαση του σχεδιαστή)

```
switch_watch/
  __main__.py          argparse + main() (ίδια flags)
  config.py            φόρτωμα .env, σταθερές
  state.py             locks, RUNTIME_STATE, progress
  db.py                SCHEMA_SQL, σύνδεση, migrations, app_meta, εικόνες
  text.py              normalize_text, τιμές (parse/extract), ημερομηνίες
  ai/models.py         pydantic μοντέλα εξόδου + instructions
  ai/providers.py      αλυσίδα μοντέλων, rate limits, agents, εκτέλεση
  ai/listing.py        ταξινόμηση αγγελίας + επίλυση τιμής
  ai/discovery.py      fallback discovery για άγνωστο layout
  ai/retrieval.py      FTS5 / embeddings (όπως σήμερα)
  ai/evals.py          eval suite
  catalog.py           scraping nswitchex.com
  stores/specs.py      StoreSpec ανά κατάστημα
  stores/extract.py    καθαρές συναρτήσεις: query, υποψήφιοι, τιμή λεπτομέρειας
  stores/search.py     search_store (playwright, ροή)
  watcher.py           workers, ουρά/παράλληλο, scheduler, Facebook login
  web/queries.py       δεδομένα για UI, CSV export, user items
  web/render.py        HTML rendering
  web/server.py        HTTP handler, run_ui_server
  web/templates/index.html
  web/static/app.css, web/static/app.js
tests/
SwitchExclusiveGames_freellmapi.py   launcher 2 γραμμών → switch_watch.__main__.main()
```

- Το παλιό όνομα αρχείου μένει μόνο ως launcher, ώστε οι εντολές του χρήστη να δουλεύουν όπως πριν. Και το `python -m switch_watch` δουλεύει.
- Το `.env` και η βάση επιλύονται όπως σήμερα: `.env` δίπλα στο launcher, DB σχετικά με το cwd.
- Το inline CSS (γρ. 3856–4809) και το JS (5032–5615) γίνονται στατικά αρχεία, σερβιρισμένα από `/static/...`. Τα διπλά `{{ }}` του f-string γίνονται απλά. Το CSS δεν έχει τιμές από Python. Το JS έχει μόνο μία, το `const STORES_MAP = {stores_dict_json};` (γρ. 5066): γίνεται `<script type="application/json" id="stores-map">…</script>` στο HTML και στο JS `const STORES_MAP = JSON.parse(document.getElementById('stores-map').textContent);`.
- Ο κώδικας που καταργείται σβήνεται: οι wrappers `parse_skroutz` … `parse_xe_gr`, `parse_amazon_de`, `parse_ebay_de`, `parse_generic_marketplace`, `_parse_cards`, `SITE_PARSERS`, `SITE_CARD_SELECTORS`, `GENERAL_MARKETPLACES`, ο AI search planner (`generate_ai_search_queries`, `SearchPlan`, `AI_SEARCH_INSTRUCTIONS`) και ο πίνακας `ai_search_cache` (DROP στο migration).

### 2. Εικόνες στη SQLite

- Νέος πίνακας:
  ```sql
  CREATE TABLE IF NOT EXISTS game_images (
      game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
      mime TEXT NOT NULL,
      data BLOB NOT NULL,
      source_url TEXT,
      updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
  );
  ```
  Ξεχωριστός πίνακας, ώστε τα queries στο `games` να μη φορτώνουν blobs.
- **Migration** στο `init_db`, idempotent, σε μία transaction: για κάθε game με `image_local_path` που υπάρχει ως αρχείο > `MIN_IMAGE_BYTES` και χωρίς γραμμή στο `game_images`, εισάγει τα bytes (mime από την κατάληξη). Μετά κάνει `ALTER TABLE games DROP COLUMN image_local_path`. Αν η στήλη δεν υπάρχει, δεν κάνει τίποτα.
- Ο φάκελος `images/` **δεν σβήνεται** από τον κώδικα. Ο χρήστης τον σβήνει όταν δει ότι όλα είναι εντάξει.
- Πριν το πρώτο τρέξιμο του migration στη βάση του χρήστη: αντίγραφο `nswitchex_normalized.db.bak-20261210`.
- Catalog scraping: αν το παιχνίδι έχει ήδη εικόνα στο `game_images`, δεν ξανακατεβάζει. Αλλιώς κατεβάζει και κάνει upsert. Mime από το header `content-type` της απάντησης, αλλιώς από την κατάληξη. Ο φάκελος `images/` δεν χρησιμοποιείται πια.
- Σερβίρισμα: `GET /img/<game_id>` → bytes, `Content-Type`, `Content-Length`, `Cache-Control: max-age=86400`. Αν δεν υπάρχει εικόνα: 404. Το UI βάζει `/img/<id>` όταν υπάρχει εικόνα (`EXISTS` στο query), αλλιώς το απομακρυσμένο `image_url`, όπως σήμερα. Το route `/images/...` αφαιρείται.

### 3. Υβριδική αναζήτηση τιμών

Ροή ανά (παιχνίδι, κατάστημα):

```mermaid
flowchart TD
  Q[build_query] --> S[σελίδα αναζήτησης]
  S --> W{access wall?}
  W -- ναι --> E[status error]
  W -- όχι --> X[extract_candidates από URL pattern]
  X -- 0 και άγνωστο layout --> D[AI discovery fallback, φιλτραρισμένο inventory]
  X --> R[φίλτρο σχετικότητας + ταξινόμηση]
  D --> R
  R --> L[έως MAX_DETAIL_CHECKS σελίδες λεπτομέρειας]
  L --> P[detail_price: JSON-LD / meta / selector]
  L --> C[AI ταξινόμηση]
  P --> B[φθηνότερη αποδεκτή]
  C --> B
```

**Query (κώδικας, όχι AI).** `build_queries(title, spec) -> list[str]`: αφαιρεί `™®©`, αντικαθιστά `:`/`–`/`-` με κενό, συμπτύσσει κενά. Προσθέτει ` switch` όταν `spec.append_platform` (καταστήματα που ψάχνουν σε όλες τις κατηγορίες: Vendora, Vinted, eBay.de, Xe.gr, Facebook Marketplace). Όχι στα Skroutz, BestPrice, Amazon.de (`i=videogames`), Insomnia και Car.gr (κατηγορία ήδη Nintendo). Δεύτερο query υπάρχει μόνο αν ο τίτλος έχει `:` και το κομμάτι μετά από αυτήν έχει ≥2 tokens μήκους ≥3 (π.χ. `Echoes of Wisdom`). Είναι αυτό το κομμάτι, με τον ίδιο κανόνα πλατφόρμας, και χρησιμοποιείται μόνο αν το πρώτο δώσει 0 υποψήφιους.

**StoreSpec** (`stores/specs.py`), ένα ανά κατάστημα της `INITIAL_STORES`:

| πεδίο | σημασία |
|---|---|
| `name` | όπως στον πίνακα `stores` |
| `search_url` | template με `{query}` (τα σημερινά URLs του `search_store`) |
| `listing_url_re` | regex στο path του listing URL |
| `append_platform` | bool, βλ. παραπάνω |
| `price_selectors` | CSS selectors για τιμή στη σελίδα λεπτομέρειας (μετά το JSON-LD) |
| `form_search` | bool: Car.gr/Insomnia υποβάλλουν τη φόρμα όπως σήμερα (`_submit_category_search`) |

Γνωστά patterns από το recon: Skroutz `^/s/\d+/`, Amazon.de `/dp/[A-Z0-9]{10}`, Vendora `^/items/[a-z0-9]+/`, Vinted `^/items/\d+`, Insomnia `^/classifieds/item/\d+`, Car.gr `^/xyma/view/`, eBay.de `^/itm/\d+`, Facebook Marketplace `^/marketplace/item/\d+`. BestPrice και Xe.gr: ο builder τα επιβεβαιώνει με τον persistent browser profile. Αν δεν φορτώνουν, `listing_url_re=None`, και τότε το κατάστημα πάει στο AI discovery fallback.

**Υποψήφιοι** (`extract_candidates(html, base_url, spec, game_title) -> list[Candidate]`, καθαρή συνάρτηση):
- Anchors με path που ταιριάζει στο `listing_url_re`. Το canonical URL είναι χωρίς query και fragment (για Amazon: `https://www.amazon.de/dp/<ASIN>`).
- Πολλά anchors για το ίδιο canonical URL ενώνονται. Τίτλος: το μακρύτερο μη κενό κείμενο anchor, αλλιώς το `title`/`aria-label`.
- Τιμή κάρτας: η πρώτη τιμή € από το `extract_eur_prices` στο κείμενο του μεγαλύτερου προγόνου που περιέχει μόνο αυτό το canonical URL (μέχρι 6 επίπεδα). Μπορεί να είναι `None`.
- Σχετικότητα: `relevance(game_title, candidate_title)` = κλάσμα των διακριτικών tokens του τίτλου του παιχνιδιού που υπάρχουν στον τίτλο της αγγελίας. Οι τίτλοι κανονικοποιούνται με `normalize_text`. Tokens μήκους ≥ 2, εκτός από `the of and a an nintendo switch edition game`. Κρατιούνται υποψήφιοι με `relevance ≥ 0.6`.
- Ταξινόμηση: τιμή κάρτας αύξουσα (`None` στο τέλος), μετά relevance φθίνουσα.

**AI discovery fallback.** Μόνο όταν `listing_url_re is None` ή όταν η σελίδα έχει >0 anchors αλλά κανένα δεν ταιριάζει. Το inventory φιλτράρεται σε anchors των οποίων το κείμενο ή το URL περιέχει τουλάχιστον ένα διακριτικό token (έως 40), αντί για τα πρώτα 32. Το υπάρχον provenance check (URL πρέπει να υπάρχει στο inventory) μένει. Τα αποτελέσματα περνούν από το ίδιο φίλτρο σχετικότητας.

**Τιμή λεπτομέρειας** (`detail_price(html, spec) -> PriceFinding | None`, καθαρή συνάρτηση, με πηγή `jsonld`/`meta`/`selector`):
1. JSON-LD (και μέσα σε `@graph`): `Offer` → `price`, ή `AggregateOffer` → `lowPrice`, **μόνο** με `priceCurrency == "EUR"`.
2. `meta[property="product:price:amount"]` με currency EUR.
3. `spec.price_selectors` (Amazon.de: `#corePrice_feature_div .a-offscreen`, `.a-price .a-offscreen`), με parse μέσω `_parse_localized_price`.
- Αποδεκτή μόνο τιμή εντός `[MIN_VALID_PRICE_EUR, MAX_VALID_PRICE_EUR]` (8–250).

**AI ταξινόμηση** (`ai/listing.py`): το `ListingAIResult` μένει ίδιο. Το κείμενο της σελίδας ξεκινά από την πρώτη εμφάνιση του τίτλου της αγγελίας (ή διακριτικού token) στο κείμενο του body, για να παρακάμπτεται το μενού. Μήκος έως 6000 χαρακτήρες, συν τα JSON-LD/meta όπως σήμερα. Αποδοχή όπως σήμερα: `accept` + `game` + `switch_1` + `for_sale`.

**Επίλυση τιμής:**
- Υπάρχει `detail_price` → αυτή είναι η τιμή. Η τιμή του AI αγνοείται, γράφεται μόνο στο log αν διαφέρει >10%.
- Δεν υπάρχει → τιμή του AI, μόνο αν περάσει τον **ανεκτικό έλεγχο παραθέματος** (`verify_ai_price(ai_price, quote, detail_text)`): (α) ο αριθμός του AI (±0.02) ανήκει στις τιμές που βγάζει το `extract_eur_prices(quote, min_price=MIN_VALID_PRICE_EUR)`, και (β) το παράθεμα, κανονικοποιημένο (normalize_text, κρατιούνται μόνο γράμματα/ψηφία, όλα τα υπόλοιπα γίνονται ένα κενό), περιέχεται στο ίδιο κανονικοποιημένο `detail_text`. Έτσι περνούν τα `“…”`, το `150 00 €` και διαφορές σε κενά/στίξη, αλλά το AI δεν μπορεί να διαλέξει οποιονδήποτε αριθμό της σελίδας. Αντικαθιστά το `_verified_ai_price`. *(Απόφαση σχεδιαστή, μετά το builder check: ένας αριθμός «οπουδήποτε στη σελίδα» ήταν πολύ χαλαρός για τον αντι-στόχο.)*
- Καμία τιμή → η αγγελία δεν αποθηκεύεται (όπως σήμερα, «review»).

**Επιλογή.** Ελέγχονται οι πρώτοι `MAX_DETAIL_CHECKS = 5` υποψήφιοι, με τη σειρά ταξινόμησης, σε **όλα** τα καταστήματα (καταργείται το ειδικό 20 του Vendora: το φίλτρο σχετικότητας κάνει τη δουλειά του). Επιστρέφεται η **φθηνότερη αποδεκτή μεταξύ αυτών των 5**. Δεν είναι εγγυημένα το απόλυτο ελάχιστο του σάιτ: είναι συμβιβασμός με τον αριθμό σελίδων και κλήσεων AI. Status: `found` αν υπάρχει. `error` αν δεν υπάρχει και κάποια σελίδα είχε access wall ή σφάλμα AI. Αλλιώς `not_found`. Το crash με `price=None` φεύγει.

**New/Used.** Όπως σήμερα, η κατάσταση ορίζεται από το κατάστημα (`stores.condition_type`): Skroutz, BestPrice, Amazon.de → New, τα υπόλοιπα → Used. Δεν προστίθεται έλεγχος κατάστασης ανά αγγελία.

**Χωρίς AI.** Όπως σήμερα: αν `ai_is_enabled()` είναι false, το `search_store` επιστρέφει `error` με μήνυμα ότι χρειάζεται κλειδί. Δεν αποθηκεύεται αγγελία χωρίς ταξινόμηση (αντι-στόχος). Το `is_valid_listing_body` μένει ως φόρτωμα σελίδας + έλεγχος access wall.

**Νόμισμα.** Τιμή JSON-LD/meta σε άλλο νόμισμα (π.χ. Vinted RON) αγνοείται. Αν η σελίδα δείχνει ποσό σε € (η μετατροπή του Vinted, αυτό που πληρώνει ο χρήστης), μπορεί να γίνει δεκτό μόνο μέσω του ανεκτικού ελέγχου παραθέματος. *(Απόφαση σχεδιαστή.)*

**Cache αποφάσεων AI.** Το `body_hash` παίρνει πρόθεμα `hybrid-v1`, ώστε οι παλιές αποφάσεις (`agentic-v2`) να μην επαναχρησιμοποιούνται. Ο μηχανισμός conflict-quarantine μένει.

**`extract_eur_prices`:** υποστηρίζει και `150 00 €` / `99 00 €` (ακέραιο, κενό, δύο ψηφία, €) → 150.00 / 99.00. Οι υπάρχουσες μορφές δεν σπάνε (`39,99 €`, `€39,99`, `1.299,00 €`, `1,299.00 EUR`, `54,18€`).

### 4. Evals

Η σουίτα `run_ai_eval_suite` μένει (κουμπί στο UI), χωρίς το κομμάτι «search plan». Το price suite χρησιμοποιεί τη νέα επίλυση τιμής.

### 5. Δοκιμές

**Offline (pytest, χωρίς δίκτυο, χωρίς LLM)**, `pipenv run pytest`:
- Fixtures: οι σελίδες recon (search + detail για Skroutz, Amazon.de, Vendora, Vinted, Insomnia), καθαρισμένες από `<script>`/`<style>` εκτός από `application/ld+json`, σε `tests/fixtures/*.html.gz`.
- `tests/fixtures/evidence.json`: οι 8 accepted γραμμές του `ai_listing_evidence` (`detail_text`, `price_evidence`, store, title) με αναμενόμενη τιμή, η οποία ελέγχεται χειροκίνητα από το κείμενο. Το test επιβεβαιώνει ότι η νέα επίλυση τιμής δίνει τη σωστή τιμή εκεί που ο παλιός έλεγχος έδινε `None`.
- `extract_candidates` σε κάθε search fixture: τουλάχιστον ένας υποψήφιος με URL του σωστού pattern και τίτλο με «Echoes of Wisdom». Κανένας υποψήφιος από μενού ή filters. Διπλά URLs ενώνονται.
- `detail_price` σε κάθε detail fixture: Skroutz 55.0, Vendora 35.0, Insomnia 75.0, Amazon.de 54.18, Vinted `None` (RON).
- Επιλογή φθηνότερης: με ψεύτικο classifier (pydantic-ai `FunctionModel`) που αποδέχεται/απορρίπτει ανά URL.
- Εικόνες: migration σε προσωρινή βάση (αρχείο → `game_images`, στήλη αφαιρείται, idempotent στο δεύτερο τρέξιμο, `user_collection` ανέπαφο). `/img/<id>` μέσω πραγματικού `ThreadingHTTPServer` σε port 0: 200 με σωστά bytes και mime, 404 για id χωρίς εικόνα.

**Live έλεγχος** (δίκτυο + κλειδιά από `.env`): `python -m switch_watch --check-game "<τίτλος>" --check-store <κατάστημα> [--visible]`. Τρέχει τη ροή για ένα ζεύγος **χωρίς καμία εγγραφή** στη βάση (ούτε `store_listings`/`price_history`, ούτε `ai_listing_evidence`/FTS/embeddings) και **χωρίς ανάγνωση** της cache αποφάσεων AI, ώστε να δοκιμάζεται ο νέος κώδικας και όχι παλιές αποφάσεις. Υλοποίηση: παράμετρος `persist: bool = True` στη ροή, `False` για τον έλεγχο. Τυπώνει query, υποψήφιους, απόφαση AI ανά αγγελία, πηγή τιμής και επιλογή. Αποδοχή της δουλειάς: τρέξιμο για 3 παιχνίδια (The Legend of Zelda: Echoes of Wisdom, Super Mario Bros. Wonder, Xenoblade Chronicles 3) × Skroutz, Amazon.de, Vendora, Vinted, Insomnia. Κάθε `found` ελέγχεται με το μάτι στη σελίδα της αγγελίας (σωστό παιχνίδι, Switch 1, τιμή ίδια) και καταγράφεται σε πίνακα στην αναφορά.

**Ισοδυναμία UI μετά το σπάσιμο:** το HTML του `/` για την ίδια βάση, πριν και μετά, διαφέρει μόνο στις ετικέτες `<link>`/`<script src>` και στο `src` των εικόνων. Το περιεχόμενο των `/static/app.css` και `/static/app.js` ισούται με το παλιό inline περιεχόμενο, με τα `{{`/`}}` απλοποιημένα και τις τιμές από Python μεταφερμένες. Η σελίδα ελέγχεται σε browser.

## Τι μένει στον builder

- Ακριβή ονόματα και signatures εσωτερικών συναρτήσεων πέρα από αυτά που ορίζονται εδώ.
- `listing_url_re` και `price_selectors` για BestPrice, Xe.gr, eBay.de, Facebook Marketplace: επιβεβαίωση με τον persistent profile αν φορτώνουν. Αλλιώς `None` και AI fallback.
- Διόρθωση `.env.example`: λάθος όνομα αρχείου στη γρ. 1, σειρά μοντέλων ίδια με το `DEFAULT_AI_MODELS`.
