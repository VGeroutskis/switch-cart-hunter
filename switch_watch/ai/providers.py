import re
import threading
import time
from collections import deque

from switch_watch.config import AI_MAX_OUTPUT_TOKENS, DEFAULT_AI_MODELS, GROQ_MODEL, os
from switch_watch.ai import models as models_mod
from switch_watch.ai import retrieval
from switch_watch import db
from switch_watch import state

_AI_PROVIDER_KEYS = {
    "groq": "GROQ_API_KEY",
    "google": "GOOGLE_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "cerebras": "CEREBRAS_API_KEY",
    "freellmapi": "FREELLMAPI_API_KEY",
}

AI_CONFIG_LOCK = threading.RLock()
AI_AGENT_LOCK = threading.RLock()
AI_RUNTIME = {
    "enabled": bool(any(os.getenv(v) for v in _AI_PROVIDER_KEYS.values())) or os.getenv("SWITCH_AI_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"},
    "model": os.getenv("SWITCH_AI_MODELS", os.getenv("SWITCH_AI_MODEL", DEFAULT_AI_MODELS)),
    "api_key_set_runtime": {name: False for name in _AI_PROVIDER_KEYS},
    "eval_running": False,
    "last_eval": None,
    "last_eval_summary": None,
    "last_error": None,
}
_AI_AGENTS = {}


_LOGFIRE_CONFIGURED = False
_AI_SEARCH_CACHE = {}
_AI_SEARCH_LOCK = threading.RLock()
_AI_SEARCH_KEY_LOCKS = {}
_AI_DISCOVERY_NEXT_PAGES = {}
_AI_DISCOVERY_PAGE_LOCK = threading.RLock()
_AI_CACHE_LOCK = threading.RLock()
_AI_PROVIDER_SLOT_LOCK = threading.RLock()  # Protect rolling-window counters, not network requests.
_AI_PROVIDER_STATE_LOCK = threading.RLock()  # Protect cooldown/health snapshots during concurrent requests.
_AI_ASYNC_LOOP = None
_AI_ASYNC_LOOP_THREAD = None
_AI_ASYNC_LOOP_READY = threading.Event()
_AI_ASYNC_LOOP_LOCK = threading.Lock()
_AI_AGENT_KIND_BY_ID = {}
_AI_RUN_DECISIONS = {}
_AI_RUN_DECISIONS_LOCK = threading.RLock()
_AI_PROVIDER_COOLDOWN = {}
# Conservative sliding-window limits. They are configurable with SWITCH_AI_<PROVIDER>_RPM.
# Google is deliberately below the commonly encountered 15 RPM free-tier ceiling.
_AI_PROVIDER_RPM_DEFAULTS = {
    "google": 10, "groq": 20, "openai": 60, "anthropic": 20,
    "openrouter": 10, "cerebras": 20, "freellmapi": 60,
}
_AI_PROVIDER_CALL_TIMES = {provider: deque() for provider in _AI_PROVIDER_RPM_DEFAULTS}
_AI_PROVIDER_HEALTH = {}


def ai_is_available() -> bool:
    return models_mod.Agent is not None and models_mod.ListingAIResult is not None


def ai_is_enabled() -> bool:
    with AI_CONFIG_LOCK:
        return bool(AI_RUNTIME.get("enabled"))


def ai_model_chain() -> list[str]:
    with AI_CONFIG_LOCK:
        raw = str(AI_RUNTIME.get("model") or DEFAULT_AI_MODELS)
    models = []
    raw = _normalize_ai_model_chain(raw)
    for item in re.split(r"[,;\n]+", raw):
        item = item.strip()
        if item and item not in models:
            models.append(item)
    return models


def ai_model_name() -> str:
    chain = ai_model_chain()
    return chain[0] if chain else f"groq:{GROQ_MODEL}"


def _model_provider(model: str) -> str:
    return model.split(":", 1)[0].strip().lower() if ":" in model else ""


def _provider_key_env(model: str) -> str | None:
    return _AI_PROVIDER_KEYS.get(_model_provider(model))


