# Switch Cart Hunter: νέο UI συλλογής, Telegram, ημερήσιος έλεγχος, Docker, wizard, open source

> **Όνομα project:** **Switch Cart Hunter** (`switch-cart-hunter`). Η ιδέα: «κυνήγι» φυσικών κασετών (carts) Nintendo Switch για ολοκλήρωση συλλογής. Επιλέχθηκε στις 11/12/2026 αφού έλεγξα GitHub και web, και δεν βρέθηκε repo ή εφαρμογή με αυτό το όνομα. Τα `switch-exclusives`, `cartwatch` και `cart-hunter` είτε ήταν πιασμένα είτε δεν περιέγραφαν τι κάνει. Repo: `github.com/vgeroutskis/switch-cart-hunter`. Το README δηλώνει ότι το project δεν σχετίζεται με τη Nintendo.

## Γιατί

Ο χρήστης θέλει να αποκτήσει **και τα 196** Switch exclusives. Η εφαρμογή γίνεται εργαλείο ολοκλήρωσης συλλογής:

1. σημειώνει όσα έχει (Owned),
2. από τα υπόλοιπα διαλέγει ποια παρακολουθεί (Watchlist, με στόχο τιμής),
3. μία φορά τη μέρα γίνεται έλεγχος τιμών για τη watchlist, και όταν μια τιμή πιάσει τον στόχο του έρχεται μήνυμα στο **Telegram**.

Επιπλέον, το project πρέπει να μπορεί να το κατεβάσει και να το τρέξει οποιοσδήποτε:
- τρέχει σε **Docker**,
- **ξεκινά με άδεια βάση**,
- στο πρώτο άνοιγμα ένας **wizard στον browser** φτιάχνει το `.env` με οδηγίες για όλα,
- έχει **πλήρες README**,
- μπορεί να δημοσιευτεί ως **open source**.

Το σημερινό UI είναι γεμάτο κουμπιά και ρυθμίσεις, και το γράφημα ιστορικού ενώνει όλα τα καταστήματα σε μία γραμμή, οπότε παραπλανά.

## Στόχοι

- Σελίδα: **μπάρα στην κορυφή** με στοιχεία, **λίστα** με εξώφυλλα και τιμές, **πλαϊνό πάνελ** με περιγραφή και εξέλιξη τιμής όταν πατάς ένα παιχνίδι. Εγκεκριμένο mockup: `layout-v3` στο `.superpowers/brainstorm/`.
- **Καμία παραμετροποίηση από το UI** μετά την αρχική εγκατάσταση. Το `.env` είναι η μόνη πηγή ρυθμίσεων. Στο UI μένουν μόνο οι ενέργειες «⚡ Έλεγχος τώρα» και «↓ CSV».
- **Wizard πρώτης εκτέλεσης** στον browser, που εμφανίζεται μόνο όσο δεν υπάρχει `.env`. Δείχνει οδηγίες για κάθε βήμα και γράφει το `.env`.
- Ειδοποίηση Telegram **μόνο** όταν μια τιμή φτάσει ή πέσει κάτω από τον στόχο.
- Ημερήσιος έλεγχος της watchlist **μέσα στην εφαρμογή**, ώστε να δουλεύει ίδια με και χωρίς Docker. Ο κατάλογος ανανεώνεται κάθε Ν μέρες.
- `Dockerfile` και `docker-compose.yml`. Όλα τα δεδομένα σε ένα volume.
- Άδεια βάση στο πρώτο ξεκίνημα. Ο κατάλογος κατεβαίνει αυτόματα.
- Έτοιμο για δημόσιο repo: `LICENSE` (MIT), πλήρες `README.md`, `.env.example`, `.dockerignore`, τίποτα προσωπικό στο repo ή στο ιστορικό του.

## Μη-στόχοι

- Ρυθμίσεις, AI, evals, κλειδιά, επιλογή καταστημάτων ή ουρά στο UI μετά τον wizard.
- Ειδοποιήσεις για παιχνίδια χωρίς στόχο ή ημερήσιες συνόψεις.
- Bot που δέχεται εντολές. Το Telegram είναι μόνο αποστολή.
- Λογαριασμοί χρηστών, login στην εφαρμογή, πρόσβαση από το διαδίκτυο. Η εφαρμογή είναι για localhost.
- Browser με γραφικό περιβάλλον μέσα στο container (noVNC). Το login στα σάιτ γίνεται εκτός container (βλ. §7). Επιστρέφει ως εναλλακτική μόνο αν η ζωντανή δοκιμή δείξει ότι τα cookies απορρίπτονται από το container.
- Μετάφραση του UI. Το UI μένει στα ελληνικά, γιατί τα καταστήματα είναι ελληνικά και γερμανικά.
- Το ίδιο το push στο GitHub. Το repo και το workflow του image γίνονται έτοιμα, αλλά το πότε δημοσιεύεται είναι απόφαση του χρήστη.

## Αντι-στόχοι

- Το ίδιο μήνυμα Telegram κάθε μέρα για την ίδια τιμή.
- Ρύθμιση που αλλάζει από δύο σημεία.
- Ο wizard να μένει διαθέσιμος μετά τη δημιουργία του `.env`, ή να είναι προσβάσιμος από το δίκτυο, ώστε κάποιος τρίτος να ξαναγράψει τα κλειδιά.
- Μήνυμα με λάθος τιμή ή λάθος παιχνίδι.
- Token ή κλειδιά σε log, απάντηση API, image ή git.

