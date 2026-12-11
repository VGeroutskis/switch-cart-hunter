# 🎮 Switch Cart Hunter

![Switch Cart Hunter](docs/screenshot.png)

**English summary.** Switch Cart Hunter is a self-hosted tracker for Nintendo Switch cartridges. It downloads a catalog of Switch games, lets you mark what you own or want, sets a target price, and checks Greek and European shops (new and second-hand) once a day. When a price reaches your target it sends a Telegram message. It runs in Docker (recommended) or natively on Linux, has a small local web UI, and keeps everything in one `data/` folder. An AI model (bring your own free API key) decides whether a listing is the right game. It never bypasses captchas, Cloudflare or login walls. Not affiliated with Nintendo. The rest of this README is in Greek.

> **Αποποίηση:** Το έργο δεν σχετίζεται με τη Nintendo. «Nintendo» και «Switch» είναι κατοχυρωμένα σήματα των κατόχων τους.

## Τι κάνει

- Κατεβάζει κατάλογο παιχνιδιών Switch (εξώφυλλα, Metascore, διάρκεια, περιγραφή).
- Σημειώνεις ποια **έχεις** και ποια **παρακολουθείς**, και βάζεις **τιμή-στόχο**.
- Μία φορά τη μέρα ελέγχει 10 καταστήματα για νέο και μεταχειρισμένο, κρατά ιστορικό τιμών και δείχνει γράφημα εξέλιξης.
- Όταν μια αγγελία πιάσει τον στόχο, στέλνει μήνυμα στο **Telegram** (μία φορά ανά αγγελία, ξανά μόνο αν η τιμή πέσει ακόμα).
- Τοπική σελίδα στο `http://localhost:8080`, εξαγωγή σε CSV.

## Απαιτήσεις

- **Docker** με Docker Compose (προτείνεται· Linux, macOS, Windows), **ή** Linux με Python 3.12, `pipenv`.
- Λογαριασμός Telegram (για ειδοποιήσεις) και τουλάχιστον ένα κλειδί AI (υπάρχουν δωρεάν επίπεδα, βλ. παρακάτω). Χωρίς κλειδί AI η συλλογή και η watchlist δουλεύουν, **η εύρεση τιμών όχι**.
- macOS και Windows: υποστηρίζονται μόνο μέσω Docker.

## Γρήγορη εκκίνηση με Docker

```bash
git clone https://github.com/VGeroutskis/switch-cart-hunter.git
cd switch-cart-hunter
mkdir -p data
docker compose up -d
```

Άνοιξε το <http://localhost:8080>. Την πρώτη φορά εμφανίζεται ο [wizard](#ο-wizard-πρώτης-εκτέλεσης). Μετά κατεβαίνει ο κατάλογος (λίγα λεπτά). Το `mkdir -p data` πρέπει να γίνει πριν το πρώτο `up`: αλλιώς το Docker δημιουργεί τον φάκελο ως root και η εφαρμογή (UID 1000) δεν μπορεί να γράψει σε αυτόν.

- Το `docker compose up` κατεβάζει το έτοιμο image `ghcr.io/vgeroutskis/switch-cart-hunter:latest`. Αν δεν μπορεί (δεν έχει δημοσιευτεί, είναι private, δεν έχεις δίκτυο), το **χτίζει τοπικά** από το `Dockerfile` (μεγάλο image, ~1,8 GB, με Chromium). `docker compose up -d --build` χτίζει πάντα τοπικά.
- Αν έκανες fork και θέλεις το δικό σου image: `SWITCH_IMAGE=ghcr.io/<χρήστης>/switch-cart-hunter:latest docker compose up -d`. (Ο κάτοχος του repo πρέπει να κάνει το package **public** μία φορά: GitHub → Packages → Package settings → Change visibility, αλλιώς οι άλλοι δεν μπορούν να το κατεβάσουν.)
- Το compose δημοσιεύει το port **μόνο** στο `127.0.0.1:8080`, και τα δεδομένα μένουν στον φάκελο `./data` δίπλα στο repo. Το container τρέχει με UID 1000· αν ο χρήστης σου έχει άλλο, ξεσχολίασε το `user:` στο `docker-compose.yml` και βάλε το δικό σου `uid:gid` (`id -u`, `id -g`).
- **Μην αλλάξεις το `SWITCH_PORT` στο Docker** (το healthcheck και το port mapping περιμένουν `8080` μέσα στο container). Για άλλο port στον υπολογιστή σου άλλαξε μόνο την αριστερή πλευρά του mapping, π.χ. `"127.0.0.1:9090:8080"`.
- Το FreeLLMAPI στον host φαίνεται από το container ως `http://host.docker.internal:3001/v1` (το compose το ορίζει, και ο wizard το προσυμπληρώνει). Το gateway πρέπει να ακούει στο `0.0.0.0`, όχι μόνο στο `127.0.0.1`, αλλιώς το container δεν το φτάνει.
- **Μην ορίσεις** `TZ` (ή άλλο `SWITCH_*`) στο `environment` του compose εκτός αν θες να υπερισχύσει του `.env`: μια μεταβλητή του OS κερδίζει πάντα. Η ζώνη ώρας γράφεται από τον wizard στο `data/.env`.

