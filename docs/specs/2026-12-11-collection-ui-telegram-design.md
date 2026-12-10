# Νέο UI συλλογής, ειδοποιήσεις Telegram, ημερήσιος έλεγχος

## Γιατί

Ο χρήστης θέλει να αποκτήσει **και τα 196** Switch exclusives. Η εφαρμογή γίνεται εργαλείο ολοκλήρωσης συλλογής:

1. σημειώνει όσα έχει (Owned),
2. από τα υπόλοιπα διαλέγει ποια παρακολουθεί (Watchlist, με στόχο τιμής),
3. μία φορά τη μέρα γίνεται έλεγχος τιμών για τη watchlist, και όταν μια τιμή πιάσει τον στόχο του έρχεται μήνυμα στο **Telegram**.

Το σημερινό UI είναι γεμάτο κουμπιά και ρυθμίσεις: 9 ενέργειες, 10 φίλτρα, 7 dropdown, AI modal, επιλογή καταστημάτων, ουρά. Το γράφημα ιστορικού ενώνει όλα τα καταστήματα σε μία γραμμή και παραπλανά.

## Στόχοι

- Νέα σελίδα: **μπάρα στην κορυφή** με στοιχεία, **λίστα** με εξώφυλλα και τιμές, και **πλαϊνό πάνελ** με περιγραφή και εξέλιξη τιμής όταν πατάς ένα παιχνίδι (mockup `layout-v3` στο `.superpowers/brainstorm/`, εγκεκριμένη κατεύθυνση).
- **Καμία παραμετροποίηση από το UI.** Όλες οι ρυθμίσεις ζουν στο `.env`, που είναι η μόνη πηγή (single source of truth). Το UI έχει μόνο ενέργειες: «⚡ Έλεγχος τώρα» και «↓ CSV».
- Ειδοποίηση Telegram **μόνο** όταν η καλύτερη τιμή φτάσει ή πέσει κάτω από τον στόχο του παιχνιδιού.
- Αυτόματος ημερήσιος έλεγχος της watchlist με systemd timer. Ο κατάλογος ανανεώνεται μία φορά την εβδομάδα.

## Μη-στόχοι

- Ρυθμίσεις, AI, evals, κλειδιά, επιλογή καταστημάτων ή ουρά στο UI.
- Ειδοποιήσεις για παιχνίδια χωρίς στόχο, ημερήσιες συνόψεις, νέα χαμηλά χωρίς στόχο.
- Bot που δέχεται εντολές από το Telegram. Είναι μόνο αποστολή.
- Νέα καταστήματα, αλλαγές στη λογική εύρεσης τιμών.
- Login, πολλοί χρήστες. Η εφαρμογή ακούει μόνο στο localhost.

## Αντι-στόχοι

- Το ίδιο μήνυμα Telegram κάθε μέρα για την ίδια τιμή (spam).
- Ρύθμιση που αλλάζει από δύο σημεία (UI και `.env`).
- Μήνυμα με λάθος τιμή ή λάθος παιχνίδι. Ισχύουν οι ίδιοι κανόνες επαλήθευσης τιμής με σήμερα.
- Το token του bot σε log, σε απάντηση του server ή στο git.

## Περιορισμοί

- Python 3.15, pipenv venv, χωρίς νέες runtime εξαρτήσεις. Το Telegram θέλει μόνο `urllib`, και το front-end απλό HTML/CSS/JS χωρίς build ή framework.
- Υπάρχει ήδη: `user_collection` (status `none|owned|wanted`, `target_price`, `notes`), `store_listings`, `price_history`, `app_meta` (`last_prices_run`, `last_catalog_run`), `game_images`, `/img/<id>`, `build_export_csv`, `run_parallel_price_watcher(scope="wanted")`, `run_catalog_scrape`.
- systemd user session τρέχει και ο χρήστης έχει `Linger=yes`, οπότε τα timers τρέχουν και χωρίς login.
- Telegram Bot API: `POST https://api.telegram.org/bot<token>/sendMessage` με JSON `{chat_id, text, parse_mode:"HTML", link_preview_options:{is_disabled:true}}`. Η απάντηση έχει `ok` και, σε αποτυχία, `description`.

## Προσεγγίσεις