## Περιορισμοί

- Python 3.15, χωρίς νέες runtime εξαρτήσεις: Telegram με `urllib`, χρονοπρογραμματισμός με thread, front-end σε απλό HTML/CSS/JS χωρίς build.
- **Υποστηριζόμενες πλατφόρμες** *(απόφαση σχεδιαστή)*: Linux, είτε native είτε με Docker, πλήρως. macOS και Windows **μόνο μέσω Docker** για την εφαρμογή. Το native τρέξιμο χρησιμοποιεί `fcntl`, που δεν υπάρχει στα Windows. Το login με κοινόχρηστο profile δοκιμάστηκε μόνο σε Linux. Σε macOS/Windows το README το σημειώνει ως μη δοκιμασμένο: το κλειδί cookies του Chromium εκεί μπορεί να βρίσκεται στο Keychain/DPAPI και να μην διαβάζεται από το container.
- Docker base image: `mcr.microsoft.com/playwright/python:<tag που ταιριάζει με playwright==1.65.3>` και `playwright install chromium`, για το πλήρες Chromium που χρειάζεται το `channel="chromium"`. Αν το image δεν έχει Python 3.15, η εφαρμογή πρέπει να τρέχει και σε Python ≥ 3.12. Ο builder επιβεβαιώνει ότι ο κώδικας δεν χρησιμοποιεί κάτι μόνο της 3.15, και το `Pipfile` γράφει `python_version = "3.12"`.
- **Δοκιμάστηκε (11/12/2026):** profile από τον host, αντιγραμμένο σε container με το Playwright image, διαβάζει και τα 194 cookies (Skroutz `cf_clearance`, Insomnia login, Facebook). Άρα το login μπορεί να γίνεται εκτός container στον ίδιο φάκελο δεδομένων.
- Telegram Bot API: `POST https://api.telegram.org/bot<token>/sendMessage` με JSON `{chat_id, text, parse_mode:"HTML", link_preview_options:{is_disabled:true}}`. Για το chat id: `getUpdates`, μετά από μήνυμα του χρήστη στο bot. Η απάντηση έχει `ok`, `result` και, σε αποτυχία, `description`.

## Προσεγγίσεις

- **UI: νέα στατική σελίδα + JSON API (επιλέχθηκε).** Το `web/render.py` σβήνεται.
- **Wizard: στον browser, μόνο όσο λείπει το `.env` (επιλογή του χρήστη).** Απορρίφθηκε ο wizard στο τερματικό.
- **Χρονοπρογραμματισμός: thread μέσα στην εφαρμογή (επιλέχθηκε).** Το systemd timer απορρίφθηκε, γιατί δεν υπάρχει μέσα σε container. Το cron μέσα στο container απορρίφθηκε επίσης, γιατί θα ήταν δεύτερη διεργασία και δεύτερη πηγή ρύθμισης.

## Σχεδιασμός

### 1. Φάκελος δεδομένων και ρυθμίσεις

- `SWITCH_DATA_DIR`: διαβάζεται **μόνο** από το περιβάλλον, γιατί πρέπει να είναι γνωστό πριν βρεθεί το `.env`. Default `./data` σχετικά με τη ρίζα του repo. Στο Docker είναι `/data`, από το `ENV` του Dockerfile. Περιέχει:
  - `.env` (δικαιώματα 0600),
  - `switch.db` (η βάση),
  - `profile/` (browser profile),
  - `.run.lock`.
- Όλες οι διαδρομές στον κώδικα βγαίνουν από αυτόν τον φάκελο: `DB_PATH`, `PROFILE_DIR`, `ENV_PATH`, `LOCK_PATH` στο `config.py`. Το `DB_NAME`, το `USER_DATA_DIR` και η αναζήτηση `.env` δίπλα στο launcher σβήνονται.
- **Μεταφορά των υπαρχόντων δεδομένων του χρήστη** (μία φορά, από τον controller): `nswitchex_normalized.db` → `data/switch.db`, `.playwright_profile/` → `data/profile/`, `.env` → `data/.env`. Τα αντίγραφα `.bak-*` μένουν εκεί που είναι. Το `.gitignore` και το `.dockerignore` εξαιρούν το `data/`.
- Ρυθμίσεις στο `.env`:

| Μεταβλητή | Default | Χρήση |
|---|---|---|
| `SWITCH_HOST` / `SWITCH_PORT` | `127.0.0.1` / `8080` (Docker: `0.0.0.0` μέσα στο container, με port mapping μόνο σε `127.0.0.1` στο compose) | UI server |
| `SWITCH_WORKERS` | `10` | παράλληλοι workers |
| `SWITCH_CACHE_TTL_SECONDS` | `3600` | cache για το «⚡ Έλεγχος τώρα» |
| `SWITCH_DAILY_AT` | `09:00` | ώρα ημερήσιου ελέγχου (τοπική ώρα, `TZ`) |
| `SWITCH_CATALOG_EVERY_DAYS` | `7` | ανανέωση καταλόγου μέσα στον ημερήσιο έλεγχο |
| `SWITCH_ALLOWED_HOSTS` | κενό | επιπλέον hostnames για το Host allowlist (§3), μόνο αν ανοίξεις την εφαρμογή στο δίκτυο |
| `TZ` | `Europe/Athens` (γράφεται από τον wizard στο `.env`· το compose **δεν** ορίζει `TZ`, αλλιώς η μεταβλητή του OS υπερισχύει) | ζώνη ώρας για το `SWITCH_DAILY_AT` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | ειδοποιήσεις. Αν λείπουν, μία προειδοποίηση στο log και καμία αποστολή. |
| `SWITCH_AI_MODELS`, `SWITCH_AI_ENABLED`, `SWITCH_AI_*_RPM`, κλειδιά providers | όπως σήμερα | AI |