def _provider_configured(model: str) -> bool:
    env_name = _provider_key_env(model)
    if env_name is None:
        # Unknown/custom providers may use ADC or provider-specific credentials.
        return True
    return bool(os.getenv(env_name, "").strip())


def _normalize_ai_model_chain(raw: str) -> str:
    """Normalize legacy FreeLLMAPI Fusion entries to the supported auto router."""
    parts = []
    seen = set()
    for item in re.split(r"[,;\n]+", str(raw or "")):
        item = item.strip()
        if not item:
            continue
        if item.lower() == "freellmapi:fusion":
            item = "freellmapi:auto"
        key = item.lower()
        if key not in seen:
            parts.append(item)
            seen.add(key)
    return ",".join(parts)


def load_ai_runtime_settings():
    try:
        with state.DB_LOCK:
            conn = db.get_db_connection(); retrieval.ensure_ai_schema(conn)
            rows = conn.execute("SELECT key,value FROM ai_runtime_settings").fetchall()
            conn.close()
        values = {r["key"]:r["value"] for r in rows}
        with AI_CONFIG_LOCK:
            saved_model = (values.get("model") or "").strip()
            env_model = os.getenv("SWITCH_AI_MODELS", "").strip()
            legacy_env_model = os.getenv("SWITCH_AI_MODEL", "").strip()

            # Normalize BOTH sources. In v4 only the SQLite value was normalized;
            # an old SWITCH_AI_MODELS value in .env still forced Fusion at startup.
            if env_model:
                normalized_env = _normalize_ai_model_chain(env_model)
                AI_RUNTIME["model"] = normalized_env or DEFAULT_AI_MODELS
                if normalized_env != env_model:
                    print("[AI] Removed legacy freellmapi:fusion from SWITCH_AI_MODELS; using freellmapi:auto.")
            elif legacy_env_model:
                normalized_env = _normalize_ai_model_chain(legacy_env_model)
                AI_RUNTIME["model"] = normalized_env or DEFAULT_AI_MODELS
                if normalized_env != legacy_env_model:
                    print("[AI] Removed legacy freellmapi:fusion from SWITCH_AI_MODEL; using freellmapi:auto.")
            elif saved_model:
                normalized_saved = _normalize_ai_model_chain(saved_model)
                # Migrate prior built-in defaults to the current default ordering.
                old_defaults = {
                    f"google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:{GROQ_MODEL},openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite,freellmapi:auto",
                    f"freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:{GROQ_MODEL},openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite",
                    f"freellmapi:fusion,freellmapi:auto,google:gemini-3.8-flash,cerebras:zai-glm-4.7,groq:{GROQ_MODEL},openrouter:google/gemini-3.8-flash,google:gemini-3.5-flash-lite",
                }
                if saved_model in old_defaults:
                    normalized_saved = DEFAULT_AI_MODELS
                elif "," not in normalized_saved and normalized_saved.startswith("groq:"):
                    normalized_saved = f"freellmapi:auto,{normalized_saved},google:gemini-3.8-flash,google:gemini-3.5-flash-lite"
                elif normalized_saved.startswith("openai:") and not os.getenv("OPENAI_API_KEY"):
                    normalized_saved = DEFAULT_AI_MODELS
                AI_RUNTIME["model"] = normalized_saved or DEFAULT_AI_MODELS

                # Persist the normalized setting so Fusion cannot return from SQLite.
                if normalized_saved != saved_model:
                    with state.DB_LOCK:
                        conn = db.get_db_connection()
                        retrieval.ensure_ai_schema(conn)
                        conn.execute(
                            "INSERT OR REPLACE INTO ai_runtime_settings(key,value) VALUES(?,?)",
                            ("model", normalized_saved),
                        )
                        conn.commit()
                        conn.close()
                    print("[AI] Migrated saved model chain; freellmapi:fusion is now freellmapi:auto.")
            else:
                AI_RUNTIME["model"] = _normalize_ai_model_chain(str(AI_RUNTIME.get("model") or DEFAULT_AI_MODELS)) or DEFAULT_AI_MODELS

            if values.get("enabled") is not None:
                AI_RUNTIME["enabled"] = values["enabled"] == "1"
    except Exception as exc:
        print(f"[AI] Could not load saved settings: {exc}")


