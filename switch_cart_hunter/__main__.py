import argparse
import sys

from switch_cart_hunter import config
from switch_cart_hunter.config import DEFAULT_VISIBLE
from switch_cart_hunter.ai import evals
from switch_cart_hunter.ai import providers
from switch_cart_hunter import db
from switch_cart_hunter.runlock import RunBusy, app_is_running, run_lock
from switch_cart_hunter import telegram, watcher
from switch_cart_hunter.web import server

def main():
    parser = argparse.ArgumentParser(description="Cached Price Watcher & Collection UI")
    parser.add_argument("--only-prices", action="store_true", help="Εκτελεί μία φορά μόνο τον έλεγχο τιμών και τερματίζει")
    parser.add_argument("--only-catalog", action="store_true", help="Εκτελεί μία φορά μόνο την ενημέρωση καταλόγου και τερματίζει")
    parser.add_argument("--run-ai-evals", action="store_true", help="Εκτελεί το regression evaluation suite του AI και τερματίζει")
    parser.add_argument("--fb-login", action="store_true", help="Ανοίγει browser για χειροκίνητο login στο Facebook Marketplace")
    parser.add_argument("--profile-login", action="store_true", help="Ανοίγει browser με όλα τα καταστήματα για login / έλεγχο ασφαλείας από εσένα")
    parser.add_argument("--daily", action="store_true", help="Εκτελεί μία φορά τον ημερήσιο έλεγχο (κατάλογος αν χρειάζεται, τιμές, ειδοποιήσεις) και τερματίζει")
    parser.add_argument("--telegram-test", action="store_true", help="Στέλνει δοκιμαστικό μήνυμα Telegram και τερματίζει")
    parser.add_argument("--visible", action="store_true", default=DEFAULT_VISIBLE, help="Ανοίγει τα παράθυρα του browser (όχι headless)")
    parser.add_argument("--check-game", help="Τίτλος παιχνιδιού για live έλεγχο της ροής (χωρίς εγγραφή στη βάση)")
    parser.add_argument("--check-store", help="Κατάστημα για --check-game")
    args = parser.parse_args()
    if bool(args.check_game) != bool(args.check_store):
        parser.error("--check-game και --check-store πρέπει να δίνονται μαζί")

    config.load_env()
    config.reload()
    if args.telegram_test:
        ok, msg = telegram.send_message("✅ Switch Cart Hunter: οι ειδοποιήσεις δουλεύουν")
        print(msg)
        sys.exit(0 if ok else 1)
    if not args.check_game:  # the live check is write-free: no migration or index rebuild
        db.init_db()
    providers.load_ai_runtime_settings()

    if args.check_game:
        code = watcher.check_pair(args.check_game, args.check_store, args.visible)
        if code:
            sys.exit(code)
        return
    if args.run_ai_evals:
        with providers.AI_CONFIG_LOCK:
            providers.AI_RUNTIME["enabled"] = True
        evals.run_ai_eval_suite()
        return

    try:
        run_action(args)
    except RunBusy:
        print("Τρέχει σάρωση, δοκίμασε σε λίγο", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        if args.daily:
            print(f"Ο ημερήσιος έλεγχος απέτυχε: {type(exc).__name__}: {exc}", file=sys.stderr)
            sys.exit(1)
        raise


def run_action(args):
    if args.fb_login or args.profile_login:
        if app_is_running(config.PORT):
            print("Η εφαρμογή τρέχει (π.χ. στο Docker). Σταμάτησέ την πρώτα: `docker compose stop`, και ξανατρέξε το login", file=sys.stderr)
            sys.exit(1)
        urls = ["https://www.facebook.com/marketplace"] if args.fb_login else [url for _, _, url in db.INITIAL_STORES]
        with run_lock(wait_seconds=0):
            watcher.profile_login_flow(urls)
        return

    if args.daily:
        watcher.run_daily(telegram.notify_targets_hit)
        return

    if args.only_catalog:
        with run_lock(wait_seconds=0):
            watcher.run_catalog_scrape(visible=args.visible)
        return

    if args.only_prices:
        with run_lock(wait_seconds=0):
            watcher.run_parallel_price_watcher(visible=args.visible)
        return

    server.run_ui_server(visible=args.visible)


if __name__ == "__main__":
    main()
