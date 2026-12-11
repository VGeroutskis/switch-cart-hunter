import html
import json
import urllib.error
import urllib.request

from switch_cart_hunter import config, db, state

API = "https://api.telegram.org/bot{token}/{method}"
NOT_CONFIGURED = "Το Telegram δεν έχει ρυθμιστεί (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)"


def is_configured() -> bool:
    return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def _call(method: str, token: str, payload: dict | None = None) -> tuple[dict | None, str]:
    """(response, "") or (None, error text without the token). The token is in the URL, so every error is redacted."""
    req = urllib.request.Request(
        API.format(token=token, method=method),
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        if not isinstance(data, dict):
            return None, "μη έγκυρη απάντηση"
        return data, ""
    except urllib.error.HTTPError as exc:
        try:
            err = json.loads(exc.read()).get("description") or f"HTTP {exc.code}"
        except Exception:
            err = f"HTTP {exc.code}"
        finally:
            exc.close()
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    return None, err.replace(token, "***")


def send_message(text: str, token: str | None = None, chat_id: str | None = None) -> tuple[bool, str]:
    token, chat_id = token or config.TELEGRAM_BOT_TOKEN, chat_id or config.TELEGRAM_CHAT_ID
    if not (token and chat_id):
        return False, NOT_CONFIGURED
    data, err = _call(
        "sendMessage", token,
        {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
    )
    if data is None:
        return False, f"Η αποστολή απέτυχε: {err}"
    if not data.get("ok"):
        return False, f"Η αποστολή απέτυχε: {str(data.get('description', 'άγνωστο σφάλμα')).replace(token, '***')}"
    return True, "Στάλθηκε"


def find_chat_id(token: str) -> tuple[str | None, str]:
    data, err = _call("getUpdates", token)
    if data is None or not data.get("ok"):
        return None, f"Αποτυχία: {err or str(data.get('description', 'άγνωστο σφάλμα')).replace(token, '***')}"
    for update in reversed(data.get("result") or []):
        chat = (update.get("message") or {}).get("chat") or {}
        if "id" in chat:
            return str(chat["id"]), "Βρέθηκε"
    return None, "Στείλε πρώτα ένα μήνυμα στο bot σου και ξαναδοκίμασε"


def _eur(value: float) -> str:
    return f"{value:.2f}".replace(".", ",") + " €"


def format_hits(title: str, target: float, hits: list[dict]) -> str:
    lines = [f"🎯 {html.escape(title)} · στόχος {_eur(target)}"]
    for h in sorted(hits, key=lambda h: h["price"]):
        cond = "μεταχειρισμένο" if h["condition"] == "Used" else "καινούργιο"
        lines.append(
            f"• {_eur(h['price'])} — {html.escape(h['store'])} ({cond}) "
            f'<a href="{html.escape(h["url"], quote=True)}">άνοιγμα</a>'
        )
    return "\n".join(lines)


def notify_targets_hit(send=send_message) -> int:
    """One message per wanted game with new hits (price <= target). Returns messages sent; failed sends record nothing."""
    if not is_configured():
        print("[Telegram] Δεν έχει ρυθμιστεί: καμία ειδοποίηση")
        return 0
    with state.DB_LOCK:
        conn = db.get_db_connection()
        rows = conn.execute(
            """
            SELECT g.id AS game_id, g.title, uc.target_price AS target, sl.store_id, s.name AS store,
                   sl.condition_type AS condition, sl.price_eur AS price, sl.listing_url AS url,
                   (SELECT MIN(t.price_eur) FROM telegram_notifications t
                    WHERE t.game_id = g.id AND t.store_id = sl.store_id AND t.listing_url = sl.listing_url) AS prior
            FROM user_collection uc
            JOIN games g ON g.id = uc.game_id
            JOIN store_listings sl ON sl.game_id = g.id AND sl.last_status = 'found' AND sl.price_eur > 0
            JOIN stores s ON s.id = sl.store_id
            WHERE uc.status = 'wanted' AND uc.target_price IS NOT NULL AND sl.price_eur <= uc.target_price
            ORDER BY g.id, sl.price_eur
            """
        ).fetchall()
        conn.close()
    games: dict[int, list[dict]] = {}
    for r in rows:
        if r["prior"] is None or r["price"] < r["prior"]:
            games.setdefault(r["game_id"], []).append(dict(r))

    sent = 0
    for game_id, hits in games.items():
        ok, msg = send(format_hits(hits[0]["title"], hits[0]["target"], hits))
        if not ok:
            print(f"[Telegram] {hits[0]['title']}: {msg}")
            continue
        sent += 1
        with state.DB_LOCK:
            conn = db.get_db_connection()
            conn.executemany(
                "INSERT INTO telegram_notifications (game_id, store_id, price_eur, listing_url) VALUES (?, ?, ?, ?)",
                [(game_id, h["store_id"], h["price"], h["url"]) for h in hits],
            )
            conn.commit()
            conn.close()
    return sent