- Ο πίνακας `ai_runtime_settings` και ο κώδικας που τον διαβάζει ή γράφει **σβήνονται**: `DROP TABLE IF EXISTS`. Το `load_ai_runtime_settings` διαβάζει μόνο το περιβάλλον.
- Σβήνονται τα setting-flags του CLI (`--host`, `--port`, `--workers`, `--cache-ttl`, `--auto-watch`, `--auto-catalog`, `--catalog-hours`, `--price-minutes`, `--no-scheduler`) και ο παλιός scheduler (`scheduler_loop`, `RUNTIME_STATE["auto_*"]`).
- Μένουν τα flags που είναι **ενέργειες**: `--only-prices`, `--only-catalog`, `--daily`, `--check-game/--check-store`, `--profile-login`, `--fb-login`, `--run-ai-evals`, `--telegram-test`, `--visible`.

### 2. Πρώτη εκκίνηση και άδεια βάση

- Το repo και το image **δεν** περιέχουν βάση, εικόνες ή profile.
- Στην εκκίνηση το `init_db` δημιουργεί το `switch.db` αν λείπει: σχήμα, τα 10 καταστήματα, κανένα παιχνίδι.
- Αν υπάρχει `.env` και ο πίνακας `games` είναι άδειος, ο server ξεκινά αμέσως τον κατάλογο σε thread, μέσα στο run lock. Η σελίδα δείχνει πλήρη οθόνη «Κατεβαίνει ο κατάλογος… 34/196» με το `GET /api/check` και φορτώνει τη λίστα όταν τελειώσει.
- Αν δεν υπάρχει `.env`, ο server σερβίρει μόνο τον wizard (§3) και τα στατικά του αρχεία. Κάθε άλλο `/api/*` δίνει 503 `{"setup_required": true}`.

### 3. Wizard πρώτης εκτέλεσης (browser)

- **Ορατός μόνο όταν το `ENV_PATH` δεν υπάρχει.** Από τη στιγμή που γραφτεί το `.env`, τα `GET /setup` και `/api/setup/*` δίνουν 404 και η σελίδα δεν ξαναδείχνει τον wizard. Για να ξανατρέξει, σβήνεις το `.env`, και αυτό γράφεται στο README.
- **Ασφάλεια:** η προστασία είναι στο δίκτυο. Χωρίς Docker ο server ακούει στο `127.0.0.1`. Με Docker το compose δημοσιεύει το port **μόνο** ως `127.0.0.1:8080:8080`, οπότε δεν φτάνει στο LAN. Επιπλέον, για **όλα** τα routes:
  - **Host allowlist:** το header `Host` πρέπει να είναι `localhost`, `127.0.0.1` ή `[::1]`, με ή χωρίς port, αλλιώς 403. Αυτό προστατεύει από DNS rebinding. *(απόφαση σχεδιαστή μετά το builder check)*
  - όλα τα POST απαιτούν `Content-Type: application/json`, και όταν το browser στέλνει `Origin` αυτό πρέπει να ταιριάζει με το `Host` (CSRF).
  - Αν κάποιος αλλάξει το `SWITCH_HOST` ή το port mapping για να ανοίξει την εφαρμογή στο δίκτυο, πρέπει να προσθέσει το hostname στο `SWITCH_ALLOWED_HOSTS` (comma-separated). Το README προειδοποιεί ότι δεν υπάρχει login.