def _provider_rpm_limit(provider: str) -> int:
    env_name = f"SWITCH_AI_{provider.upper()}_RPM"
    try:
        return max(1, min(600, int(os.getenv(env_name, _AI_PROVIDER_RPM_DEFAULTS.get(provider, 10)))))
    except (TypeError, ValueError):
        return _AI_PROVIDER_RPM_DEFAULTS.get(provider, 10)


def _wait_for_provider_slot(provider: str) -> None:
    """Enforce a provider-wide rolling 60-second request budget without serializing HTTP calls."""
    limit = _provider_rpm_limit(provider)
    while True:
        with _AI_PROVIDER_SLOT_LOCK:
            calls = _AI_PROVIDER_CALL_TIMES.setdefault(provider, deque())
            now = time.time()
            while calls and now - calls[0] >= 60.0:
                calls.popleft()
            if len(calls) < limit:
                calls.append(now)
                return
            wait_for = max(0.25, 60.0 - (now - calls[0]) + 0.05)
            queue_len = len(calls)
        print(f"  [AI:RateLimit] {provider} queue: {queue_len}/{limit} requests in the last minute; waiting {wait_for:.1f}s")
        time.sleep(wait_for)


def _provider_health_snapshot() -> dict:
    now = time.time()
    snapshot = {}
    with _AI_PROVIDER_STATE_LOCK:
        cooldowns = dict(_AI_PROVIDER_COOLDOWN)
        health = dict(_AI_PROVIDER_HEALTH)
    for provider, env_name in _AI_PROVIDER_KEYS.items():
        until = cooldowns.get(f"provider:{provider}", 0)
        model_cooldowns = [v for k, v in cooldowns.items() if not k.startswith("provider:") and _model_provider(k) == provider and v > now]
        active_until = max([until, *model_cooldowns], default=0)
        configured = bool(os.getenv(env_name) or AI_RUNTIME.get("api_key_set_runtime", {}).get(provider))
        last = health.get(provider, {})
        snapshot[provider] = {
            "configured": configured,
            "status": ("cooldown" if active_until > now else (last.get("status") or ("ready" if configured else "missing_key"))),
            "cooldown_seconds": max(0, int(active_until - now)),
            "last_error": last.get("last_error", ""),
            "rpm_limit": _provider_rpm_limit(provider),
        }
    return snapshot


def ai_status_payload() -> dict:
    configured = {provider: bool(os.getenv(env_name) or AI_RUNTIME.get("api_key_set_runtime", {}).get(provider))
                  for provider, env_name in _AI_PROVIDER_KEYS.items()}
    return {
        "available": ai_is_available(),
        "enabled": ai_is_enabled(),
        "model": ",".join(ai_model_chain()),
        "configured": any(configured.values()),
        "providers": configured,
        "provider_health": _provider_health_snapshot(),
        "eval_running": bool(AI_RUNTIME.get("eval_running")),
        "last_eval": AI_RUNTIME.get("last_eval"),
        "last_eval_summary": AI_RUNTIME.get("last_eval_summary"),
        "last_error": AI_RUNTIME.get("last_error"),
    }


