import json
import re
import threading
import time
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from switch_cart_hunter import config
from switch_cart_hunter import db
from switch_cart_hunter import setup_wizard
from switch_cart_hunter import schedule
from switch_cart_hunter import state
from switch_cart_hunter import telegram
from switch_cart_hunter import watcher
from switch_cart_hunter.ai import providers
from switch_cart_hunter.runlock import RunBusy, run_lock
from switch_cart_hunter.web import queries

STATIC_DIR = Path(__file__).parent / "static"
_HTML, _JS, _CSS = "text/html; charset=utf-8", "application/javascript; charset=utf-8", "text/css; charset=utf-8"
STATIC_TYPES = {"index.html": _HTML, "setup.html": _HTML, "app.js": _JS, "setup.js": _JS, "app.css": _CSS, "setup.css": _CSS}
MAX_BODY_BYTES = 65536
STOP = threading.Event()  # set on shutdown; also stops a scheduler started by the wizard
GAME_ROUTE = re.compile(r"/api/games/(\d{1,15})")


def _host_allowed(host_header: str | None) -> bool:
    if not host_header:
        return False
    host = host_header.lower()
    bare = host[:host.index("]") + 1] if host.startswith("[") else host.rsplit(":", 1)[0] if ":" in host else host
    return host in config.ALLOWED_HOSTS or bare in config.ALLOWED_HOSTS


