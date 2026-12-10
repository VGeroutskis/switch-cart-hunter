import os
import re
from pathlib import Path

def _load_project_dotenv() -> str | None:
    """Load a project .env without requiring python-dotenv. Existing OS env wins."""
    candidates = []
    script_dir = str(Path(__file__).resolve().parents[1])
    for directory in (script_dir, os.getcwd()):
        candidate = os.path.join(directory, ".env")
        if candidate not in candidates:
            candidates.append(candidate)

    loaded_from = None
    for dotenv_path in candidates:
        if not os.path.isfile(dotenv_path):
            continue
        try:
            with open(dotenv_path, "r", encoding="utf-8-sig") as env_file:
                for raw_line in env_file:
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("export "):
                        line = line[7:].lstrip()
                    if "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip()
                    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                        continue
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"\"", "'"}:
                        value = value[1:-1]
                    else:
                        value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
                    # Do not overwrite variables explicitly supplied by the shell/service.
                    if key not in os.environ:
                        os.environ[key] = value
            loaded_from = dotenv_path
            print(f"[CONFIG] Loaded environment from {dotenv_path}")
            # Load only one project .env to avoid surprising precedence.
            break
        except OSError as exc:
            print(f"[CONFIG] Could not read {dotenv_path}: {exc}")
    return loaded_from


_DOTENV_PATH = _load_project_dotenv()


# ==============================================================================
# APP CONFIGURATION
# ==============================================================================
# GROQ SETTINGS — όρισε το GROQ_API_KEY στο environment ή από το UI.
# Μην ενσωματώνεις API keys μέσα στον πηγαίο κώδικα.
GROQ_API_KEY = ""
GROQ_MODEL = "openai/gpt-oss-120b"
# Comma-separated PydanticAI model chain. Each provider is used only when its key exists.
# Example: google:gemini-3.8-flash,groq:openai/gpt-oss-120b,openai:gpt-5-mini
# Fusion is intentionally excluded from defaults. Independent AI calls and marketplace workers run concurrently.
DEFAULT_AI_MODELS = os.getenv("SWITCH_AI_MODELS", f"freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:{GROQ_MODEL},openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite")
GROQ_AI_ENABLED = True  # AI activates only when at least one configured provider key exists.
GROQ_ENABLE_EMBEDDINGS = False  # Optional embeddings remain separate from chat providers.

# Προτεραιότητα: key γραμμένο εδώ, αλλιώς μεταβλητή περιβάλλοντος.
_GROQ_API_KEY_EFFECTIVE = GROQ_API_KEY.strip() or os.getenv("GROQ_API_KEY", "").strip()
if _GROQ_API_KEY_EFFECTIVE:
    os.environ["GROQ_API_KEY"] = _GROQ_API_KEY_EFFECTIVE

BASE_URL = "https://nswitchex.com"
DB_NAME = "nswitchex_normalized.db"
IMAGES_DIR = "images"
USER_DATA_DIR = ".playwright_profile"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
DEFAULT_CATALOG_HOURS = 12.0
DEFAULT_PRICE_MINUTES = 10.0
DEFAULT_CACHE_TTL_SECONDS = 3600  # 1 ώρα cache απευθείας από τη βάση

try:
    DEFAULT_WORKERS = max(1, min(12, int(os.getenv("SWITCH_WORKERS", "10"))))
except (TypeError, ValueError):
    DEFAULT_WORKERS = 8
DEFAULT_VISIBLE = False
DEFAULT_AUTO_WATCH = False
DEFAULT_AUTO_CATALOG = False
DEFAULT_STORES_CHECKED = False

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
SCHEDULER_POLL_SEC = 10.0
MIN_IMAGE_BYTES = 1000
MIN_VALID_PRICE_EUR = 8.0
MAX_VALID_PRICE_EUR = 250.0
MAX_LISTING_TITLE_LEN = 120
MAX_BODY_CHECKS_PER_STORE = 8
AI_MAX_DETAIL_ANALYSES_PER_STORE = 3  # Bound expensive detail-page verification across providers.
# Keep structured replies below common free-tier output-token/minute limits (e.g. Groq 1,000 OTPM).
try:
    AI_MAX_OUTPUT_TOKENS = max(350, min(900, int(os.getenv("SWITCH_AI_MAX_OUTPUT_TOKENS", "650"))))
except (TypeError, ValueError):
    AI_MAX_OUTPUT_TOKENS = 650
AI_DISCOVERY_MAX_LINKS = 32
AI_DISCOVERY_VISIBLE_TEXT_CHARS = 3000
AI_DISCOVERY_CONTEXT_CHARS = 150
