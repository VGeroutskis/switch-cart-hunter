import os
import re
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_AI_ENABLED = True  # AI activates only when at least one configured provider key exists.
GROQ_ENABLE_EMBEDDINGS = False  # Optional embeddings remain separate from chat providers.
_BUILTIN_AI_MODELS = f"freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:{GROQ_MODEL},openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite"
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def env_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(os.environ.get(name, default))))
    except (TypeError, ValueError):
        return default


def parse_daily_at(value: str | None) -> str:
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", (value or "").strip())
    return f"{int(m[1]):02d}:{m[2]}" if m else "09:00"


def load_env() -> bool:
    """Load ENV_PATH into os.environ without overriding variables already set by the OS. Returns whether it existed."""
    if not ENV_PATH.is_file():
        return False
    for raw_line in ENV_PATH.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"\"", "'"}:
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        os.environ.setdefault(key, value)
    return True


def reload() -> None:
    """Recompute every env-derived constant. Read them as config.X at use time so a reload takes effect everywhere."""
    global DATA_DIR, ENV_PATH, DB_PATH, PROFILE_DIR, LOCK_PATH
    global HOST, PORT, WORKERS, CACHE_TTL_SECONDS, DAILY_AT, CATALOG_EVERY_DAYS, ALLOWED_HOSTS
    global TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DEFAULT_AI_MODELS, AI_MAX_OUTPUT_TOKENS
    DATA_DIR = Path(os.environ.get("SWITCH_DATA_DIR") or REPO_ROOT / "data")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ENV_PATH, DB_PATH, PROFILE_DIR, LOCK_PATH = DATA_DIR / ".env", DATA_DIR / "switch.db", DATA_DIR / "profile", DATA_DIR / ".run.lock"
    if hasattr(time, "tzset"):  # a TZ loaded from .env only takes effect in-process after this
        time.tzset()
    HOST = os.environ.get("SWITCH_HOST") or "127.0.0.1"
    PORT = env_int("SWITCH_PORT", 8080, 1, 65535)
    WORKERS = env_int("SWITCH_WORKERS", 10, 1, 12)
    CACHE_TTL_SECONDS = env_int("SWITCH_CACHE_TTL_SECONDS", 3600, 0, 7 * 86400)
    DAILY_AT = parse_daily_at(os.environ.get("SWITCH_DAILY_AT"))
    CATALOG_EVERY_DAYS = env_int("SWITCH_CATALOG_EVERY_DAYS", 7, 1, 365)
    ALLOWED_HOSTS = frozenset(_LOCAL_HOSTS) | {h.strip().lower() for h in os.environ.get("SWITCH_ALLOWED_HOSTS", "").split(",") if h.strip()}
    TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    DEFAULT_AI_MODELS = os.environ.get("SWITCH_AI_MODELS") or _BUILTIN_AI_MODELS
    # Structured replies stay below common free-tier output-token/minute limits (e.g. Groq 1,000 OTPM).
    AI_MAX_OUTPUT_TOKENS = env_int("SWITCH_AI_MAX_OUTPUT_TOKENS", 650, 350, 900)


reload()

BASE_URL = "https://nswitchex.com"

DEFAULT_VISIBLE = False

VIEWPORT_WIDTH = 1366
VIEWPORT_HEIGHT = 768
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CATALOG_PAGE_TIMEOUT_MS = 60000
GAME_DETAIL_TIMEOUT_MS = 45000
STORE_SEARCH_TIMEOUT_MS = 28000
LISTING_BODY_TIMEOUT_MS = 22000
IMAGE_DOWNLOAD_TIMEOUT_MS = 15000

SCROLL_PAUSE_SEC = 0.8
# From a container the host gateway is host.docker.internal (compose maps it); localhost would be the container itself.
DEFAULT_FREELLMAPI_URL = f"http://{'host.docker.internal' if os.path.exists('/.dockerenv') else 'localhost'}:3001/v1"
MIN_IMAGE_BYTES = 1000
MIN_VALID_PRICE_EUR = 8.0
MAX_VALID_PRICE_EUR = 250.0
MAX_LISTING_TITLE_LEN = 120
MAX_DETAIL_CHECKS = 5  # Detail pages (and AI calls) per store; cheapest accepted of these wins.
AI_DISCOVERY_MAX_LINKS = 40
AI_DISCOVERY_VISIBLE_TEXT_CHARS = 3000
AI_DISCOVERY_CONTEXT_CHARS = 150