- **1. Νέα στατική σελίδα + JSON API (επιλέχθηκε).** `index.html` + `app.js` + `app.css` στο `web/static/`. Ο server δίνει JSON. Το `web/render.py` (HTML σε f-string) σβήνεται. Η σελίδα γίνεται ελαφρύτερη, ελέγχεται με tests στο API και συντηρείται εύκολα.
- **2. Ανανέωση στυλ της σημερινής σελίδας.** Απορρίφθηκε, γιατί κρατά όλη την περιττή πολυπλοκότητα.

## Σχεδιασμός

### 1. Ρυθμίσεις: μόνο `.env`

| Μεταβλητή | Default | Χρήση |
|---|---|---|
| `SWITCH_HOST` / `SWITCH_PORT` | `127.0.0.1` / `8080` | UI server |
| `SWITCH_WORKERS` | `10` | παράλληλοι workers (υπάρχει ήδη) |
| `SWITCH_CACHE_TTL_SECONDS` | `3600` | cache τιμών για το «⚡ Έλεγχος τώρα» |
| `SWITCH_DAILY_AT` | `09:00` | ώρα ημερήσιου ελέγχου (timer + «επόμενος έλεγχος» στη μπάρα) |
| `SWITCH_CATALOG_EVERY_DAYS` | `7` | ανανέωση καταλόγου μέσα στον ημερήσιο έλεγχο |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | ειδοποιήσεις. Αν λείπουν, το Telegram είναι ανενεργό και εμφανίζεται μία προειδοποίηση στο log. |
| `SWITCH_AI_MODELS`, `SWITCH_AI_ENABLED`, `SWITCH_AI_*_RPM`, κλειδιά | όπως σήμερα | AI |

- Ο πίνακας `ai_runtime_settings` και όλος ο κώδικας που τον διαβάζει ή γράφει **σβήνονται**: `providers.load_ai_runtime_settings` διαβάζει μόνο `.env`, το migration κάνει `DROP TABLE IF EXISTS ai_runtime_settings`. Στη νέα βάση είναι ήδη άδειος.
- Σβήνονται τα CLI flags που είναι ρυθμίσεις ή αφορούν τον scheduler του UI: `--host`, `--port`, `--workers`, `--cache-ttl`, `--auto-watch`, `--auto-catalog`, `--catalog-hours`, `--price-minutes`, `--no-scheduler`. Μαζί τους φεύγει ο scheduler μέσα στον UI server (`scheduler_loop`, `RUNTIME_STATE["auto_*"]`), γιατί τον αντικαθιστά το timer.
- Μένουν τα flags που είναι **ενέργειες**: `--only-prices`, `--only-catalog`, `--daily`, `--check-game/--check-store`, `--profile-login`, `--fb-login`, `--run-ai-evals`, `--telegram-test`, `--install-timer`, `--visible`.
- Το `.env.example` ενημερώνεται με όλες τις μεταβλητές και ένα σχόλιο για το καθένα.

### 2. Ημερήσιος έλεγχος (`--daily`)

1. Αν `last_catalog_run` είναι παλαιότερο από `SWITCH_CATALOG_EVERY_DAYS` μέρες ή δεν υπάρχει, τρέχει πρώτα `run_catalog_scrape`.
2. `run_parallel_price_watcher(scope="wanted", force_refresh=True)`: χωρίς cache, πάντα φρέσκες τιμές.
3. `telegram.notify_targets_hit()` (ενότητα 3).
4. Exit code 0. Σε εξαίρεση το exit code είναι 1, και αν υπάρχει Telegram στέλνεται σύντομο μήνυμα «ο ημερήσιος έλεγχος απέτυχε: <τύπος σφάλματος>».

`--install-timer` γράφει και ενεργοποιεί:
- `~/.config/systemd/user/switch-watch.service`: `Type=oneshot`, `WorkingDirectory=<repo>`, `ExecStart=<venv python> <repo>/SwitchExclusiveGames_freellmapi.py --daily`.
- `~/.config/systemd/user/switch-watch.timer`: `OnCalendar=*-*-* <SWITCH_DAILY_AT>:00`, `Persistent=true`, ώστε αν ο υπολογιστής ήταν κλειστός, ο έλεγχος να τρέξει μόλις ανοίξει.