- **Βήματα:** σε κάθε βήμα οι οδηγίες είναι γραμμένες στη σελίδα, με αριθμημένα βήματα και links που ανοίγουν σε νέα καρτέλα.
  1. **Καλωσόρισμα:** τι κάνει η εφαρμογή, τι θα χρειαστεί (λογαριασμός Telegram, τουλάχιστον ένα κλειδί AI), πόσο κρατά (~5 λεπτά).
  2. **Telegram:**
     - οδηγίες για τον @BotFather (`/newbot`, όνομα, username που τελειώνει σε `bot`, αντιγραφή token),
     - πεδίο token,
     - «στείλε ένα μήνυμα στο bot σου και πάτα **Βρες το chat id**» (καλεί `getUpdates` και συμπληρώνει το πεδίο), και πεδίο για χειροκίνητη συμπλήρωση,
     - κουμπί **Στείλε δοκιμαστικό**,
     - μπορεί να παραλειφθεί, με προειδοποίηση ότι χωρίς Telegram δεν έρχονται ειδοποιήσεις.
  3. **AI:**
     - εξήγηση γιατί χρειάζεται (κρίνει αν μια αγγελία είναι το σωστό παιχνίδι για Switch 1),
     - ένα πεδίο κλειδιού ανά provider, με link για το πού βγαίνει και αν έχει δωρεάν επίπεδο: Google AI Studio, Groq, OpenRouter, Cerebras, OpenAI, Anthropic, FreeLLMAPI με base URL,
     - η σειρά των μοντέλων προσυμπληρώνεται από το `DEFAULT_AI_MODELS` και μπορεί να αλλάξει,
     - κανένα κλειδί δεν είναι υποχρεωτικό για την αποθήκευση: χωρίς κλειδί ο wizard δείχνει έντονη προειδοποίηση ότι η εύρεση τιμών **δεν θα δουλεύει** (η συλλογή και η watchlist δουλεύουν), και γράφει `SWITCH_AI_ENABLED=0`. Με τουλάχιστον ένα κλειδί γράφει `SWITCH_AI_ENABLED=1`. *(απόφαση σχεδιαστή)*
     - κουμπί **Δοκίμασε** ανά κλειδί: μία ελάχιστη κλήση που επιστρέφει «OK» ή το μήνυμα σφάλματος του provider, χωρίς το κλειδί.
  4. **Πρόγραμμα:** ώρα ημερήσιου ελέγχου (default 09:00), ζώνη ώρας (προσυμπληρωμένη), κάθε πόσες μέρες ανανεώνεται ο κατάλογος (default 7).
  5. **Καταστήματα και login:** τι κάνει το browser profile, ποια σάιτ θέλουν login ή «πέρασμα ελέγχου» (Skroutz, BestPrice, Insomnia, Facebook Marketplace) και ποια δεν δουλεύουν (eBay.de μπλοκάρει αυτοματοποιημένη αναζήτηση, Car.gr μπλοκάρει κάποια IP). Δίνει ακριβείς εντολές για το `--profile-login`, με και χωρίς Docker (§7). Το βήμα είναι προαιρετικό και μπορεί να γίνει αργότερα.
  6. **Σύνοψη:** τι θα γραφτεί (τα κλειδιά κρυμμένα ως `••••abcd`) και κουμπί **Αποθήκευση και έναρξη**. Γράφει το `.env` (0600) και ξαναφορτώνει τις ρυθμίσεις στο ίδιο process (`config.reload()` + `providers.load_ai_runtime_settings()`). Μετά ξεκινά τον κατάλογο (§2) και η σελίδα περνά στην οθόνη προόδου.
- **API:** `GET /api/setup/state` → `{needed: bool, defaults:{…}}`, `POST /api/setup/telegram/chat-id` `{token}` → `{chat_id|null, message}`, `POST /api/setup/telegram/test` `{token, chat_id}` → `{ok, message}`, `POST /api/setup/ai/test` `{provider, key, base_url?}` → `{ok, message}`, `POST /api/setup/save` `{…όλα}` → `{ok}`. Έλεγχος εισόδου: γνωστά κλειδιά μόνο, τα ονόματα έρχονται μόνο από τη λίστα (χωρίς `=`), οι τιμές χωρίς newline, CR ή NUL και με έλεγχο μορφής ανά είδος (το `=` επιτρέπεται, π.χ. query string σε URL ή padding base64), ώρα `HH:MM`, αριθμοί σε όρια. Λάθος → 400 με μήνυμα στα ελληνικά.
- Το `.env` γράφεται με σχόλια ανά ενότητα, ίδια μορφή με το `.env.example`.

### 4. Ημερήσιος έλεγχος (scheduler μέσα στην εφαρμογή)

- Thread στον server: υπολογίζει το επόμενο `SWITCH_DAILY_AT` (τοπική ώρα από `TZ`), κοιμάται μέχρι τότε (ελέγχει κάθε 30 δευτ.) και τρέχει το `run_daily()`. Αν η εφαρμογή ήταν κλειστή στην ώρα του, τρέχει **μία φορά** στην εκκίνηση όταν το `last_prices_run` είναι παλαιότερο από την τελευταία προγραμματισμένη ώρα (catch-up).
- `run_daily(notify)`:
  1. ανανέωση καταλόγου αν `last_catalog_run` είναι παλαιότερο από `SWITCH_CATALOG_EVERY_DAYS` ή λείπει,
  2. `run_parallel_price_watcher(scope="wanted", force_refresh=True)`,
  3. `telegram.notify_targets_hit()`.

  Σε εξαίρεση γράφει στο log και, αν το Telegram είναι ρυθμισμένο, στέλνει «ο ημερήσιος έλεγχος απέτυχε: <τύπος σφάλματος>».
- Το CLI `--daily` τρέχει το ίδιο μία φορά, για όποιον το θέλει από cron.
- **Κλείδωμα:** `fcntl.flock` στο `LOCK_PATH` για κατάλογο, έλεγχο τιμών, `--daily` και `POST /api/check`. Ο scheduler και το `--daily` περιμένουν έως 2 ώρες, το `POST /api/check` δίνει 409.
  - **Δοκιμάστηκε (11/12, Docker Desktop):** το flock δουλεύει host↔host και container↔container (π.χ. ο server και ένα `docker compose run --rm app --daily`). **Δεν** δουλεύει host↔container σε bind mount. Γι' αυτό δεν είναι η μόνη προστασία για το login από τον host.
  - **`--profile-login`:** πριν ανοίξει τον browser κάνει δύο ελέγχους. (1) Ελέγχει αν η εφαρμογή τρέχει: HTTP `GET http://127.0.0.1:<SWITCH_PORT>/` με timeout 2 δευτ. Αν πάρει οποιαδήποτε απάντηση, σταματά με «Η εφαρμογή τρέχει (π.χ. στο Docker). Σταμάτησέ την πρώτα: `docker compose stop`, και ξανατρέξε το login» και exit 1. (2) Παίρνει το `run_lock(wait_seconds=0)` για την περίπτωση native εφαρμογής στο ίδιο μηχάνημα. Ο έλεγχος δικτύου δουλεύει σε κάθε πλατφόρμα.