def _agent_for_model(kind: str, model: str):
    if not ai_is_available():
        raise RuntimeError('PydanticAI δεν είναι εγκατεστημένο. Εκτέλεσε: pip install "pydantic-ai-slim[groq,google,openai,anthropic,openrouter,cerebras]" pydantic-evals')
    key = (kind, model)
    with AI_AGENT_LOCK:
        if key not in _AI_AGENTS:
            global _LOGFIRE_CONFIGURED
            if not _LOGFIRE_CONFIGURED and models_mod.logfire is not None and os.getenv("SWITCH_LOGFIRE", "0").lower() in {"1", "true", "yes", "on"}:
                try:
                    models_mod.logfire.configure(send_to_logfire="if-token-present")
                    models_mod.logfire.instrument_pydantic_ai()
                    _LOGFIRE_CONFIGURED = True
                except Exception as exc:
                    print(f"[Logfire] Instrumentation unavailable: {exc}")
            agent_model = model
            if _model_provider(model) == "freellmapi":
                # FreeLLMAPI exposes an OpenAI-compatible Chat Completions endpoint.
                # Its unified key is generated in the local FreeLLMAPI dashboard.
                try:
                    from pydantic_ai.models.openai import OpenAIChatModel
                    from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
                except ImportError as exc:
                    raise RuntimeError(
                        "Το FreeLLMAPI χρειάζεται το OpenAI integration του PydanticAI. "
                        "Εγκατέστησε: pip install -U \"pydantic-ai-slim[openai]\""
                    ) from exc
                freellmapi_model = model.split(":", 1)[1].strip() or os.getenv("FREELLMAPI_MODEL", "auto")
                base_url = os.getenv("FREELLMAPI_BASE_URL", "http://localhost:3001/v1").strip().rstrip("/")
                api_key = os.getenv("FREELLMAPI_API_KEY", "").strip()
                if not api_key:
                    raise RuntimeError("Λείπει το FREELLMAPI_API_KEY από το .env (unified key από το FreeLLMAPI dashboard).")
                compatible_provider = OpenAICompatibleProvider(
                    "freellmapi", base_url=base_url, api_key=api_key
                )
                agent_model = OpenAIChatModel(freellmapi_model, provider=compatible_provider)
            if kind == "listing":
                schema_type = models_mod.ListingAIResult
                instructions = models_mod.AI_LISTING_INSTRUCTIONS
            elif kind == "search":
                schema_type = models_mod.SearchPlan
                instructions = models_mod.AI_SEARCH_INSTRUCTIONS
            elif kind == "discovery":
                schema_type = models_mod.DiscoveryResult
                instructions = models_mod.AI_DISCOVERY_INSTRUCTIONS
            else:
                raise ValueError(f"Unknown AI agent kind: {kind}")

            # FreeLLMAPI `auto` can route to backends with inconsistent
            # function/tool-calling support. PromptedOutput asks for schema-shaped
            # JSON instead; Pydantic validation remains mandatory and fail-closed.
            output_type = schema_type
            is_freellmapi = _model_provider(model) == "freellmapi"
            if is_freellmapi:
                if models_mod.PromptedOutput is None:
                    raise RuntimeError(
                        "Η εγκατεστημένη έκδοση PydanticAI δεν διαθέτει PromptedOutput. "
                        "Αναβάθμισε με: pip install -U pydantic-ai-slim[openai]"
                    )
                output_type = models_mod.PromptedOutput(schema_type)
                instructions = (
                    instructions
                    + "\n\nOUTPUT FORMAT REQUIREMENT: Return exactly one valid JSON object "
                    "matching the supplied schema. Do not use Markdown fences, explanations, "
                    "or surrounding text. Every required field must be present. "
                    "Use null only for fields that explicitly allow null."
                )

            agent = models_mod.Agent(
                agent_model,
                output_type=output_type,
                instructions=instructions,
                # One validation retry at most: free gateways may charge each retry.
                retries=1,
            )
            _AI_AGENTS[key] = agent
            _AI_AGENT_KIND_BY_ID[id(agent)] = kind
        return _AI_AGENTS[key]


def _get_ai_agent(kind: str):
    chain = ai_model_chain()
    if not chain:
        raise RuntimeError("Δεν έχει οριστεί κανένα AI model.")
    configured = [m for m in chain if _provider_configured(m)]
    if not configured:
        missing = sorted({_model_provider(m) for m in chain})
        raise RuntimeError("Δεν υπάρχει API key για κανένα configured provider: " + ", ".join(missing))
    construction_errors = []
    for model in configured:
        try:
            return _agent_for_model(kind, model)
        except Exception as exc:
            construction_errors.append(f"{model}: {type(exc).__name__}: {exc}")
            print(f"  [AI:Failover] Cannot initialize {model}; trying next provider.")
    raise RuntimeError("Δεν μπόρεσε να αρχικοποιηθεί κανένα AI model: " + " || ".join(construction_errors))