Μετά τρέχει `systemctl --user daemon-reload && systemctl --user enable --now switch-watch.timer` και τυπώνει το `systemctl --user list-timers switch-watch.timer`. Αν αλλάξει το `SWITCH_DAILY_AT`, ξανατρέχεις το `--install-timer`. Τα logs είναι στο `journalctl --user -u switch-watch`.

### 3. Telegram

Νέο module `switch_watch/telegram.py`:

- `send_message(text: str) -> bool`: POST στο Bot API με timeout 15 δευτ. Επιστρέφει `ok`. Σε αποτυχία τυπώνει το `description`, ποτέ το token.
- `notify_targets_hit() -> int`: για κάθε παιχνίδι με `status='wanted'` και `target_price` δεν είναι NULL, εξετάζει **κάθε** τρέχουσα γραμμή `store_listings` με `last_status='found'`, καινούργιο ή μεταχειρισμένο, ανά κατάστημα. Μια γραμμή είναι «νέα επιτυχία» όταν `price <= target_price` **και** ισχύει ο κανόνας μη-επανάληψης παρακάτω. Για κάθε παιχνίδι με τουλάχιστον μία νέα επιτυχία στέλνεται **ένα** μήνυμα που απαριθμεί όλες τις νέες επιτυχίες του από τη φθηνότερη, και καταγράφεται μία γραμμή ανά (παιχνίδι, κατάστημα). Επιστρέφει πόσα μηνύματα στάλθηκαν. Αν η αποστολή αποτύχει δεν καταγράφεται τίποτα, ώστε να ξαναδοκιμάσει στο επόμενο τρέξιμο. *(Απόφαση σχεδιαστή μετά το builder check.)*
- Νέος πίνακας:
  ```sql
  CREATE TABLE IF NOT EXISTS telegram_notifications (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
      store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
      price_eur REAL NOT NULL,
      listing_url TEXT NOT NULL,
      sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
  );
  CREATE INDEX IF NOT EXISTS idx_tg_game_store ON telegram_notifications(game_id, store_id, price_eur);
  ```
- **Κανόνας μη-επανάληψης:** ξαναστέλνει για το ίδιο (παιχνίδι, κατάστημα) μόνο αν η νέα τιμή είναι **χαμηλότερη** από την χαμηλότερη που έχει ήδη σταλεί για αυτό το ζεύγος. Ένα άλλο κατάστημα κάτω από τον στόχο στέλνει κανονικά. Αλλαγή στόχου δεν σβήνει το ιστορικό ειδοποιήσεων.
- Μήνυμα (HTML, με escape στα κείμενα από σάιτ), ένα ανά παιχνίδι:
  ```
  🎯 The Legend of Zelda: Echoes of Wisdom · στόχος 40,00 €
  • 37,84 € — Vinted (μεταχειρισμένο) <a href="URL">άνοιγμα</a>
  • 39,90 € — Skroutz (καινούργιο) <a href="URL">άνοιγμα</a>
  ```
- `--telegram-test` στέλνει «✅ Switch Exclusives: οι ειδοποιήσεις δουλεύουν» και τυπώνει αποτέλεσμα. Exit code 1 αν αποτύχει ή αν λείπουν οι μεταβλητές.

### 4. JSON API (`web/server.py`)

| Route | Τι κάνει |
|---|---|
| `GET /` | σερβίρει `static/index.html` |
| `GET /static/{index.html,app.js,app.css}` | allowlist (όπως σήμερα) |
| `GET /img/<id>` | όπως σήμερα |
| `GET /api/summary` | `{owned, total, watching, below_target, watchlist_cost, last_check, next_check, checking}` |
| `GET /api/games` | λίστα όλων: `{id, title, year, metascore, main_hours, has_image, image_url, status, target_price, best_new:{price,store,trend}|null, best_used:{price,store,trend}|null, below_target}` |
| `GET /api/games/<id>` | λεπτομέρειες: τα παραπάνω + `summary, developer, publisher, cart_code, msrp, players, listings:[{store, condition, title, price, url, checked_at}] (αύξουσα τιμή), history:[{store, condition, price, recorded_at}], lowest_ever` |
| `POST /api/games/<id>` | body `{status?: "none"|"owned"|"wanted", target_price?: number|null}`, επιστρέφει το ενημερωμένο παιχνίδι. Έλεγχος εισόδου: άγνωστο status ή αρνητικός/μη αριθμητικός στόχος δίνει 400. **Στόχος και κατάσταση:** στόχος σε παιχνίδι με `none` το κάνει αυτόματα `wanted`. Στα `owned` ο στόχος μένει αποθηκευμένος αλλά αγνοείται (δεν μετράει στο 🎯, δεν στέλνει Telegram). Το 🎯 και το `below_target` ισχύουν μόνο για `wanted`. |
| `POST /api/check` | ξεκινά σε thread τον έλεγχο της watchlist, με τον ίδιο κώδικα με το `--daily` βήματα 2–3, cache `SWITCH_CACHE_TTL_SECONDS`. Δίνει 409 αν τρέχει ήδη, σε αυτό ή σε άλλο process (βλ. κλείδωμα). |
| `GET /api/check` | πρόοδος `{running, completed, total, eta_seconds}` (από `RUNTIME_STATE`, όπως το σημερινό `/api/status`) |
| `GET /api/export.csv` | όπως σήμερα |