### 5. Telegram

Module `switch_cart_hunter/telegram.py`:

- `is_configured() -> bool`, `send_message(text) -> bool` (timeout 15 δευτ. Σε αποτυχία τυπώνει το `description`, **ποτέ** το token), `find_chat_id(token) -> str | None` (τελευταίο `message.chat.id` από `getUpdates`).
- `notify_targets_hit(send=send_message) -> int`: για κάθε παιχνίδι με `status='wanted'` και `target_price` εξετάζει **κάθε** τρέχουσα `store_listings` με `last_status='found'`, καινούργια ή μεταχειρισμένη. «Νέα επιτυχία» είναι μια γραμμή με `price <= target_price` που ικανοποιεί τον κανόνα μη-επανάληψης. **Ένα** μήνυμα ανά παιχνίδι με όλες τις νέες επιτυχίες του από τη φθηνότερη, και καταγραφή ανά (παιχνίδι, κατάστημα). Σε αποτυχία αποστολής δεν καταγράφεται τίποτα. Επιστρέφει πόσα μηνύματα στάλθηκαν.
- **Κανόνας μη-επανάληψης** *(αναθεωρημένος μετά το builder check)*: το κλειδί είναι (παιχνίδι, κατάστημα, **listing_url**). Μια **νέα αγγελία** (URL που δεν έχει σταλεί ποτέ για αυτό το παιχνίδι και κατάστημα) με τιμή ≤ στόχου στέλνει πάντα μία φορά. Έτσι δεν χάνεται αγγελία που ξαναμπαίνει μετά από πώληση. Για το **ίδιο URL** ξαναστέλνει μόνο αν η τιμή πέσει κάτω από την χαμηλότερη που έχει σταλεί για αυτό.
- Πίνακας:
  ```sql
  CREATE TABLE IF NOT EXISTS telegram_notifications (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
      store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
      price_eur REAL NOT NULL,
      listing_url TEXT NOT NULL,
      sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
  );
  CREATE INDEX IF NOT EXISTS idx_tg_game_store_url ON telegram_notifications(game_id, store_id, listing_url, price_eur);
  ```
- Μήνυμα (HTML, με escape):
  ```
  🎯 The Legend of Zelda: Echoes of Wisdom · στόχος 40,00 €
  • 37,84 € — Vinted (μεταχειρισμένο) <a href="URL">άνοιγμα</a>
  • 39,90 € — Skroutz (καινούργιο) <a href="URL">άνοιγμα</a>
  ```
- `--telegram-test` στέλνει «✅ Switch Cart Hunter: οι ειδοποιήσεις δουλεύουν». Exit code 1 σε αποτυχία.

### 6. JSON API και σελίδα

**API** (όταν υπάρχει `.env`):

| Route | Τι κάνει |
|---|---|
| `GET /` | `static/index.html`. Αν λείπει το `.env`, σερβίρει `static/setup.html`. |
| `GET /static/<allowlist>` | `index.html`, `app.js`, `app.css`, `setup.html`, `setup.js` |
| `GET /img/<id>` | όπως σήμερα |
| `GET /api/summary` | `{owned, total, watching, below_target, watchlist_cost, last_check, next_check, catalog_ready}` |
| `GET /api/games` | `[{id, title, year, metascore, main_hours, has_image, image_url, status, target_price, best_new:{price,store,trend}|null, best_used:{price,store,trend}|null, below_target}]` |
| `GET /api/games/<id>` | τα παραπάνω + `summary, developer, publisher, cart_code, msrp, players, listings:[{store, condition, title, price, url, checked_at}]` (αύξουσα τιμή), `history:[{store, condition, price, recorded_at}], lowest_ever` |
| `POST /api/games/<id>` | `{status?, target_price?}`. Άγνωστο status ή αρνητικός/μη αριθμητικός στόχος → 400. Στόχος σε `none` το κάνει `wanted`. Στα `owned` ο στόχος αγνοείται: δεν μετρά στο 🎯, δεν στέλνει Telegram. |
| `POST /api/check` | έλεγχος της watchlist και ειδοποιήσεις σε thread. 409 αν τρέχει ήδη. |
| `GET /api/check` | `{running, task:"prices"|"catalog"|null, completed, total, eta_seconds}` |
| `GET /api/export.csv` | όπως σήμερα |

- Όλα τα υπόλοιπα routes και ο κώδικας που υπήρχε μόνο γι' αυτά σβήνονται: `/api/history`, `/api/status`, `/api/ai-*`, `/api/auto-watch`, `/api/update`, `/api/bulk-update`, `/api/games-data`, `/api/scan-*`, `/api/trigger`, `render.py`, `bulk_update_user_items`, `run_queue_price_watcher`, `start_ai_eval_thread`.
- `trend` ανά κατάσταση: σύγκριση με την πιο πρόσφατη εγγραφή που είναι ≥30 μέρες παλιά. Τιμές `down`, `up`, `flat` ή `null`.

