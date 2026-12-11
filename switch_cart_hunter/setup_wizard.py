"""First-run wizard backend: validates the form, renders and writes .env, tests Telegram/AI credentials."""
import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from switch_cart_hunter import config

_RANGES = {"SWITCH_PORT": (1, 65535), "SWITCH_WORKERS": (1, 12), "SWITCH_CACHE_TTL_SECONDS": (0, 7 * 86400), "SWITCH_CATALOG_EVERY_DAYS": (1, 365)}
_AI_KEYS = ("GOOGLE_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "FREELLMAPI_API_KEY")

# (section comment, keys): the order of .env, following the design's variable table.
SECTIONS = (
    ("Server και απόδοση", ("SWITCH_PORT", "SWITCH_WORKERS", "SWITCH_CACHE_TTL_SECONDS")),
    ("Ημερήσιος έλεγχος (τοπική ώρα, ζώνη TZ)", ("SWITCH_DAILY_AT", "SWITCH_CATALOG_EVERY_DAYS", "TZ")),
    ("Ειδοποιήσεις Telegram", ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")),
    ("Κλειδιά AI (συμπλήρωσε μόνο όσα έχεις)", _AI_KEYS + ("FREELLMAPI_BASE_URL",)),
    ("Σειρά προτεραιότητας μοντέλων (μόνο providers με key χρησιμοποιούνται)", ("SWITCH_AI_MODELS",)),
)
ALLOWED_KEYS = {
    **{k: "int_range" for k in _RANGES},
    "SWITCH_DAILY_AT": "hhmm", "TZ": "tz",
    "TELEGRAM_BOT_TOKEN": "secret", "TELEGRAM_CHAT_ID": "chat_id",
    **{k: "secret" for k in _AI_KEYS},
    "FREELLMAPI_BASE_URL": "url", "SWITCH_AI_MODELS": "models",
}
_LABELS = {"SWITCH_PORT": "Η θύρα", "SWITCH_DAILY_AT": "Η ώρα ελέγχου", "TZ": "Η ζώνη ώρας", "SWITCH_AI_MODELS": "Η σειρά μοντέλων",
           "TELEGRAM_BOT_TOKEN": "Το token του Telegram", "TELEGRAM_CHAT_ID": "Το chat id", "FREELLMAPI_BASE_URL": "Το base URL"}


def _check(key: str, kind: str, value: str) -> str:
    label = _LABELS.get(key, "Το κλειδί " + key)
    if kind == "int_range":
        lo, hi = _RANGES[key]
        if not re.fullmatch(r"\d{1,9}", value, re.ASCII) or not lo <= int(value) <= hi:
            raise ValueError(f"{key}: ακέραιος από {lo} έως {hi}")
    elif kind == "hhmm":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value, re.ASCII):
            raise ValueError(f"{label} πρέπει να είναι της μορφής ΩΩ:ΛΛ, π.χ. 09:00")
    elif kind == "tz":
        try:
            if not re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", value):
                raise ValueError
            ZoneInfo(value)
        except Exception:
            raise ValueError(f"{label} δεν είναι έγκυρη (π.χ. Europe/Athens)") from None
    elif kind == "secret":
        if not re.fullmatch(r"[A-Za-z0-9_.:~+/=-]{8,300}", value):
            raise ValueError(f"{label} έχει μη έγκυρη μορφή (χωρίς κενά ή ειδικούς χαρακτήρες)")
    elif kind == "chat_id":
        if not re.fullmatch(r"-?\d{1,20}|@\w{3,64}", value, re.ASCII):
            raise ValueError(f"{label} πρέπει να είναι αριθμός (ή @κανάλι)")
    elif kind == "url":
        try:
            u = urlparse(value)
        except ValueError:
            raise ValueError(f"{label} πρέπει να είναι διεύθυνση http(s)://…") from None
        if u.scheme not in ("http", "https") or not u.netloc or not re.fullmatch(r"[\x21-\x7e]+", value):
            raise ValueError(f"{label} πρέπει να είναι διεύθυνση http(s)://…")
    elif kind == "models":
        value = ",".join(m.strip() for m in value.split(","))
        if not re.fullmatch(r"[\w.\-:/]+(,[\w.\-:/]+)*", value, re.ASCII):
            raise ValueError(f"{label}: μοντέλα χωρισμένα με κόμμα, π.χ. groq:όνομα")
    return value


def validate(payload: dict) -> dict[str, str]:
    """Known keys only, trimmed; empty values are dropped. Raises ValueError (Greek message) on the first bad entry."""
    out = {}
    for key, raw in payload.items():
        if key not in ALLOWED_KEYS:
            raise ValueError(f"Άγνωστη ρύθμιση: {key[:40]!r}")
        if not isinstance(raw, (str, int)) or isinstance(raw, bool):
            raise ValueError(f"Μη έγκυρη τιμή για {key}")
        value = str(raw).strip()
        if any(c in value for c in "\n\r\0"):  # '=' is fine in values: load_env splits on the first one; keys come from ALLOWED_KEYS
            raise ValueError(f"Μη επιτρεπτός χαρακτήρας στο {key} (αλλαγή γραμμής)")
        if value:
            out[key] = _check(key, ALLOWED_KEYS[key], value)
    return out


def defaults() -> dict[str, str]:
    return {
        "SWITCH_DAILY_AT": "09:00", "SWITCH_CATALOG_EVERY_DAYS": "7", "TZ": os.environ.get("TZ") or "Europe/Athens",
        "SWITCH_AI_MODELS": config.DEFAULT_AI_MODELS, "FREELLMAPI_BASE_URL": config.DEFAULT_FREELLMAPI_URL,
    }


# Old built-in default per optional provider, used when no OpenAI key was given.
FALLBACK_MODELS = {"freellmapi": "freellmapi:auto", "google": "google:gemini-3.8-flash", "cerebras": "cerebras:zai-glm-4.7",
                    "groq": f"groq:{config.GROQ_MODEL}", "openrouter": "openrouter:google/gemini-3.8-flash",
                   "anthropic": "anthropic:claude-haiku-5-5"}  # official ID: platform.claude.com/docs/en/models/haiku-5-5/overview


def _chain(values: dict) -> str:
    chosen = values.get("SWITCH_AI_MODELS")
    if chosen and chosen != config.DEFAULT_AI_MODELS or values.get("OPENAI_API_KEY"):
        return chosen or config.DEFAULT_AI_MODELS
    return next((m for p, m in FALLBACK_MODELS.items() if values.get(f"{p.upper()}_API_KEY")), config.DEFAULT_AI_MODELS)


def render_env(values: dict) -> str:
    """Sections in a fixed order; unset keys stay as commented placeholders. SWITCH_AI_ENABLED follows from the presence of a key."""
    values = {**values, "SWITCH_AI_MODELS": _chain(values)}
    lines = ["# Δημιουργήθηκε από τον wizard. Μην το ανεβάσεις στο GitHub.",
             "# Οι γραμμές με # είναι κενές/προαιρετικές: αφαίρεσε το # για να τις ενεργοποιήσεις.", ""]
    for title, keys in SECTIONS:
        lines.append(f"# {title}")
        lines += [f"{k}={values[k]}" if values.get(k) else f"# {k}=" for k in keys]
        if keys == ("SWITCH_AI_MODELS",):
            lines.append(f"SWITCH_AI_ENABLED={int(any(values.get(k) for k in _AI_KEYS))}")
        lines.append("")
    return "\n".join(lines)


def write_env(values: dict) -> None:
    """Never overwrites: the finished 0600 temp file is hard-linked into place, which fails if .env exists (also under concurrent saves)."""
    tmp = config.ENV_PATH.with_name(f".env.tmp-{os.getpid()}-{id(values)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(render_env(values))
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, config.ENV_PATH)
        except FileExistsError:
            raise
        except OSError:  # shortcut: filesystem without hard links, fall back to an exclusive create (not atomic against readers)
            with os.fdopen(os.open(config.ENV_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as dst:
                try:
                    dst.write(render_env(values))
                except BaseException:
                    os.unlink(config.ENV_PATH)  # never leave a partial .env: it would end setup mode
                    raise
    finally:
        os.unlink(tmp)


# provider -> (URL, header name, header value template): one cheap authenticated read-only call each
_AI_PING = {
    "groq": ("https://api.groq.com/openai/v1/models", "Authorization", "Bearer {}"),
    "openrouter": ("https://openrouter.ai/api/v1/auth/key", "Authorization", "Bearer {}"),
    "cerebras": ("https://api.cerebras.ai/v1/models", "Authorization", "Bearer {}"),
    "openai": ("https://api.openai.com/v1/models", "Authorization", "Bearer {}"),
    "anthropic": ("https://api.anthropic.com/v1/models", "x-api-key", "{}"),
    "google": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", "x-goog-api-key", "{}"),
    "freellmapi": (None, "Authorization", "Bearer {}"),
}


def test_ai_key(provider: str, key: str, base_url: str | None = None) -> tuple[bool, str]:
    spec = _AI_PING.get(provider)
    if spec is None:
        return False, "Άγνωστος provider"
    url, header, template = spec
    try:
        key = _check(f"{provider.upper()}_API_KEY", "secret", str(key).strip())
        if provider == "freellmapi":
            url = _check("FREELLMAPI_BASE_URL", "url", (base_url or config.DEFAULT_FREELLMAPI_URL).strip()).rstrip("/") + "/models"
    except ValueError as exc:
        return False, str(exc.args[0])  # validation messages never contain the value
    headers = {header: template.format(key), "User-Agent": "switch-cart-hunter"}
    if provider == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return True, "OK"
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read())
            err = body.get("error") if isinstance(body, dict) else None
            err = (err.get("message") if isinstance(err, dict) else err) or f"HTTP {exc.code}"
        except Exception:
            err = f"HTTP {exc.code}"
        finally:
            exc.close()
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    return False, str(err).replace(key, "***")[:300]