Χρήσιμα: `docker compose logs -f`, `docker compose stop`, `docker compose pull` (νέα έκδοση).

## Εκτέλεση χωρίς Docker (Linux)

```bash
git clone https://github.com/VGeroutskis/switch-cart-hunter.git
cd switch-cart-hunter
pipenv install
pipenv run playwright install chromium
pipenv run python -m switch_cart_hunter
```

Άνοιξε το <http://localhost:8080>. Τα δεδομένα μπαίνουν στο `./data`· αλλάζεις φάκελο με `SWITCH_DATA_DIR=/κάποιος/φάκελος`.

## Ο wizard πρώτης εκτέλεσης

Εμφανίζεται μόνο όσο δεν υπάρχει `data/.env`. Κάθε βήμα έχει οδηγίες στη σελίδα. Συνοπτικά:

1. **Telegram.** Στο Telegram μίλα στον [@BotFather](https://t.me/BotFather): `/newbot`, δώσε όνομα και username που τελειώνει σε `bot`, αντίγραψε το **token**. Στείλε ένα μήνυμα στο νέο bot σου και πάτα **Βρες το chat id** (ή συμπλήρωσέ το χειροκίνητα). **Στείλε δοκιμαστικό** για έλεγχο. Μπορείς να το παραλείψεις, αλλά τότε δεν θα έρχονται ειδοποιήσεις.
2. **AI.** Η εφαρμογή χρησιμοποιεί AI για να κρίνει αν μια αγγελία είναι το σωστό παιχνίδι. Το προεπιλεγμένο μοντέλο είναι το `openai:gpt-6-luna` (θέλει `OPENAI_API_KEY`)· οι άλλοι πάροχοι είναι προαιρετικοί, εφεδρικοί, και μπαίνουν στη σειρά μόνο αν τους ορίσεις στο `SWITCH_AI_MODELS`. Ο wizard διαλέγει μόνος του πάροχο όταν δεν δώσεις κλειδί OpenAI (ο πρώτος προαιρετικός με κλειδί). Χωρίς κλειδί για κανένα μοντέλο της σειράς το AI απενεργοποιείται και δεν βρίσκονται τιμές. Με το **Δοκίμασε** ελέγχεις κάθε κλειδί.

   | Provider | Πού βγαίνει το κλειδί | Δωρεάν επίπεδο |
   |---|---|---|
   | Google AI Studio | <https://aistudio.google.com/apikey> | ναι |
   | Groq | <https://console.groq.com/keys> | ναι |
   | OpenRouter | <https://openrouter.ai/keys> | ναι (μερικά μοντέλα) |
   | Cerebras | <https://cloud.cerebras.ai> | ναι |
   | OpenAI | <https://platform.openai.com/api-keys> | όχι |
   | Anthropic | <https://console.anthropic.com/settings/keys> | όχι |
   | FreeLLMAPI | τοπικό gateway, με base URL (π.χ. `http://localhost:3001/v1`, στο Docker `http://host.docker.internal:3001/v1`) | — |

   Η σειρά των μοντέλων είναι προσυμπληρωμένη και αλλάζει.
3. **Πρόγραμμα.** Ώρα ημερήσιου ελέγχου (default `09:00`), ζώνη ώρας (default `Europe/Athens`), κάθε πόσες μέρες ανανεώνεται ο κατάλογος (default 7).
4. **Καταστήματα και login.** Βλ. την επόμενη ενότητα. Προαιρετικό, γίνεται και αργότερα.
5. **Σύνοψη.** Τα κλειδιά φαίνονται κρυμμένα (`••••abcd`). **Αποθήκευση και έναρξη** γράφει το `data/.env` (δικαιώματα 0600) και ξεκινά τον κατάλογο.

Για να ξανατρέξει ο wizard: σταμάτα την εφαρμογή, σβήσε το `data/.env` και ξεκίνα την ξανά. (Τα δεδομένα σου στο `data/switch.db` μένουν.)

## Login στα καταστήματα

Κάποια σάιτ (Skroutz, BestPrice, Insomnia, Facebook Marketplace) ζητούν login ή «έλεγχο ασφαλείας» που κάνεις **εσύ**, μία φορά. Η εφαρμογή κρατά ένα browser profile στο `data/profile/` και το ξαναχρησιμοποιεί.

Το `--profile-login` αρνείται να ξεκινήσει όσο η εφαρμογή απαντά στο port της.

**Χωρίς Docker:** σταμάτα την εφαρμογή και τρέξε

```bash
pipenv run python -m switch_cart_hunter --profile-login
```

**Με Docker** (το login γίνεται στον host, πάνω στον ίδιο φάκελο `./data`):

```bash
docker compose stop
pipenv install
pipenv run playwright install chromium
SWITCH_DATA_DIR=./data pipenv run python -m switch_cart_hunter --profile-login
docker compose start
```

Ανοίγει παράθυρο browser με όλα τα καταστήματα· κάνε login ή πέρασε τον έλεγχο και κλείσε το. Για μόνο το Facebook Marketplace: `--fb-login`.

## Ειδοποιήσεις και ημερήσιος έλεγχος

- Η εφαρμογή έχει δικό της scheduler: κάθε μέρα στο `SWITCH_DAILY_AT` (τοπική ώρα, ζώνη `TZ`) ελέγχει τις τιμές της watchlist (όσα **παρακολουθείς** ή θέλεις) και στέλνει ειδοποιήσεις. Αν ήταν κλειστή εκείνη την ώρα, τρέχει **μία φορά** στην εκκίνηση (catch-up).
- Το κόστος AI σε USD φαίνεται στην πάνω μπάρα (τελευταίος έλεγχος · μήνας) και στο παράθυρο κάθε παιχνιδιού. Μετράει μόνο επιτυχημένες κλήσεις· οι αποτυχημένες δεν χρεώνονται στο μέτρημα.
- Ο κατάλογος ανανεώνεται μέσα στον ημερήσιο έλεγχο κάθε `SWITCH_CATALOG_EVERY_DAYS` μέρες.
- Ειδοποίηση στέλνεται όταν μια αγγελία έχει τιμή ≤ στόχου: μία φορά για κάθε νέα αγγελία, και ξανά για την ίδια αγγελία μόνο αν η τιμή πέσει κάτω από την χαμηλότερη που στάλθηκε. Ένα μήνυμα ανά παιχνίδι. Παιχνίδια που **έχεις** δεν στέλνουν ειδοποιήσεις.
- Σε αποτυχία του ελέγχου στέλνεται μήνυμα (αν το Telegram είναι ρυθμισμένο) και η αιτία γράφεται στο log.
- Το «⚡ Έλεγχος τώρα» κάνει χειροκίνητα τον ίδιο έλεγχο. Το token Telegram δεν γράφεται ποτέ σε log.

## Ρυθμίσεις (`data/.env`)

Το `data/.env` είναι η **μόνη** πηγή ρυθμίσεων. Δες το [`.env.example`](.env.example) με όλα τα σχόλια. Μεταβλητή του OS υπερισχύει πάντα του αρχείου. Αλλαγές πιάνονται με επανεκκίνηση (`docker compose restart`).

| Μεταβλητή | Default | Χρήση |
|---|---|---|
| `SWITCH_DATA_DIR` | `./data` (Docker: `/data`) | φάκελος δεδομένων· μόνο από το περιβάλλον του OS |
| `SWITCH_HOST` | `127.0.0.1` (Docker: `0.0.0.0` στο container) | διεύθυνση του server |
| `SWITCH_PORT` | `8080` | port του server |
| `SWITCH_ALLOWED_HOSTS` | κενό | επιπλέον hostnames του Host allowlist (βλ. προειδοποίηση παρακάτω) |
| `SWITCH_WORKERS` | `10` | παράλληλοι workers (1-12) |
| `SWITCH_CACHE_TTL_SECONDS` | `3600` | cache για το «⚡ Έλεγχος τώρα» |
| `SWITCH_DAILY_AT` | `09:00` | ώρα ημερήσιου ελέγχου |
| `SWITCH_CATALOG_EVERY_DAYS` | `7` | κάθε πόσες μέρες ανανεώνεται ο κατάλογος |
| `TZ` | `Europe/Athens` (το γράφει ο wizard) | ζώνη ώρας |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | ειδοποιήσεις· αν λείπουν, καμία αποστολή |
| `GOOGLE_API_KEY`, `GROQ_API_KEY`, `CEREBRAS_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | — | κλειδιά AI |
| `FREELLMAPI_API_KEY`, `FREELLMAPI_BASE_URL`, `FREELLMAPI_MODEL` | —, `http://localhost:3001/v1` (Docker: `http://host.docker.internal:3001/v1`), `auto` | τοπικό gateway FreeLLMAPI |
| `SWITCH_AI_MODELS` | `openai:gpt-6-luna` | σειρά μοντέλων `provider:όνομα`, χωρισμένα με κόμμα |
| `SWITCH_AI_ENABLED` | `1` αν υπάρχει κλειδί | ενεργοποίηση AI (θέλει και μοντέλο στο `SWITCH_AI_MODELS` με κλειδί του παρόχου του) |
| `SWITCH_AI_<PROVIDER>_RPM` | ανά provider | αιτήματα ανά λεπτό |
| `SWITCH_AI_MAX_OUTPUT_TOKENS` | `2000` | μέγιστα tokens εξόδου (350-4000) |
| `SWITCH_AI_EMBEDDING_MODEL` | `openai:text-embedding-3-small` | μοντέλο embeddings (θέλει `OPENAI_API_KEY`) |
| `SWITCH_LOGFIRE` | `0` | Logfire tracing |

> ⚠️ **Δεν υπάρχει login στην εφαρμογή.** Η προστασία είναι ότι ακούει μόνο στο `127.0.0.1`. Αν αλλάξεις το `SWITCH_HOST` ή το port mapping ώστε να φτάνει στο δίκτυο, **οποιοσδήποτε** στο δίκτυο θα βλέπει και θα αλλάζει τη συλλογή σου, και πρέπει να προσθέσεις το hostname στο `SWITCH_ALLOWED_HOSTS`. Μην την εκθέσεις στο διαδίκτυο.

## Εντολές CLI

Χωρίς όρισμα ξεκινά ο server. Με Docker πρόσθεσε `docker compose run --rm app` μπροστά από τα flags, π.χ. `docker compose run --rm app --daily`. Εκτός από τα `--profile-login` και `--fb-login`, που τρέχουν στον host (βλ. παραπάνω).

| Flag | Τι κάνει |
|---|---|
| `--only-prices` | ένας έλεγχος τιμών και έξοδος |
| `--only-catalog` | μία ενημέρωση καταλόγου και έξοδος |
| `--daily` | ο ημερήσιος έλεγχος μία φορά (κατάλογος αν χρειάζεται, τιμές, ειδοποιήσεις), π.χ. από cron |
| `--telegram-test` | στέλνει δοκιμαστικό μήνυμα Telegram (exit 1 σε αποτυχία) |
| `--profile-login` | browser με όλα τα καταστήματα για login / έλεγχο ασφαλείας |
| `--fb-login` | login μόνο στο Facebook Marketplace |
| `--visible` | δείχνει τα παράθυρα του browser (όχι headless) |
| `--check-game "Τίτλος"` | live έλεγχος της ροής για ένα παιχνίδι, χωρίς εγγραφή στη βάση |
| `--check-store "Όνομα"` | περιορίζει το `--check-game` σε ένα κατάστημα |
| `--run-ai-evals` | τρέχει το regression suite του AI (για developers) |

## Backup και επαναφορά

Όλα είναι στον φάκελο `data/` (`.env`, `switch.db`, `profile/`). Backup: σταμάτα την εφαρμογή και αντίγραψε τον φάκελο.

```bash
docker compose stop
cp -a data data-backup
docker compose start
```

Επαναφορά: σταμάτα την εφαρμογή και βάλε πίσω τον φάκελο. Ο φάκελος `data/` δεν μπαίνει ποτέ στο git ή στο image.

## Καταστήματα

| Κατάστημα | Κατάσταση |
|---|---|
| Amazon.de, Vendora, Vinted | υποστηρίζονται |
| Skroutz, BestPrice, Insomnia | υποστηρίζονται μετά από ένα login/έλεγχο ασφαλείας (`--profile-login`) |
| Xe.gr | ανάκτηση μέσω AI· μπορεί να ζητήσει έλεγχο ασφαλείας (βλ. login) |
| Facebook Marketplace | θέλει login (`--fb-login`) |
| Car.gr | μπορεί να μπλοκάρει κάποιες IP |
| eBay.de | **μπλοκάρει** την αυτοματοποιημένη αναζήτηση (HTTP 403) |

Αγγελίες του Vinted από πωλητές του εξωτερικού μπορεί να δίνουν ασταθή αποτελέσματα. Η εφαρμογή **δεν** παρακάμπτει captcha, Cloudflare, login walls ή αποκλεισμούς IP, εκ σχεδιασμού.

## Αντιμετώπιση προβλημάτων

- **«Η εφαρμογή τρέχει (π.χ. στο Docker)» στο login:** κάνε πρώτα `docker compose stop`.
- **Κανένα κατάστημα δεν δίνει τιμές / Cloudflare:** κάνε `--profile-login` και πέρασε τον έλεγχο στο ίδιο παράθυρο. Αν συνεχίσει, το σάιτ μπλόκαρε την IP σου· περίμενε.
- **Δεν βρίσκονται τιμές:** έλεγξε ότι έχεις έγκυρο κλειδί AI και ότι το `SWITCH_AI_MODELS` έχει μοντέλο του οποίου ο πάροχος έχει κλειδί (και `SWITCH_AI_ENABLED=1`). Δοκίμασε το κλειδί από τον wizard ή δες `docker compose logs`.
- **Δεν έρχονται μηνύματα Telegram:** τρέξε `--telegram-test`. Έχεις στείλει πρώτα μήνυμα στο bot σου; Το chat id είναι σωστό;
- **Η ώρα του ελέγχου είναι λάθος:** έλεγξε το `TZ` στο `data/.env` και ότι δεν το έχεις ορίσει στο `environment` του compose.
- **`Permission denied` στο `data/`:** το container τρέχει ως UID 1000. Κάνε `chown -R 1000:1000 data` ή όρισε `user:` στο compose.
- **`403 Forbidden` στη σελίδα:** μπαίνεις με hostname εκτός `localhost`/`127.0.0.1`/`[::1]`· βλ. `SWITCH_ALLOWED_HOSTS`.

## Περιορισμοί και όροι χρήσης

Το εργαλείο διαβάζει δημόσιες σελίδες για προσωπική χρήση, με λογικό ρυθμό. Οι όροι χρήσης κάθε σάιτ (και ο νόμος της χώρας σου) είναι δική σου ευθύνη· δες τους πριν το χρησιμοποιήσεις. Οι τιμές που εμφανίζονται μπορεί να είναι λανθασμένες, έλεγχε πάντα την αγγελία. Ο κατάλογος παιχνιδιών προέρχεται από το nswitchex.com.

## Ανάπτυξη και tests

```bash
pipenv install --dev
pipenv run playwright install chromium
pipenv run pytest -q
```

Οι οδηγίες συνεισφοράς είναι στο [CONTRIBUTING.md](CONTRIBUTING.md), οι κανόνες κώδικα στο [AGENTS.md](AGENTS.md), τα θέματα ασφαλείας στο [SECURITY.md](SECURITY.md).

## Άδεια

[MIT](LICENSE).
