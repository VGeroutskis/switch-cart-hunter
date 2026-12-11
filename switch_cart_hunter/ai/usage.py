import threading
from contextlib import contextmanager

from genai_prices import calc_price

from switch_cart_hunter import db, state

_ctx = threading.local()


@contextmanager
def scan_context(run_id: int, game_id: int, store_id: int):
    """Tag AI calls made on this thread with the price check they belong to."""
    previous = getattr(_ctx, "value", None)
    _ctx.value = (run_id, game_id, store_id)
    try:
        yield
    finally:
        _ctx.value = previous


def cost_usd(model: str, run_usage) -> float | None:
    """USD price of one run ("provider:name"), None when genai-prices does not know the model."""
    provider, _, name = model.partition(":")
    try:
        return float(calc_price(run_usage, model_ref=name, provider_id=provider).total_price)
    except LookupError:
        return None


def record(model: str, run_usage) -> None:
    """Persist tokens and cost of one successful AI call; no-op outside a scan, never raises."""
    ctx = getattr(_ctx, "value", None)
    if ctx is None or run_usage is None:
        return
    try:
        cost = cost_usd(model, run_usage)
        with state.DB_LOCK:
            conn = db.get_db_connection()
            try:
                conn.execute(
                    "INSERT INTO ai_usage (run_id, game_id, store_id, model, input_tokens, output_tokens, cost_usd) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (*ctx, model, run_usage.input_tokens, run_usage.output_tokens, cost),
                )
                conn.commit()
            finally:
                conn.close()
    except Exception as exc:
        print(f"  [AI:Usage] καταγραφή απέτυχε: {type(exc).__name__}")
