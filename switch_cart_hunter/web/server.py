import json
from pathlib import Path
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote, urlparse

from switch_cart_hunter import config
from switch_cart_hunter.config import DEFAULT_VISIBLE
from switch_cart_hunter.ai import evals
from switch_cart_hunter.ai import providers
from switch_cart_hunter.ai import retrieval
from switch_cart_hunter import db
from switch_cart_hunter import schedule
from switch_cart_hunter import state
from switch_cart_hunter import telegram
from switch_cart_hunter import watcher
from switch_cart_hunter.web import queries
from switch_cart_hunter.web import render

STATIC_DIR = Path(__file__).parent / "static"
STATIC_TYPES = {"app.css": "text/css; charset=utf-8", "app.js": "application/javascript; charset=utf-8"}


class CollectionHandler(BaseHTTPRequestHandler):
    workers = None  # None: watcher falls back to config.WORKERS
    visible = DEFAULT_VISIBLE

    def log_message(self, format, *args):
        pass

    def _send_json(self, payload: dict, status: int = 200):
        resp = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path.startswith("/static/"):
            name = path[len("/static/"):]
            if name not in STATIC_TYPES:
                self.send_error(404)
                return
            body = (STATIC_DIR / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", STATIC_TYPES[name])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path.startswith("/img/"):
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
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/export.csv":
            csv_bytes = queries.build_export_csv().encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="collection_prices.csv"')
            self.send_header("Content-Length", str(len(csv_bytes)))
            self.end_headers()
            self.wfile.write(csv_bytes)
            return

        if path == "/api/history":
            qs = dict(q.split("=", 1) for q in parsed.query.split("&") if "=" in q)
            try:
                gid = int(qs.get("game_id", "0"))
            except ValueError:
                gid = 0
            data = queries.fetch_game_detail_and_history(gid)
            if not data:
                self._send_json({"ok": False, "message": "Δεν βρέθηκε παιχνίδι."}, status=404)
                return
            self._send_json({"ok": True, **data})
            return

        if path == "/api/ai-status":
            payload = providers.ai_status_payload()
            with state.DB_LOCK:
                conn = db.get_db_connection(); retrieval.ensure_ai_schema(conn)
                try:
                    payload["indexed_games"] = conn.execute("SELECT COUNT(*) FROM game_search_fts").fetchone()[0]
                except sqlite3.OperationalError:
                    payload["indexed_games"] = conn.execute("SELECT COUNT(*) FROM games").fetchone()[0]
                payload["indexed_listings"] = conn.execute("SELECT COUNT(*) FROM ai_listing_evidence").fetchone()[0]
                payload["eval_runs"] = conn.execute("SELECT COUNT(*) FROM ai_eval_runs").fetchone()[0]
                payload["embedded_listings"] = conn.execute("SELECT COUNT(*) FROM ai_embeddings WHERE entity_type='listing'").fetchone()[0]
                conn.close()
            self._send_json(payload)
            return

        if path == "/api/status":
            with state.STATE_LOCK:
                comp = state.RUNTIME_STATE["progress_completed"]
                tot = state.RUNTIME_STATE["progress_total"]
                started = state.RUNTIME_STATE["progress_started_at"]
                eta_text = None
                finish_clock = None

                if started and tot > 0 and comp > 0:
                    elapsed = max(0.01, time.time() - started)
                    rate = comp / elapsed
                    remaining_sec = max(0.0, (tot - comp) / rate)
                    eta_text = state.format_duration(remaining_sec)
                    finish_clock = (datetime.now() + timedelta(seconds=remaining_sec)).strftime("%H:%M:%S")

                payload = {
                    "catalog_running": state.RUNTIME_STATE["catalog_running"],
                    "prices_running": state.RUNTIME_STATE["prices_running"],
                    "cache_ttl_seconds": config.CACHE_TTL_SECONDS,
                    "active_task": state.RUNTIME_STATE["active_task"],
                    "progress_completed": comp,
                    "progress_total": tot,
                    "eta_text": eta_text,
                    "finish_clock": finish_clock,
                    "last_catalog_run": db.fmt_ts(state.RUNTIME_STATE["last_catalog_run"]),
                    "last_prices_run": db.fmt_ts(state.RUNTIME_STATE["last_prices_run"]),
                }
            self._send_json(payload)
            return

        if path == "/":
            games = queries.fetch_games_with_stores()
            all_stores = queries.fetch_all_stores()
            page_html = render.render_html(games, all_stores).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page_html)))
            self.end_headers()
            self.wfile.write(page_html)
            return

        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length).decode("utf-8") if length else "{}"
        data = json.loads(raw_body)

        if self.path == "/api/ai-evals":
            started = evals.start_ai_eval_thread()
            self._send_json({"ok":started,"message":"Τα evals ξεκίνησαν στο background." if started else "Τα evals εκτελούνται ήδη."})
            return

        if self.path == "/api/ai-reindex":
            try:
                retrieval.rebuild_ai_indexes()
                self._send_json({"ok":True,"message":"Το product και listing index ανανεώθηκε."})
            except Exception as exc:
                self._send_json({"ok":False,"message":f"Index error: {type(exc).__name__}: {exc}"}, status=500)
            return

        if self.path == "/api/update":
            queries.save_user_item(
                int(data["game_id"]),
                data.get("status", "none"),
                data.get("target_price"),
                data.get("notes", ""),
            )
            self._send_json({"ok": True})
            return

        if self.path == "/api/bulk-update":
            game_ids = [int(x) for x in data.get("game_ids", [])]
            status_val = data.get("status")
            has_target = bool(data.get("has_target", False))
            target_val = data.get("target_price")
            if has_target and target_val is not None and target_val != "":
                try:
                    target_val = float(target_val)
                except ValueError:
                    target_val = None
            else:
                target_val = None
            queries.bulk_update_user_items(game_ids, status=status_val, target_price=target_val, has_target=has_target)
            self._send_json({"ok": True})
            return

        if self.path == "/api/games-data":
            game_ids = [int(x) for x in data.get("game_ids", [])]
            games = queries.fetch_games_with_stores(game_ids)
            out = [
                {
                    "id": g["id"],
                    "has_deal": g["has_deal"],
                    "has_price_drop": g["has_price_drop"],
                    "has_fresh_cache": g["has_fresh_cache"],
                    "min_price": g["min_price"],
                    "has_new": g["best_new_price"] is not None,
                    "has_used": g["best_used_price"] is not None,
                    "best_new_text": f"{g['best_new_price']:.2f}€" if g["best_new_price"] is not None else "—",
                    "best_used_text": f"{g['best_used_price']:.2f}€" if g["best_used_price"] is not None else "—",
                    "summary_html": render.render_price_summary_html(g),
                    "stores_html": render.render_store_rows_html(g["id"], g["stores"]),
                }
                for g in games
            ]
            self._send_json({"ok": True, "games": out})
            return

        if self.path == "/api/scan-queue":
            if state.PRICES_LOCK.locked():
                self._send_json({"ok": False, "message": "Εκτελείται ήδη έλεγχος τιμών."})
                return
            entries = data.get("entries", [])
            force_refresh = bool(data.get("force_refresh", False))
            if not entries:
                self._send_json({"ok": False, "message": "Το Queue είναι άδειο."})
                return

            threading.Thread(
                target=watcher.run_queue_price_watcher,
                kwargs={
                    "queue_entries": entries,
                    "workers": self.workers,
                    "visible": self.visible,
                    "force_refresh": force_refresh,
                },
                daemon=True,
            ).start()
            self._send_json({"ok": True})
            return

        if self.path == "/api/scan-batch":
            if state.PRICES_LOCK.locked():
                self._send_json({"ok": False, "message": "Εκτελείται ήδη έλεγχος τιμών."})
                return
            scope = data.get("scope", "custom")
            game_ids = [int(x) for x in data.get("game_ids", [])]
            store_ids = [int(x) for x in data.get("store_ids", [])]
            force_refresh = bool(data.get("force_refresh", False))

            if not store_ids:
                self._send_json({"ok": False, "message": "Δεν έχει επιλεγεί κατάστημα."})
                return
            if scope != "all" and not game_ids:
                self._send_json({"ok": False, "message": "Δεν έχουν επιλεγεί παιχνίδια."})
                return

            threading.Thread(
                target=watcher.run_parallel_price_watcher,
                kwargs={
                    "workers": self.workers,
                    "visible": self.visible,
                    "game_ids": None if scope == "all" else game_ids,
                    "store_ids": store_ids,
                    "scope": scope,
                    "update_global_ts": (scope == "wanted"),
                    "force_refresh": force_refresh,
                },
                daemon=True,
            ).start()
            self._send_json({"ok": True})
            return

        if self.path == "/api/trigger":
            target = data.get("target")
            if state.CATALOG_LOCK.locked():
                self._send_json({"ok": False, "message": "Εκτελείται ήδη ενημέρωση καταλόγου."})
                return
            if target == "catalog":
                threading.Thread(
                    target=watcher.run_catalog_scrape,
                    args=(self.workers, self.visible),
                    daemon=True,
                ).start()
                self._send_json({"ok": True, "message": "Ξεκίνησε η ενημέρωση καταλόγου."})
                return
            self._send_json({"ok": False, "message": "Άγνωστο target."}, status=400)
            return

        self.send_error(404)


def run_ui_server(
    host: str | None = None,
    port: int | None = None,
    workers: int | None = None,
    visible: bool = DEFAULT_VISIBLE,
):
    CollectionHandler.workers = workers or config.WORKERS
    CollectionHandler.visible = visible

    host, port = host or config.HOST, port or config.PORT
    server = HTTPServer((host, port), CollectionHandler)
    for key in ("last_catalog_run", "last_prices_run"):  # status shows real last-run times after a restart
        state.RUNTIME_STATE[key] = db.get_meta_ts(key) or None
    stop = threading.Event()
    schedule.start_scheduler(lambda: watcher.run_daily(telegram.notify_targets_hit), stop)
    print(f"Το UI τρέχει στο: http://{host}:{port}")
    print("Πάτα Ctrl+C για τερματισμό.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nΤερματισμός server και background tasks...")
        stop.set()
        server.server_close()