**Κλείδωμα μεταξύ processes:** ο ημερήσιος έλεγχος (`--daily`, `--only-prices`, `--only-catalog`) και το `POST /api/check` παίρνουν `fcntl.flock` στο `<repo>/.switch-watch.lock` (στο `.gitignore`). Το `--daily` **περιμένει** μέχρι να ελευθερωθεί, με όριο 2 ώρες, ώστε ένας χειροκίνητος έλεγχος να μη χάνει το πρωινό τρέξιμο. Το `POST /api/check` δεν περιμένει και δίνει 409. Το lock αφορά και το αυθεντικό browser profile (Facebook). *(Απόφαση σχεδιαστή.)*

Όλα τα υπόλοιπα routes **σβήνονται**: `/api/history`, `/api/status`, `/api/ai-status`, `/api/ai-settings`, `/api/ai-evals`, `/api/ai-reindex`, `/api/auto-watch`, `/api/update`, `/api/bulk-update`, `/api/games-data`, `/api/scan-queue`, `/api/scan-batch`, `/api/trigger`. Μαζί τους φεύγουν όσα σκοπό είχαν μόνο αυτά: `render.py`, `bulk_update_user_items`, `run_queue_price_watcher` κ.λπ. Ο builder επιβεβαιώνει με grep ότι δεν τα καλεί τίποτα άλλο.

`trend`: **ανά κατάσταση** (`best_new.trend`, `best_used.trend`). Συγκρίνει τη σημερινή καλύτερη τιμή εκείνης της κατάστασης με την καλύτερη εκείνης της κατάστασης πριν από ≥30 μέρες στο `price_history` (η πιο πρόσφατη εγγραφή που είναι τουλάχιστον 30 μέρες παλιά). Τιμές `down`, `up`, `flat` ή `null` αν δεν υπάρχουν δεδομένα. `next_check`: η επόμενη φορά που θα είναι `SWITCH_DAILY_AT` τοπική ώρα.

### 5. Σελίδα (`web/static/`)