**Σελίδα:**
- **Μπάρα (sticky):** πρόοδος «12 / 196 · 6%», 👁 Παρακολουθώ, 🎯 Κάτω από στόχο (με κλικ φιλτράρει), 💶 κόστος watchlist, ⏱ τελευταίος/επόμενος έλεγχος, **⚡ Έλεγχος τώρα** (δείχνει πρόοδο όσο τρέχει) και **↓ CSV**. Δεύτερη γραμμή: αναζήτηση (`/`), καρτέλες **Όλα / Λείπουν / Παρακολουθώ / Τα έχω** με αριθμούς, ταξινόμηση (Αλφαβητικά, Φθηνότερα, Πιο κοντά στον στόχο, Νεότερα, Metascore).
- **Λίστα:** εξώφυλλο 16:9, τίτλος, «έτος · ★ · ώρες», 🎯 όταν είναι κάτω από στόχο, καλύτερη τιμή νέου και μεταχειρισμένου με κατάστημα και βέλος τάσης, στόχος, 👁. Όσα έχεις είναι αχνά. Default καρτέλα «Λείπουν». Η τελευταία καρτέλα και ταξινόμηση κρατιούνται στο `localStorage`.
- **Πλαϊνό πάνελ** (`role=dialog`, `Esc`/✕, `#game-<id>` στο URL ώστε το back να το κλείνει):
  - κεφαλίδα, εξώφυλλο, «✓ Το έχω / 👁 Παρακολουθώ», στόχος (σώζει με Enter ή όταν φύγει η εστίαση), περιγραφή με «περισσότερα», στοιχεία,
  - **Εξέλιξη τιμής:** SVG με step-γραμμή ανά (κατάστημα, κατάσταση), τα μεταχειρισμένα διακεκομμένα, γραμμή στόχου, 1Μ/3Μ/1Χ/Όλα, υπόμνημα, «χαμηλότερη ποτέ». Χωρίς δεδομένα δείχνει «Δεν υπάρχει ιστορικό ακόμα».
  - **Τρέχουσες τιμές:** από τη φθηνότερη, με link (`target=_blank rel=noopener`).
- **Κινητό (<760px):** η μπάρα σε δύο γραμμές, οι γραμμές της λίστας συμπτυγμένες, το πάνελ σε πλήρη οθόνη.
- Προσβασιμότητα: `aria-label`, επιστροφή εστίασης, πλοήγηση με πληκτρολόγιο. Ελληνικά παντού.

### 7. Docker

- **`Dockerfile`:**
  - Βάση `python:3.12-slim` και `pip install` από `requirements.txt`. Το `requirements.txt` παράγεται από το `Pipfile` με τις ίδιες ακριβείς εκδόσεις.
  - `playwright install --with-deps --no-shell chromium` (μόνο το πλήρες Chromium), μαζί με `tzdata` (να λύνεται το `TZ` του `.env`) και `libatomic1` (για να ξεκινά ο driver του Playwright). Μέγεθος image περίπου 1,8 GB.
  - Non-root χρήστης `app` (UID 1000), `ENV SWITCH_DATA_DIR=/data SWITCH_HOST=0.0.0.0`, `VOLUME /data`, `EXPOSE 8080`.
  - `HEALTHCHECK` στο `GET /api/summary` (ή `/` στο setup).
  - Το entrypoint είναι ο UI server. Τα CLI commands περνούν ως όρισμα, π.χ. `docker compose run --rm app --check-game …`.
- **`docker-compose.yml`:** service `app` με **και** `image: ${SWITCH_IMAGE:-ghcr.io/vgeroutskis/switch-cart-hunter:latest}` **και** `build: .`, `ports: ["127.0.0.1:8080:8080"]`, `volumes: ["./data:/data"]`, `restart: unless-stopped`, `shm_size: 1gb` (για το Chromium).
  - **Pull αλλιώς build.** Με την default πολιτική του Compose (`pull_policy: missing`) το `docker compose up` κατεβάζει το image από το registry αν δεν υπάρχει τοπικά. Αν το pull αποτύχει (δεν έχει δημοσιευτεί, είναι private, δεν υπάρχει δίκτυο), το Compose αγνοεί την αποτυχία επειδή η υπηρεσία έχει `build`, και το χτίζει τοπικά. Αυτό επιβεβαιώθηκε στον κώδικα του Compose (`pkg/compose/pull.go`) και θα επιβεβαιωθεί πρακτικά στο Task 7. Το `docker compose up --build` χτίζει πάντα τοπικά, και το `docker compose pull` φέρνει τη νέα έκδοση.