def _run_async_sync(coro):
    """Run PydanticAI coroutines on one shared event loop, safely from many worker threads."""
    import asyncio

    global _AI_ASYNC_LOOP, _AI_ASYNC_LOOP_THREAD
    with _AI_ASYNC_LOOP_LOCK:
        if _AI_ASYNC_LOOP is None or _AI_ASYNC_LOOP.is_closed():
            _AI_ASYNC_LOOP_READY.clear()

            def loop_runner():
                global _AI_ASYNC_LOOP
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                _AI_ASYNC_LOOP = loop
                _AI_ASYNC_LOOP_READY.set()
                loop.run_forever()

            _AI_ASYNC_LOOP_THREAD = threading.Thread(
                target=loop_runner,
                name="pydantic-ai-shared-event-loop",
                daemon=True,
            )
            _AI_ASYNC_LOOP_THREAD.start()
            if not _AI_ASYNC_LOOP_READY.wait(timeout=10):
                raise RuntimeError("Timed out starting the shared PydanticAI event loop.")
        loop = _AI_ASYNC_LOOP

    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None
    if running_loop is loop:
        raise RuntimeError("_run_async_sync cannot block from inside the PydanticAI event-loop thread.")

    future = asyncio.run_coroutine_threadsafe(coro, loop)
    return future.result()


def _safe_ai_exception_message(exc: BaseException) -> str:
    """Return useful provider diagnostics without exposing configured API secrets."""
    pieces = [f"{type(exc).__name__}: {exc}"]
    cause = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
    if cause is not None and cause is not exc:
        pieces.append(f"cause={type(cause).__name__}: {cause}")
    for attr in ("status_code", "body", "message", "model_name", "last_attempt"):
        try:
            value = getattr(exc, attr, None)
        except Exception:
            value = None
        if value not in (None, ""):
            pieces.append(f"{attr}={value!r}")
    message = " | ".join(pieces)
    for env_name in _AI_PROVIDER_KEYS.values():
        secret = os.getenv(env_name, "").strip()
        if len(secret) >= 8:
            message = message.replace(secret, "[REDACTED_API_KEY]")
    message = re.sub(
        r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+",
        r"\1[REDACTED]",
        message,
    )
    message = re.sub(r"(?i)(api[_ -]?key\s*[:=]\s*)[^\s,;]+", r"\1[REDACTED]", message)
    return re.sub(r"\s+", " ", message).strip()[:5000]


