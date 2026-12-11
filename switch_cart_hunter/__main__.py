import argparse
import sys

from switch_cart_hunter.config import DB_NAME, DEFAULT_AUTO_CATALOG, DEFAULT_AUTO_WATCH, DEFAULT_CACHE_TTL_SECONDS, DEFAULT_CATALOG_HOURS, DEFAULT_HOST, DEFAULT_PORT, DEFAULT_PRICE_MINUTES, DEFAULT_VISIBLE, DEFAULT_WORKERS
from switch_cart_hunter.ai import evals
from switch_cart_hunter.ai import providers
from switch_cart_hunter import db
from switch_cart_hunter import state
from switch_cart_hunter import watcher
from switch_cart_hunter.web import server

def main():
    parser = argparse.ArgumentParser(description="Cached Price Watcher & Collection UI")
    parser.add_argument("--no-scheduler", action="store_true", help="Ανοίγει μόνο το UI χωρίς background scheduler")
    parser.add_argument("--auto-watch", action="store_true", default=DEFAULT_AUTO_WATCH, help="Ενεργοποιεί αυτόματο έλεγχο τιμών watchlist κατά την εκκίνηση")
    parser.add_argument("--auto-catalog", action="store_true", default=DEFAULT_AUTO_CATALOG, help="Ενεργοποιεί αυτόματη ενημέρωση καταλόγου κατά την εκκίνηση")
    parser.add_argument("--catalog-hours", type=float, default=DEFAULT_CATALOG_HOURS, help=f"Κάθε πόσες ώρες να ενημερώνεται ο κατάλογος (default: {DEFAULT_CATALOG_HOURS})")
    parser.add_argument("--price-minutes", type=float, default=DEFAULT_PRICE_MINUTES, help=f"Κάθε πόσα λεπτά να ελέγχονται οι τιμές όταν το Auto-Watch είναι ON (default: {DEFAULT_PRICE_MINUTES})")
    parser.add_argument("--cache-ttl", type=int, default=DEFAULT_CACHE_TTL_SECONDS, help=f"Διάρκεια cache στη βάση σε δευτερόλεπτα (default: {DEFAULT_CACHE_TTL_SECONDS} = 1 ώρα)")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Host για το UI (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port για το UI (default: {DEFAULT_PORT})")
    parser.add_argument("--only-prices", action="store_true", help="Εκτελεί μία φορά μόνο τον έλεγχο τιμών και τερματίζει")
    parser.add_argument("--only-catalog", action="store_true", help="Εκτελεί μία φορά μόνο την ενημέρωση καταλόγου και τερματίζει")
    parser.add_argument("--run-ai-evals", action="store_true", help="Εκτελεί το regression evaluation suite του AI και τερματίζει")
    parser.add_argument("--fb-login", action="store_true", help="Ανοίγει browser για χειροκίνητο login στο Facebook Marketplace")
    parser.add_argument("--profile-login", action="store_true", help="Ανοίγει browser με όλα τα καταστήματα για login / έλεγχο ασφαλείας από εσένα")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help=f"Αριθμός παράλληλων workers (default: {DEFAULT_WORKERS})")
    parser.add_argument("--visible", action="store_true", default=DEFAULT_VISIBLE, help="Ανοίγει τα παράθυρα του browser (όχι headless)")
    parser.add_argument("--check-game", help="Τίτλος παιχνιδιού για live έλεγχο της ροής (χωρίς εγγραφή στη βάση)")
    parser.add_argument("--check-store", help="Κατάστημα για --check-game")
    args = parser.parse_args()
    if bool(args.check_game) != bool(args.check_store):
        parser.error("--check-game και --check-store πρέπει να δίνονται μαζί")

    with state.STATE_LOCK:
        state.RUNTIME_STATE["auto_watch_enabled"] = args.auto_watch
        state.RUNTIME_STATE["auto_catalog_enabled"] = args.auto_catalog
        state.RUNTIME_STATE["cache_ttl_seconds"] = max(0, int(args.cache_ttl))

    if not args.check_game:  # the live check is write-free: no migration or index rebuild
        db.init_db(DB_NAME)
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

    if args.fb_login or args.profile_login:
        urls = ["https://www.facebook.com/marketplace"] if args.fb_login else [url for _, _, url in db.INITIAL_STORES]
        watcher.profile_login_flow(urls)
        return

    if args.only_catalog:
        watcher.run_catalog_scrape(args.workers, args.visible)
        return

    if args.only_prices:
        watcher.run_parallel_price_watcher(args.workers, args.visible)
        return

    server.run_ui_server(
        host=args.host,
        port=args.port,
        workers=args.workers,
        visible=args.visible,
        with_scheduler=not args.no_scheduler,
        catalog_hours=args.catalog_hours,
        price_minutes=args.price_minutes,
    )


if __name__ == "__main__":
    main()