- **GitHub Container Registry (`ghcr.io`).** Υπάρχει, και είναι δωρεάν για δημόσια packages. Το `.github/workflows/docker.yml` έχει δύο jobs:
  - `test`: `pip install -r requirements.txt pytest`, `playwright install --with-deps chromium`, `pytest -q`.
  - `image`: τρέχει μόνο αν περάσει το `test`. Κάνει `docker/setup-qemu-action`, `docker/setup-buildx-action`, login στο `ghcr.io` με `GITHUB_TOKEN` (`permissions: packages: write`) και `docker/build-push-action` για `linux/amd64,linux/arm64`. Tags: `latest` σε push στο `main`, `X.Y.Z` και `X.Y` σε git tag `vX.Y.Z` (μέσω `docker/metadata-action`). Labels OCI με τον σύνδεσμο του repo, ώστε το package να συνδεθεί με το repo.
  - Το όνομα image είναι `ghcr.io/${{ github.repository_owner }}/switch-cart-hunter`, σε πεζά.
  - Το πρώτο package στο GitHub είναι private από προεπιλογή. Το README λέει στον κάτοχο του repo να το κάνει **public** μία φορά (Package settings → Change visibility), αλλιώς οι άλλοι δεν μπορούν να κάνουν pull και το compose πέφτει στο build.
  - **Το placeholder πρέπει να είναι έγκυρο όνομα image**, γιατί αλλιώς το Compose αποτυγχάνει στο parse πριν φτάσει στο build: όχι `<…>`, όχι κεφαλαία. Ο χρήστης είναι `vgeroutskis` (από `gh api user`), οπότε το compose γράφει `image: ${SWITCH_IMAGE:-ghcr.io/vgeroutskis/switch-cart-hunter:latest}`. Το προτεινόμενο repo είναι `github.com/vgeroutskis/switch-cart-hunter` (δεν υπάρχει ακόμα). Αν όποιος κάνει fork θέλει δικό του image, ορίζει `SWITCH_IMAGE`.
- **`.dockerignore`:** `data/`, `.env`, `*.db*`, `.git`, `.superpowers`, `tests/fixtures/raw`, `__pycache__`, `images/`.
- **Login στα σάιτ με Docker:** `docker compose stop`, μετά στο host `pipenv install`, `pipenv run playwright install chromium` και `SWITCH_DATA_DIR=./data pipenv run python -m switch_cart_hunter --profile-login`, μετά `docker compose start`. Χρησιμοποιεί τον **ίδιο** φάκελο `./data/profile` που βλέπει το container, και δοκιμάστηκε ότι τα cookies διαβάζονται μέσα στο container. Το login αρνείται να ξεκινήσει όσο η εφαρμογή απαντά στο port της (§4), γιατί το flock δεν συντονίζει host και container. Ο wizard (βήμα 5) και το README δίνουν αυτές τις εντολές με τη σειρά.
- **Εκκίνηση:** πάντα `python -m switch_cart_hunter [ορίσματα]` (πακέτο `switch_cart_hunter`). Στο Dockerfile: `ENTRYPOINT ["python", "-m", "switch_cart_hunter"]`.
- **UID:** το container τρέχει με UID 1000 από προεπιλογή, ρυθμιζόμενο με `user:` στο compose, ώστε τα αρχεία στο `./data` να ανήκουν στον χρήστη του host.

### 8. Open source

- `LICENSE`: MIT, με όνομα κατόχου από το git config.
- `CONTRIBUTING.md` (ελληνικά με αγγλική εισαγωγή):
  - στήσιμο περιβάλλοντος (pipenv, `playwright install chromium`, Docker),
  - ροή εργασίας: fork/branch, conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`),
  - κάθε αλλαγή συμπεριφοράς χρειάζεται test, και πριν από το PR περνούν `pytest -q`,
  - καμία νέα εξάρτηση χωρίς issue/συζήτηση πρώτα,
  - κανόνες κώδικα: οι ίδιοι με το `AGENTS.md`, χωρίς επανάληψη, με παραπομπή,
  - πώς ανοίγεις issue και PR,
  - προσθήκη νέου καταστήματος βήμα-βήμα: `StoreSpec`, fixture, tests.
- `.github/pull_request_template.md`: checklist (tests, docs/README, `.env.example` αν άλλαξε ρύθμιση, κανένα μυστικό ή απόλυτη διαδρομή, screenshots για αλλαγές στο UI).
- `.github/ISSUE_TEMPLATE/bug_report.md` και `feature_request.md`.
- `SECURITY.md`: πώς αναφέρεις ευπάθεια ιδιωτικά (GitHub private vulnerability reporting) και τι είναι εντός πεδίου (wizard/`.env`, Host/CSRF, tokens).
- `AGENTS.md`: κανόνες για coding agents, **η μόνη πηγή** για αυτούς. Το `CLAUDE.md` περιέχει μόνο `@AGENTS.md` (παραπομπή). Περιέχει:
  - τι κάνει το project και χάρτη φακέλων/modules,
  - εντολές: εγκατάσταση, εκτέλεση, tests, Docker,
  - **αμετακίνητοι κανόνες:**
    - το `.env` είναι η μόνη πηγή ρυθμίσεων· καμία ρύθμιση στο UI πέρα από τον wizard,
    - UI και μηνύματα στα ελληνικά,
    - κανένα token ή κλειδί σε log, απάντηση API, test ή commit,
    - ποτέ κώδικας πάνω στο `data/` του χρήστη· tests μόνο με συνθετικές βάσεις σε `tmp_path`,
    - καμία απόλυτη διαδρομή (`/home/…`, `/Users/…`, `C:\…`) σε αρχεία· σχετικές διαδρομές ή `config.DATA_DIR`,
    - καμία παράκαμψη captcha, Cloudflare, login wall ή IP block,
    - λάθος τιμή αποθηκευμένη ως `found` είναι χειρότερη από `not_found`: κάθε τιμή περνά από `detail_price` ή `verify_ai_price`,
    - καμία νέα runtime εξάρτηση χωρίς ρητή έγκριση,
    - Host allowlist και CSRF guard σε κάθε νέο route,
    - τιμές ως `config.X` τη στιγμή της χρήσης (για το `reload()`),
  - στυλ: μικρές αλλαγές, υπάρχοντα patterns, comments μόνο για το «γιατί», conventional commits, staging κατά path,
  - **ορισμός του «τελείωσε»:** νέα/ενημερωμένα tests, `pytest -q` πράσινο, `tests/test_repo_hygiene.py` πράσινο, README και `.env.example` ενημερωμένα αν άλλαξε συμπεριφορά ή ρύθμιση, screenshot για αλλαγή στο UI,
  - τι **δεν** κάνει ένας agent: push/force-push, αλλαγή άδειας, διαγραφή δεδομένων χρήστη, απενεργοποίηση tests.
- **Απόλυτες διαδρομές:** καθαρίστηκαν και από το ιστορικό του git (11/12/2026, `git filter-repo --replace-text` στο `main`, force push στο private repo). Το `tests/test_repo_hygiene.py` το φυλάει από εδώ και πέρα.
- `README.md` (ελληνικά, με σύντομη αγγλική περιγραφή στην αρχή), πλήρες:
  - τι κάνει, με screenshot,
  - απαιτήσεις,
  - γρήγορη εκκίνηση με Docker (`git clone`, `docker compose up -d`, άνοιγμα `http://localhost:8080`, wizard),
  - εκτέλεση χωρίς Docker (pipenv, `playwright install chromium`, εκκίνηση),
  - ο wizard βήμα-βήμα: Telegram bot, chat id, κλειδιά AI και πού βγαίνουν,
  - login στα καταστήματα (`--profile-login`, με και χωρίς Docker),
  - πώς δουλεύουν οι ειδοποιήσεις και ο ημερήσιος έλεγχος,
  - όλες οι μεταβλητές του `.env` σε πίνακα,
  - όλες οι εντολές CLI,
  - backup και επαναφορά του `data/`, πώς ξανατρέχεις τον wizard,
  - πίνακας καταστημάτων με το τι υποστηρίζεται και τι μπλοκάρει,
  - αντιμετώπιση προβλημάτων (Cloudflare, κλειδιά AI, Telegram, δικαιώματα του `data/`),
  - περιορισμοί και σημείωση για τους όρους χρήσης των σάιτ,
  - ανάπτυξη και tests,
  - άδεια.