def _run_ai_agent_sync(agent, prompt: str):
    """Run an AI agent with provider-wide rate limiting and concurrent independent requests."""
    kind = _AI_AGENT_KIND_BY_ID.get(id(agent)) or "listing"
    chain = ai_model_chain()
    with AI_AGENT_LOCK:
        primary_key = next((key for key, value in _AI_AGENTS.items() if value is agent), None)
    primary_model = primary_key[1] if primary_key else ai_model_name()
    ordered = [primary_model] + [m for m in chain if m != primary_model]
    errors = []
    for model in ordered:
        provider = _model_provider(model)
        if not _provider_configured(model):
            errors.append(f"{model}: API key missing")
            with _AI_PROVIDER_STATE_LOCK:
                _AI_PROVIDER_HEALTH[provider] = {"status": "missing_key", "last_error": "API key missing"}
            continue
        with _AI_PROVIDER_STATE_LOCK:
            cooldown_until = max(_AI_PROVIDER_COOLDOWN.get(model, 0), _AI_PROVIDER_COOLDOWN.get(f"provider:{provider}", 0))
        if cooldown_until > time.time():
            errors.append(f"{model}: cooldown {int(cooldown_until-time.time())}s")
            continue
        try:
            candidate_agent = agent if model == primary_model else _agent_for_model(kind, model)
            _wait_for_provider_slot(provider)
            # Keep replies bounded, but allow the configured 900-token cap for structured output.
            result = _run_async_sync(
                candidate_agent.run(
                    prompt,
                    model_settings={"max_tokens": AI_MAX_OUTPUT_TOKENS},
                )
            ).output
            with _AI_PROVIDER_STATE_LOCK:
                _AI_PROVIDER_HEALTH[provider] = {"status": "ready", "last_error": ""}
            if model != primary_model:
                print(f"  [AI:Failover] {primary_model} unavailable; completed with {model}")
            return result
        except Exception as exc:
            message = str(exc)
            low = message.lower()
            is_rate = any(token in low for token in ("429", "rate limit", "ratelimit", "tokens per minute", "tpm", "tokens per day", "tpd", "quota", "resource_exhausted"))
            is_overload = any(token in low for token in ("503", "service unavailable", "model is overloaded", "high demand", "temporarily unavailable"))
            is_auth = any(token in low for token in ("401", "403", "invalid api key", "authentication", "unauthorized", "permission denied"))
            is_gateway_incompat = (
                "502" in low
                or "non-json body" in low
                or "not openai-compatible" in low
                or "provider error" in low
            )
            wait_seconds = 0.0
            for pattern in (
                r"try again in\s+(?:(\d+)m\s*)?(\d+(?:\.\d+)?)s",
                r"retry[- ]after[^0-9]*(\d+(?:\.\d+)?)",
                r"resets? in\s+(?:(\d+)h\s*)?(?:(\d+)m\s*)?(\d+(?:\.\d+)?)s?",
            ):
                match = re.search(pattern, low)
                if match:
                    groups = [float(x or 0) for x in match.groups()]
                    if len(groups) == 1:
                        wait_seconds = groups[0]
                    elif len(groups) == 2:
                        wait_seconds = groups[0] * 60 + groups[1]
                    else:
                        wait_seconds = groups[0] * 3600 + groups[1] * 60 + groups[2]
                    break
            with _AI_PROVIDER_STATE_LOCK:
                if provider == "freellmapi" and is_gateway_incompat:
                    wait_seconds = max(wait_seconds, 900)
                    _AI_PROVIDER_COOLDOWN[model] = time.time() + wait_seconds
                    health_status = "gateway_incompatible"
                elif is_rate:
                    if not wait_seconds:
                        wait_seconds = 3600 if ("tokens per day" in low or "tpd" in low or "daily" in low) else 65
                    until = time.time() + max(wait_seconds, 60)
                    _AI_PROVIDER_COOLDOWN[f"provider:{provider}"] = max(_AI_PROVIDER_COOLDOWN.get(f"provider:{provider}", 0), until)
                    health_status = "quota_exhausted" if ("tokens per day" in low or "tpd" in low or "daily" in low) else "rate_limited"
                elif is_overload:
                    wait_seconds = max(wait_seconds, 35)
                    _AI_PROVIDER_COOLDOWN[model] = time.time() + wait_seconds
                    health_status = "overloaded"
                elif is_auth:
                    wait_seconds = max(wait_seconds, 1800)
                    _AI_PROVIDER_COOLDOWN[model] = time.time() + wait_seconds
                    health_status = "auth_error"
                else:
                    _AI_PROVIDER_COOLDOWN[model] = time.time() + 15
                    health_status = "error"
                _AI_PROVIDER_HEALTH[provider] = {"status": health_status, "last_error": ""}
            errors.append(f"{model}: {safe_detail[:1200]}")
            with AI_CONFIG_LOCK:
                AI_RUNTIME["last_error"] = f"{model} [{health_status}] {safe_detail[:1400]}"
            print(
                f"  [AI:Failover] {model} failed ({health_status}): "
                f"{safe_detail[:2200]} | trying next configured provider if available."
            )
            continue
    raise RuntimeError("All configured AI models failed: " + " || ".join(errors))
