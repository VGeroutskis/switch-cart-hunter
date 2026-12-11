# Luna-only AI and AI cost in the UI — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `openai:gpt-6-luna` the only default AI model (others opt-in), stop truncation from disabling it, and record and show the AI cost of every price check.

**Architecture:** The default model list, token cap and truncation handling change in `config.py`/`ai/providers.py`. A new `ai/usage.py` holds a thread-local scan context and writes rows to a new `ai_usage` table after every successful AI call during a price check. Costs come from `genai-prices`. `queries.py` exposes totals, and the page shows them in the top bar and the panel.

**Tech Stack:** Python 3.12, stdlib `http.server`, SQLite, pydantic-ai 2.80, genai-prices 0.3.0, vanilla JS.

**Spec:** `docs/specs/2026-12-11-luna-only-ai-cost-design.md`

## Global Constraints

- No new runtime dependency. Pin the already-installed `genai-prices==0.3.0` explicitly in `Pipfile` and `requirements.txt`.
- No key or token in the DB, logs, API responses, tests or commits. Tests never hit the network (patch the agent/model; pydantic-ai `TestModel` is allowed).
- Tests use synthetic tmp DBs only (`synthetic_db` / `small_db` fixtures). Never touch the repo `data/`.
- UI text in Greek. Costs in USD formatted `Intl.NumberFormat('el-GR', {style:'currency', currency:'USD', maximumFractionDigits:4})`, «—» when null.
- Recording cost must never break a price check: any exception inside recording is caught and logged as one line.
- Read constants as `config.X` at call time.
- `PY=<venv>/bin/python` (the project's pipenv venv). Full suite: `$PY -m pytest -q` (baseline 175 passed).

## Review Focus

1. A price check where every listing was served from cache → the top bar shows 0,00 $ for the last check, not an older run's cost. (Task 2 test `test_cached_only_run_sets_run_id`.)
2. A model missing from genai-prices → tokens recorded, `cost_usd` NULL, the UI shows «—» for that part, and the check continues. (Task 2 test `test_unknown_model_records_tokens_without_cost`.)
3. An AI call outside a price check (`--check-game`, evals) → nothing is written. (Task 2 test `test_record_without_context_writes_nothing`.)
4. A truncated reply with luna as the only model → the store is kept as error with its last known price (not `not_found`), and luna is not put on cooldown for the next store. (Task 1 tests.)
5. A user with only a Groq key and the luna default → AI is disabled with one log line, not a crash on every check. (Task 1 test.)

---

### Task 1: Luna-only default, larger output cap, truncation is not a model fault

**Files:**
- Modify: `switch_cart_hunter/config.py` (`_BUILTIN_AI_MODELS`, `AI_MAX_OUTPUT_TOKENS`)
- Modify: `switch_cart_hunter/ai/providers.py` (`_run_ai_agent_sync` error classification, `ai_is_enabled`)
- Modify: `switch_cart_hunter/setup_wizard.py` (defaults; chain written on save), `switch_cart_hunter/web/static/setup.html`, `setup.js` (OpenAI key primary, the others in a collapsed «Προαιρετικοί πάροχοι (εφεδρικοί)» `<details>` section)
- Modify: `.env.example`, `README.md` (AI section: luna default, others opt-in, cap 350–4000 default 2000), `Pipfile`, `requirements.txt` (`genai-prices==0.3.0`)
- Test: `tests/test_config.py`, `tests/test_ai_chain.py` (new), `tests/test_setup.py`

**Interfaces:**
- Produces: `config._BUILTIN_AI_MODELS == "openai:gpt-6-luna"`; `config.AI_MAX_OUTPUT_TOKENS = env_int("SWITCH_AI_MAX_OUTPUT_TOKENS", 2000, 350, 4000)`; `providers.is_truncation(exc: BaseException) -> bool`.

- [ ] **Step 1: Write the failing tests**
  - `test_config.py::test_output_token_cap`: unset → 2000; `"4000"` → 4000; `"9000"` → 4000; `"100"` → 350.
  - `test_config.py::test_default_chain_is_luna`: `SWITCH_AI_MODELS` unset → `config.DEFAULT_AI_MODELS == "openai:gpt-6-luna"`.
  - `test_ai_chain.py::test_truncation_does_not_cool_down`: patch the agent run so the first call raises an exception whose message contains `IncompleteToolCall: Model token limit (2000) exceeded` and the second returns an output; call `_run_ai_agent_sync` twice with chain `openai:gpt-6-luna` → first raises `RuntimeError`, second returns, and `providers._AI_PROVIDER_COOLDOWN` has no key for the model.
  - `test_ai_chain.py::test_is_truncation`: True for messages containing `IncompleteToolCall`, `token limit`, `max_tokens`, `finish_reason='length'`; False for `503 high demand` and `Connection error`.
  - `test_ai_chain.py::test_no_keyed_model_disables_ai`: env has only `GROQ_API_KEY`, chain `openai:gpt-6-luna`, `SWITCH_AI_ENABLED` unset → `providers.ai_is_enabled()` is False.
  - `test_ai_chain.py::test_ai_failure_keeps_last_price`: in `synthetic_db`, save a found price for (game, store), then make `ai.listing.analyze_listing_with_ai` return `(None, None, None)` and run the store pipeline the way `_scan_tasks` does (with `search.search_store` patched to go through the AI path) → the row's status is `error` and its price is unchanged. If the existing pipeline cannot be driven without a browser, assert the same through `save_store_result(game, store, None, "error")` together with the status `choose_best` returns for an AI failure, and say which in the report.
  - `test_setup.py::test_save_chain_luna_with_openai_key`: save with `OPENAI_API_KEY` → `.env` has `SWITCH_AI_MODELS=openai:gpt-6-luna`; save with only `GROQ_API_KEY` → `SWITCH_AI_MODELS` starts with `groq:`.
- [ ] **Step 2: Run them, expect failures.** `$PY -m pytest -q tests/test_config.py tests/test_ai_chain.py tests/test_setup.py`
- [ ] **Step 3: Implement.**
  - `is_truncation` lowercases `type(exc).__name__ + str(exc)` and matches `incompletetoolcall`, `token limit`, `max_tokens`, `finish_reason='length'`, `finish_reason="length"`.
  - In the `except` of `_run_ai_agent_sync`, check `is_truncation` before the other classes: no cooldown entry, `health_status = "truncated"`, append the error, continue.
  - `ai_is_enabled` returns False, logging once per process `Κανένα μοντέλο της SWITCH_AI_MODELS δεν έχει κλειδί`, when no model in the active chain has a key for its provider (FreeLLMAPI counts as keyed when `FREELLMAPI_BASE_URL` is set).
  - The wizard's save writes `openai:gpt-6-luna` if an OpenAI key was given; otherwise the default model of the first optional provider with a key, taken from the old built-in list.
- [ ] **Step 4: Run the covering tests, then the full suite.** Expected: all pass.
- [ ] **Step 5: Commit** `feat(ai): gpt-6-luna as the only default model; 2000-token cap; truncation no longer cools a model down`

### Task 2: Record AI usage and cost per price check

**Review:** per-task — persisted format + concurrency (new table; thread-local context across worker threads)

**Files:**
- Create: `switch_cart_hunter/ai/usage.py`
- Modify: `switch_cart_hunter/db.py` (table + indexes in schema/`init_db`), `switch_cart_hunter/ai/providers.py` (call `usage.record` after a successful run), `switch_cart_hunter/watcher.py` (`execute_pair_tasks` sets `run_id` and meta; `worker_scan_chunk`/`_scan_tasks` set context per task)
- Test: `tests/test_ai_usage.py` (new)

**Interfaces:**
- Consumes: Task 1's chain.
- Produces:
  - Table `ai_usage(id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, game_id INTEGER, store_id INTEGER, model TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost_usd REAL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)`, with indexes `(game_id, run_id)` and `(created_at)`.
  - `usage.scan_context(run_id: int, game_id: int, store_id: int) -> ContextManager[None]` (thread-local, restores the previous value).
  - `usage.record(model: str, run_usage) -> None` (`model` is `"provider:name"`; no-op without context; never raises).
  - `usage.cost_usd(model: str, run_usage) -> float | None`.
  - Meta key `last_prices_run_id` (via `db.set_meta_ts`/`get_meta_ts`, stored as a number).

- [ ] **Step 1: Write the failing tests** (`tests/test_ai_usage.py`, all on `synthetic_db`):
  - `test_cost_for_luna`: `cost_usd("openai:gpt-6-luna", RunUsage(input_tokens=1000, output_tokens=500)) == pytest.approx(0.00035)`.
  - `test_unknown_model_records_tokens_without_cost`: inside `scan_context(7, 1, 1)`, `record("openai:nope-xyz", RunUsage(input_tokens=10, output_tokens=5))` → one row with tokens 10/5 and `cost_usd IS NULL`.
  - `test_record_without_context_writes_nothing`: `record(...)` outside a context → 0 rows.
  - `test_context_is_per_thread`: two threads with contexts (1, 1, 1) and (2, 2, 2), each records once → rows carry their own run_id and game_id.
  - `test_record_never_raises`: patch the DB write to raise → `record` returns None and the row count stays 0.
  - `test_provider_records_after_success`: chain `openai:gpt-6-luna` with the agent run patched to return an object with `.output` and `.usage = RunUsage(input_tokens=100, output_tokens=50)`, inside `scan_context(3, 1, 1)` → one row with model `openai:gpt-6-luna`.
  - `test_cached_only_run_sets_run_id`: `execute_pair_tasks` where every pair is cached (`db.get_cached_pairs` patched to return all keys) → `get_meta_ts("last_prices_run_id") > 0` and no `ai_usage` rows.
- [ ] **Step 2: Run them, expect failures.** `$PY -m pytest -q tests/test_ai_usage.py`
- [ ] **Step 3: Implement.**
  - `cost_usd` splits `provider:name` and calls `genai_prices.calc_price(run_usage, model_ref=name, provider_id=provider)`; on `LookupError` it returns None, otherwise `float(total_price)`.
  - `record` inserts under `state.DB_LOCK` with its own connection and catches every exception, logging `[AI:Usage] καταγραφή απέτυχε: <type>`.
  - In `_run_ai_agent_sync`, keep the run result, read `.usage` (a property in pydantic-ai 2.80) and call `usage.record(model, result.usage)` before returning `.output`.
  - `execute_pair_tasks` computes `run_id = int(time.time())` right after `started_at` and writes `db.set_meta_ts("last_prices_run_id", run_id)` on both the cached-only path and the normal path. It passes `run_id` to `worker_scan_chunk(chunk, visible, run_id)` and from there to `_scan_tasks`, which wraps each task in `usage.scan_context(run_id, game["id"], store["id"])`.
- [ ] **Step 4: Run the covering tests, then the full suite.**
- [ ] **Step 5: Commit** `feat(ai): record tokens and USD cost of every AI call in a price check`

### Task 3: Show AI cost in the API and the page

**Files:**
- Modify: `switch_cart_hunter/web/queries.py` (`summary`, `game_detail`), `switch_cart_hunter/web/static/index.html`, `app.js`, `app.css`, `README.md` (one line on the cost display and its success-only limit)
- Test: `tests/test_api.py`, `tests/test_ui.py`

**Interfaces:**
- Consumes: Task 2 table and meta key.
- Produces:
  - `summary()` adds `ai_cost_last_run_usd: float | None` (sum for `last_prices_run_id`; `0.0` when that run has no rows; None when no run id) and `ai_cost_month_usd: float | None` (sum since the 1st of the current local month, computed as UTC bounds; None when there are no rows).
  - `game_detail()` adds `ai_cost_last_usd` (sum for this game's largest `run_id`) and `ai_cost_total_usd`, both None when there are no rows.

- [ ] **Step 1: Write the failing tests**
  - `test_api.py::test_summary_ai_costs`: insert rows for runs 1 (0.01) and 2 (0.002 + 0.003), meta `last_prices_run_id = 2` → `ai_cost_last_run_usd == pytest.approx(0.005)`, `ai_cost_month_usd == pytest.approx(0.015)`.
  - `test_api.py::test_summary_ai_cost_zero_for_cached_run`: meta `last_prices_run_id = 3` with no rows for 3 → `ai_cost_last_run_usd == 0.0`.
  - `test_api.py::test_game_detail_ai_costs`: rows for game 1 in runs 1 and 2 → last equals run 2's sum, total equals both runs; game 2 → both None.
  - `test_ui.py::test_ai_cost_shown`: seed rows → `#bar-ai` contains «$», and the opened panel's `#p-ai-cost` contains «$»; with no rows, `#p-ai-cost` shows «—». The test ends with `errors == []`.
- [ ] **Step 2: Run them, expect failures.**
- [ ] **Step 3: Implement.**
  - Top bar chip `#bar-ai`: «🤖 AI: τελευταίος <x> · μήνας <y>», with `title` «Κόστος AI σε USD, μόνο επιτυχημένες κλήσεις».
  - Panel line `#p-ai-cost`: «Κόστος AI: τελευταίος έλεγχος <x> · σύνολο <y>».
  - Use the USD formatter from Global Constraints. The chip must fit at 390 px (it scrolls with the other chips).
- [ ] **Step 4: Run the covering tests, then the full suite.**
- [ ] **Step 5: Commit** `feat(ui): AI cost per check in the top bar and per game in the panel`

### Task 4 (controller + user): live check

- [ ] **Step 1 (controller, by explicit user instruction 11/12/2026):** in `data/.env`, replace only the `SWITCH_AI_MODELS=` line with `SWITCH_AI_MODELS=openai:gpt-6-luna`. Use a script that keeps every other byte, prints nothing from the file, and makes a 0600 temp backup that it deletes at the end. Then `docker compose restart`. No code path rewrites an existing `.env` (no migration). The wizard writes `.env` only when it is missing (`setup_wizard.write_env`), and the app writes its DB in `data/` as before.
- [ ] **Step 2:** `docker compose up -d --build`, wait for healthy, run `docker compose run --rm app --check-game "The Legend of Zelda: Link's Awakening" --check-store Skroutz`, and confirm the log has no `cooldown` lines from truncation.
- [ ] **Step 3 (controller):** trigger «⚡ Έλεγχος τώρα» on one game, temporarily watched if needed, and restore its status afterwards. Read `/api/summary` (expects a non-null `ai_cost_last_run_usd`) and take desktop and mobile screenshots of the chip and the panel line.