- Έλεγχος ότι δεν υπάρχουν μυστικά: `git log -p` σε όλο το ιστορικό για κλειδιά/tokens. Ο αρχικός έλεγχος στις 11/12 δεν βρήκε τίποτα. Τα fixtures δεν έχουν προσωπικά στοιχεία ή cookies. Όλα τα test fixtures που χρειάζονται τη βάση του χρήστη (`tmp_db`) αντικαθίστανται από συνθετικές βάσεις, ώστε τα tests να τρέχουν σε καθαρό clone.
- Οι προσωπικές απόλυτες διαδρομές αφαιρούνται από docs και κώδικα. Τα docs/specs και τα docs/plans μένουν στο repo ως ιστορικό σχεδιασμού.

## Τι αποφάσισε ο χρήστης

- Μπάρα πάνω, λίστα με εξώφυλλα και τιμές, πλαϊνό πάνελ με περιγραφή και εξέλιξη τιμής.
- Κανένα AI και καμία παραμετροποίηση στο UI, μόνο CSV. Το `.env` είναι η μόνη πηγή.
- Telegram μόνο όταν η τιμή πιάσει τον στόχο. Στο site φαίνεται κάθε τιμή.
- Μία φορά τη μέρα για όλη τη watchlist.
- Docker, άδεια βάση στην εκκίνηση, wizard στον browser με οδηγίες για όλα, πλήρες README, open source.

## Αποφάσεις του σχεδιαστή

- Ένα μήνυμα ανά παιχνίδι. Μη-επανάληψη ανά (παιχνίδι, κατάστημα), μόνο για χαμηλότερη τιμή. Αποτυχία αποστολής → ξαναδοκιμάζει στο επόμενο τρέξιμο.
- Στόχος σε παιχνίδι με `none` το κάνει `wanted`. Στα `owned` ο στόχος αγνοείται.
- Τάση ανά κατάσταση σε σύγκριση με πριν από 30 μέρες.
- Scheduler μέσα στην εφαρμογή με catch-up, αντί για systemd.
- Κλείδωμα αρχείου ανάμεσα σε όλες τις σαρώσεις και το `--profile-login`.
- Ο wizard απενεργοποιείται μόλις γραφτεί το `.env`. Στο Docker δέχεται μόνο αιτήματα από τον υπολογιστή σου.
- Τα υπάρχοντα δεδομένα του χρήστη μεταφέρονται στο `data/`. Η «άδεια βάση» αφορά νέες εγκαταστάσεις.
- MIT. README στα ελληνικά με αγγλική εισαγωγή. UI στα ελληνικά.
- Login στα σάιτ εκτός container, πάνω στον κοινό φάκελο `data/`.

## Τι μένει στον builder

- CSS, χρώματα καταστημάτων, ακριβές κείμενο οδηγιών (με το περιεχόμενο του §3).
- Το tag του Playwright image. Ταίριασμα Python και Playwright εκδόσεων.
- Ονόματα εσωτερικών συναρτήσεων.
- Το `GET /api/games` να φορτώνει τα 196 παιχνίδια σε κάτω από 300 ms.