- **Μπάρα (sticky):** τίτλος, πρόοδος «12 / 196 · 6%» με γραμμή, 👁 Παρακολουθώ N, 🎯 Κάτω από στόχο N (με κλικ φιλτράρει), 💶 κόστος watchlist (άθροισμα καλύτερων τιμών), ⏱ τελευταίος/επόμενος έλεγχος, κουμπιά **⚡ Έλεγχος τώρα** (κατά τη διάρκεια δείχνει πρόοδο «3/20 · ~1 λεπτό») και **↓ CSV**. Δεύτερη γραμμή: αναζήτηση (το `/` εστιάζει), καρτέλες **Όλα / Λείπουν / Παρακολουθώ / Τα έχω** με αριθμούς, ταξινόμηση: Αλφαβητικά, Φθηνότερα, Πιο κοντά στον στόχο, Κυκλοφορία (νεότερα), Metascore.
- **Λίστα:** γραμμή = εξώφυλλο 16:9 (`/img/<id>` ή `image_url`), τίτλος, «έτος · ★ metascore · ώρες», σήμα 🎯 όταν είναι κάτω από στόχο, καλύτερη τιμή νέου και μεταχειρισμένου με κατάστημα και βέλος τάσης, στόχος, κουμπί 👁. Όσα έχεις εμφανίζονται αχνά με «✓ το έχεις». Default καρτέλα: **Λείπουν**, ταξινόμηση Αλφαβητικά. Η επιλογή καρτέλας και ταξινόμησης κρατιέται στο `localStorage` (δεν είναι ρύθμιση, είναι η τελευταία προβολή).
- **Πλαϊνό πάνελ** (κλικ σε γραμμή, `Esc` ή ✕ κλείνει, κλειδί `#game-<id>` στο URL ώστε το back να κλείνει): τίτλος, developer, έτος, ★, ώρες, εξώφυλλο, κουμπιά **✓ Το έχω / 👁 Παρακολουθώ** και **Στόχος** (input που σώζει με Enter ή όταν φύγει η εστίαση), περιγραφή (συμπτυγμένη με «περισσότερα»), στοιχεία (cart code, MSRP, παίκτες).
  - **Εξέλιξη τιμής:** SVG γράφημα με step-γραμμή **ανά κατάστημα και κατάσταση** (κάθε κατάστημα δικό του χρώμα, τα μεταχειρισμένα διακεκομμένα), διακεκομμένη κίτρινη γραμμή στόχου, επιλογή διαστήματος 1Μ / 3Μ / 1Χ / Όλα (default Όλα), υπόμνημα και «χαμηλότερη ποτέ». Με ένα μόνο σημείο δείχνει τελεία, χωρίς ιστορικό δείχνει «Δεν υπάρχει ιστορικό ακόμα».
  - **Τρέχουσες τιμές:** πίνακας καταστημάτων από τη φθηνότερη, με κατάσταση, τιμή, «πριν X ώρες» και link (`target=_blank`, `rel=noopener`).
- **Κινητό (<760px):** η μπάρα συμπτύσσεται σε δύο γραμμές (πρόοδος + κουμπιά, μετά αναζήτηση και καρτέλες με οριζόντιο scroll), οι γραμμές γίνονται εξώφυλλο + τίτλος + καλύτερη τιμή, και το πάνελ ανοίγει σε πλήρη οθόνη.
- **Προσβασιμότητα:** κουμπιά με `aria-label`, πάνελ με `role="dialog"` και επιστροφή εστίασης στη γραμμή όταν κλείνει, πλοήγηση με πληκτρολόγιο (Tab και Enter ανοίγει).
- Ελληνικά παντού, ίδια σκούρα παλέτα με το mockup.

## Τι αποφάσισε ο χρήστης

- Μπάρα πάνω, λίστα με εξώφυλλα και τιμές, πλαϊνό πάνελ με περιγραφή και εξέλιξη τιμής.
- Στο UI κανένα AI και καμία παραμετροποίηση, μόνο CSV. Το `.env` είναι η μόνη πηγή ρυθμίσεων.
- Telegram μόνο όταν η τιμή φτάσει ή πέσει κάτω από τον στόχο. Στο site φαίνεται κάθε τιμή που βρέθηκε.
- Μία φορά τη μέρα για όλη τη watchlist.

## Αποφάσεις του σχεδιαστή (μπορεί να τις αλλάξει ο χρήστης)

- Κανόνας μη-επανάληψης ανά (παιχνίδι, κατάστημα): μήνυμα μόνο για χαμηλότερη τιμή από όσες έχουν ήδη σταλεί.
- systemd user timer στις 09:00 (`SWITCH_DAILY_AT`) με `Persistent=true`. Ο κατάλογος ανανεώνεται κάθε 7 μέρες μέσα στο ίδιο τρέξιμο.
- Σβήνονται τα setting-flags του CLI και ο scheduler του UI server.
- Default καρτέλα «Λείπουν». Η τελευταία προβολή κρατιέται στο `localStorage`.
- Μήνυμα αποτυχίας του ημερήσιου ελέγχου στο Telegram.

## Τι μένει στον builder

- Ακριβής διάταξη CSS και χρώματα καταστημάτων στο γράφημα.
- Ονόματα εσωτερικών συναρτήσεων πέρα από τα παραπάνω.
- Αν τα δεδομένα του `GET /api/games` θα βγαίνουν με ένα ή περισσότερα SQL queries, αρκεί όλα τα 196 να φορτώνουν σε κάτω από 300 ms.