class CollectionHandler(BaseHTTPRequestHandler):
    timeout = 30  # a stalled client must not pin a thread forever

    def log_message(self, format, *args):
        pass

    def _send(self, body: bytes, content_type: str, status: int = 200, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload, status: int = 200):
        self._send(json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    def _guard(self, path: str, post: bool) -> bool:
        """Runs before every request. Sends the rejection and returns False when the request must not proceed."""
        if not _host_allowed(self.headers.get("Host")):  # DNS-rebinding defence
            self._send_json({"ok": False, "message": "Μη επιτρεπτό Host"}, 403)
            return False
        if post:
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self._send_json({"ok": False, "message": "Απαιτείται application/json"}, 415)
                return False
            origin = self.headers.get("Origin")
            if origin is not None and urlparse(origin).netloc.lower() != self.headers["Host"].lower():  # CSRF
                self._send_json({"ok": False, "message": "Μη επιτρεπτό Origin"}, 403)
                return False
        if not config.ENV_PATH.is_file() and path != "/" and not path.startswith(("/static/", "/api/setup/")):
            self._send_json({"setup_required": True}, 503)
            return False
        if path.startswith("/api/setup/") and config.ENV_PATH.is_file():  # the wizard exists only until .env does
            self._send_json({"ok": False, "message": "Δεν βρέθηκε"}, 404)
            return False
        return True

    def _static(self, name: str):
        f = STATIC_DIR / name
        if name not in STATIC_TYPES or not f.is_file():
            self.send_error(404)
            return
        self._send(f.read_bytes(), STATIC_TYPES[name])

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if not self._guard(path, post=False):
            return

        if path == "/":
            self._static("index.html" if config.ENV_PATH.is_file() else "setup.html")
        elif path.startswith("/static/"):
            self._static(path[len("/static/"):])
        elif path.startswith("/img/"):
            img = None
            with state.DB_LOCK:
                conn = db.get_db_connection()
                try:
                    img = db.load_game_image(conn, int(path[len("/img/"):]))
                except (ValueError, OverflowError):  # not an int, or beyond SQLite's int64
                    pass
                finally:
                    conn.close()
            if not img:
                self.send_error(404)
                return
            body, mime = img
            self._send(body, mime, extra={"Cache-Control": "max-age=86400"})
        elif path == "/api/setup/state":
            self._send_json({"needed": True, "defaults": setup_wizard.defaults(), "fallback_models": setup_wizard.FALLBACK_MODELS})
        elif path == "/api/summary":
            self._send_json(queries.summary())
        elif path == "/api/games":
            self._send_json(queries.list_games())
        elif m := GAME_ROUTE.fullmatch(path):
            detail = queries.game_detail(int(m[1]))
            if detail is None:
                self._send_json({"ok": False, "message": "Δεν βρέθηκε παιχνίδι."}, 404)
            else:
                self._send_json(detail)
        elif path == "/api/check":
            self._send_json(self._check_status())
        elif path == "/api/export.csv":
            self._send(
                queries.build_export_csv().encode("utf-8-sig"), "text/csv; charset=utf-8",
                extra={"Content-Disposition": 'attachment; filename="collection_prices.csv"'},
            )
        else:
            self.send_error(404)

    def _check_status(self) -> dict:
        with state.STATE_LOCK:
            rs = state.RUNTIME_STATE
            task = "catalog" if rs["catalog_running"] else "prices" if rs["prices_running"] or rs["check_running"] else None
            done, total, started = rs["progress_completed"], rs["progress_total"], rs["progress_started_at"]
        eta = None
        if task and started and total > 0 and done > 0:
            eta = round(max(0.0, (total - done) * (time.time() - started) / done))
        return {"running": task is not None, "task": task, "completed": done, "total": total, "eta_seconds": eta}

    def _read_json(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY_BYTES:
            self._send_json({"ok": False, "message": "Μη έγκυρο σώμα αιτήματος"}, 413)
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self._send_json({"ok": False, "message": "Μη έγκυρο JSON"}, 400)
            return None
        return data

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        if not self._guard(path, post=True):
            return
        if path == "/api/check":
            self._start_check()
        elif path.startswith("/api/setup/"):
            self._setup_post(path)
        elif m := GAME_ROUTE.fullmatch(path):
            data = self._read_json()
            if data is None:
                return
            try:
                detail = queries.update_game(int(m[1]), data.get("status"), data.get("target_price"), "target_price" in data)
            except ValueError:
                self._send_json({"ok": False, "message": "Μη έγκυρα στοιχεία"}, 400)
                return
            if detail is None:
                self._send_json({"ok": False, "message": "Δεν βρέθηκε παιχνίδι."}, 404)
            else:
                self._send_json(detail)
        else:
            self.send_error(404)

    def _setup_post(self, path: str):
        data = self._read_json()
        if data is None:
            return
        try:
            if path == "/api/setup/telegram/chat-id":
                token = setup_wizard.validate({"TELEGRAM_BOT_TOKEN": data.get("token", "")}).get("TELEGRAM_BOT_TOKEN")
                chat_id, message = telegram.find_chat_id(token) if token else (None, "Γράψε πρώτα το token")
                self._send_json({"chat_id": chat_id, "message": message})
            elif path == "/api/setup/telegram/test":
                v = setup_wizard.validate({"TELEGRAM_BOT_TOKEN": data.get("token", ""), "TELEGRAM_CHAT_ID": data.get("chat_id", "")})
                ok, message = telegram.send_message("✅ Switch Cart Hunter: οι ειδοποιήσεις δουλεύουν", v.get("TELEGRAM_BOT_TOKEN"), v.get("TELEGRAM_CHAT_ID"))
                self._send_json({"ok": ok, "message": message})
            elif path == "/api/setup/ai/test":
                ok, message = setup_wizard.test_ai_key(str(data.get("provider", "")), data.get("key", ""), data.get("base_url") or None)
                self._send_json({"ok": ok, "message": message})
            elif path == "/api/setup/save":
                setup_wizard.write_env(setup_wizard.validate(data))
                try:
                    config.load_env()
                    config.reload()
                    providers.load_ai_runtime_settings()
                    start_background()
                except Exception:
                    self._send_json({"ok": False, "message": "Οι ρυθμίσεις αποθηκεύτηκαν, αλλά η εφαρμογή δεν μπόρεσε να τις φορτώσει. Κάνε επανεκκίνηση της εφαρμογής."}, 500)
                    return
                self._send_json({"ok": True})
            else:
                self.send_error(404)
        except ValueError as exc:
            self._send_json({"ok": False, "message": str(exc)}, 400)
        except FileExistsError:
            self._send_json({"ok": False, "message": "Οι ρυθμίσεις έχουν ήδη αποθηκευτεί"}, 409)
        except OSError:
            self._send_json({"ok": False, "message": "Δεν ήταν δυνατή η εγγραφή του αρχείου ρυθμίσεων. Έλεγξε τα δικαιώματα του φακέλου δεδομένων."}, 500)

    def _start_check(self):
        stack = ExitStack()
        try:
            stack.enter_context(run_lock(wait_seconds=0))
        except RunBusy:
            self._send_json({"ok": False, "message": "Τρέχει ήδη έλεγχος"}, 409)
            return

        with state.STATE_LOCK:
            state.RUNTIME_STATE["check_running"] = True  # visible to GET /api/check before this reply and until the flock is released

        def run():
            try:
                with stack:  # the flock is held until the check and the notifications are done
                    try:
                        watcher.run_parallel_price_watcher(scope="wanted", force_refresh=False)
                        telegram.notify_targets_hit()
                    except Exception as exc:
                        print(f"[Check] Απέτυχε: {type(exc).__name__}")
            finally:
                with state.STATE_LOCK:
                    state.RUNTIME_STATE["check_running"] = False

        threading.Thread(target=run, daemon=True).start()
        self._send_json({"ok": True})


def start_first_run_catalog() -> threading.Thread | None:
    """Download the catalog in the background when the app is configured but the games table is empty."""
    if not config.ENV_PATH.is_file():
        return None
    with state.DB_LOCK:
        conn = db.get_db_connection()
        empty = conn.execute("SELECT NOT EXISTS(SELECT 1 FROM games)").fetchone()[0]
        conn.close()
    if not empty:
        return None
    with state.STATE_LOCK:
        state.RUNTIME_STATE["catalog_running"] = True  # visible to GET /api/check before the thread gets the lock

    def run():
        try:
            with run_lock(wait_seconds=7200):
                if not db.get_meta_ts("last_catalog_run"):  # the scheduler's catch-up run may have just downloaded it
                    watcher.run_catalog_scrape()
        except Exception as exc:
            print(f"[Catalog] Απέτυχε: {type(exc).__name__}")
        finally:
            with state.STATE_LOCK:
                state.RUNTIME_STATE["catalog_running"] = False

    t = threading.Thread(target=run, name="first-run-catalog", daemon=True)
    t.start()
    return t


def start_background():
    """Scheduler and first-run catalog: started at boot when configured, or by the wizard once it has written .env."""
    for key in ("last_catalog_run", "last_prices_run"):
        state.RUNTIME_STATE[key] = db.get_meta_ts(key) or None
    start_first_run_catalog()
    schedule.start_scheduler(lambda: watcher.run_daily(telegram.notify_targets_hit), STOP)


def run_ui_server():
    host, port = config.HOST, config.PORT
    server = ThreadingHTTPServer((host, port), CollectionHandler)
    if config.ENV_PATH.is_file():  # setup mode runs neither the scheduler nor the catalog
        start_background()
    print(f"Το UI τρέχει στο: http://{host}:{port}")
    print("Πάτα Ctrl+C για τερματισμό.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nΤερματισμός server και background tasks...")
        STOP.set()
        server.server_close()
