import hashlib
import json
import re
import sqlite3
import threading

from switch_watch.config import GROQ_ENABLE_EMBEDDINGS, os
from switch_watch.ai import models
from switch_watch.ai import providers
from switch_watch import db
from switch_watch import state
from switch_watch import text as text_mod

_AI_EMBEDDER = None
_AI_EMBEDDER_LOCK = threading.RLock()
_AI_QUERY_EMBED_CACHE = {}


def _fts_query(text: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9Α-Ωα-ω]+", text_mod.normalize_text(text or ""))
    return " OR ".join('"' + t.replace('"', '') + '"' for t in tokens if len(t) > 1)[:900]


def ensure_ai_schema(conn: sqlite3.Connection):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS ai_listing_evidence (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        game_id INTEGER,
        game_title TEXT NOT NULL,
        store_name TEXT NOT NULL,
        listing_title TEXT NOT NULL,
        listing_url TEXT NOT NULL UNIQUE,
        detail_text TEXT NOT NULL DEFAULT '',
        decision TEXT NOT NULL DEFAULT 'review',
        item_type TEXT,
        platform TEXT,
        sale_status TEXT,
        confidence REAL,
        price_eur REAL,
        price_evidence TEXT,
        reason TEXT,
        body_hash TEXT,
        checked_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_ai_evidence_game ON ai_listing_evidence(game_title, checked_at);
    CREATE TABLE IF NOT EXISTS ai_search_cache (
        cache_key TEXT PRIMARY KEY,
        queries_json TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS ai_eval_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        model TEXT NOT NULL,
        total INTEGER NOT NULL,
        passed INTEGER NOT NULL,
        accuracy REAL NOT NULL,
        report_text TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS ai_eval_cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL,
        case_name TEXT NOT NULL,
        expected TEXT NOT NULL,
        actual TEXT NOT NULL,
        passed INTEGER NOT NULL,
        details TEXT,
        FOREIGN KEY(run_id) REFERENCES ai_eval_runs(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS ai_runtime_settings (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    CREATE TABLE IF NOT EXISTS ai_embeddings (
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        embedding_model TEXT NOT NULL,
        embedding_json TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(entity_type, entity_id)
    );
    """)
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS game_search_fts USING fts5(game_id UNINDEXED, title, aliases, tokenize='unicode61 remove_diacritics 2')")
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS listing_evidence_fts USING fts5(evidence_id UNINDEXED, game_title, listing_title, detail_text, store_name, tokenize='unicode61 remove_diacritics 2')")
    except sqlite3.OperationalError as exc:
        print(f"[AI Index] FTS5 unavailable; using LIKE retrieval fallback: {exc}")


def rebuild_ai_indexes():
    """Build local product/listing retrieval indexes; no external vector service required."""
    with state.DB_LOCK:
        conn = db.get_db_connection()
        ensure_ai_schema(conn)
        try:
            conn.execute("DELETE FROM game_search_fts")
            rows = conn.execute("SELECT id, title, slug, summary FROM games").fetchall()
            for row in rows:
                aliases = " ".join(x for x in (row["slug"], row["summary"] or "") if x)
                conn.execute("INSERT INTO game_search_fts(game_id,title,aliases) VALUES(?,?,?)", (str(row["id"]), row["title"], aliases[:4000]))
            conn.execute("DELETE FROM listing_evidence_fts")
            ev_rows = conn.execute("SELECT id,game_title,listing_title,detail_text,store_name FROM ai_listing_evidence").fetchall()
            for row in ev_rows:
                conn.execute("INSERT INTO listing_evidence_fts(evidence_id,game_title,listing_title,detail_text,store_name) VALUES(?,?,?,?,?)", (str(row["id"]), row["game_title"], row["listing_title"], (row["detail_text"] or "")[:8000], row["store_name"]))
        except sqlite3.OperationalError:
            pass
        conn.commit()
        conn.close()


def _get_ai_embedder():
    global _AI_EMBEDDER
    if models.Embedder is None:
        return None
    with _AI_EMBEDDER_LOCK:
        if _AI_EMBEDDER is None:
            _AI_EMBEDDER = models.Embedder(os.getenv("SWITCH_AI_EMBEDDING_MODEL", "openai:text-embedding-3-small"))
        return _AI_EMBEDDER


def _embed_query(text: str) -> list[float] | None:
    if not GROQ_ENABLE_EMBEDDINGS or providers._model_provider(providers.ai_model_name()) == "groq":
        return None
    if not providers.ai_is_enabled() or models.Embedder is None or not os.getenv("OPENAI_API_KEY"):
        return None
    key = text_mod.normalize_text(text)
    if key in _AI_QUERY_EMBED_CACHE:
        return _AI_QUERY_EMBED_CACHE[key]
    try:
        result = providers._run_async_sync(_get_ai_embedder().embed_query(text))
        vector = list(result.embeddings[0])
        _AI_QUERY_EMBED_CACHE[key] = vector
        return vector
    except Exception as exc:
        print(f"[AI Retrieval] Query embedding unavailable; using FTS only: {type(exc).__name__}: {exc}")
        return None


def _upsert_ai_embedding(entity_type: str, entity_id: str, text_value: str):
    if not GROQ_ENABLE_EMBEDDINGS or providers._model_provider(providers.ai_model_name()) == "groq":
        return
    if not providers.ai_is_enabled() or models.Embedder is None or not os.getenv("OPENAI_API_KEY"):
        return
    clean = re.sub(r"\s+", " ", text_value or "").strip()[:7000]
    if len(clean) < 8:
        return
    digest = hashlib.sha256(clean.encode("utf-8", "ignore")).hexdigest()
    model = os.getenv("SWITCH_AI_EMBEDDING_MODEL", "openai:text-embedding-3-small")
    try:
        with state.DB_LOCK:
            conn = db.get_db_connection(); ensure_ai_schema(conn)
            row = conn.execute("SELECT content_hash FROM ai_embeddings WHERE entity_type=? AND entity_id=?", (entity_type, entity_id)).fetchone()
            if row and row["content_hash"] == digest:
                conn.close(); return
            conn.close()
        result = providers._run_async_sync(_get_ai_embedder().embed_documents([clean]))
        vector = list(result.embeddings[0])
        with state.DB_LOCK:
            conn = db.get_db_connection(); ensure_ai_schema(conn)
            conn.execute("INSERT INTO ai_embeddings(entity_type,entity_id,embedding_model,embedding_json,content_hash,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(entity_type,entity_id) DO UPDATE SET embedding_model=excluded.embedding_model,embedding_json=excluded.embedding_json,content_hash=excluded.content_hash,updated_at=excluded.updated_at", (entity_type, entity_id, model, json.dumps(vector), digest, state.utc_now_str()))
            conn.commit(); conn.close()
    except Exception as exc:
        print(f"[AI Retrieval] Document embedding skipped: {type(exc).__name__}: {exc}")


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return -1.0
    dot = sum(x*y for x,y in zip(a,b))
    na = sum(x*x for x in a) ** 0.5
    nb = sum(y*y for y in b) ** 0.5
    return dot / (na*nb) if na and nb else -1.0


def retrieve_ai_context(game_title: str, limit: int = 5) -> list[dict]:
    """Hybrid retrieval: SQLite FTS5 lexical search plus optional PydanticAI embeddings."""
    results = []
    query = _fts_query(game_title)
    with state.DB_LOCK:
        conn = db.get_db_connection()
        try:
            if query:
                rows = conn.execute("SELECT g.id,g.title,f.aliases FROM game_search_fts f JOIN games g ON g.id=CAST(f.game_id AS INTEGER) WHERE game_search_fts MATCH ? ORDER BY bm25(game_search_fts) LIMIT ?", (query, limit)).fetchall()
                results.extend({"kind":"product", "title":r["title"], "aliases":r["aliases"]} for r in rows)
            if query:
                rows = conn.execute("SELECT e.id,e.game_title,e.listing_title,e.store_name,e.decision,e.price_eur,e.reason,e.listing_url FROM listing_evidence_fts f JOIN ai_listing_evidence e ON e.id=CAST(f.evidence_id AS INTEGER) WHERE listing_evidence_fts MATCH ? ORDER BY bm25(listing_evidence_fts), e.checked_at DESC LIMIT ?", (query, limit)).fetchall()
                results.extend({"kind":"listing", **dict(r)} for r in rows)
        except sqlite3.OperationalError:
            tokens = [t for t in re.findall(r"[a-z0-9]+", text_mod.normalize_text(game_title)) if len(t)>2][:5]
            if tokens:
                where = " OR ".join("lower(game_title) LIKE ? OR lower(listing_title) LIKE ?" for _ in tokens)
                params = tuple(v for t in tokens for v in (f"%{t}%", f"%{t}%"))
                rows = conn.execute(f"SELECT id,game_title,listing_title,store_name,decision,price_eur,reason,listing_url FROM ai_listing_evidence WHERE {where} ORDER BY checked_at DESC LIMIT ?", params+(limit,)).fetchall()
                results.extend({"kind":"listing", **dict(r)} for r in rows)
        vector_rows = conn.execute("SELECT e.id,e.game_title,e.listing_title,e.store_name,e.decision,e.price_eur,e.reason,e.listing_url,v.embedding_json FROM ai_listing_evidence e JOIN ai_embeddings v ON v.entity_type='listing' AND v.entity_id=e.listing_url WHERE v.embedding_model=? ORDER BY e.checked_at DESC LIMIT 300", (os.getenv("SWITCH_AI_EMBEDDING_MODEL", "openai:text-embedding-3-small"),)).fetchall()
        conn.close()
    query_vector = _embed_query(game_title)
    if query_vector and vector_rows:
        ranked = []
        for row in vector_rows:
            try:
                score = _cosine_similarity(query_vector, json.loads(row["embedding_json"]))
            except Exception:
                continue
            if score >= 0.25:
                item = {"kind":"semantic_listing", **{k:row[k] for k in ("id","game_title","listing_title","store_name","decision","price_eur","reason","listing_url")}, "similarity":round(score,4)}
                ranked.append(item)
        ranked.sort(key=lambda x:x["similarity"], reverse=True)
        results.extend(ranked[:limit])
    # Deduplicate retrieved listing URLs while preserving lexical-first order.
    deduped, seen = [], set()
    for item in results:
        marker = item.get("listing_url") or (item.get("kind"), item.get("title"))
        if marker in seen:
            continue
        seen.add(marker); deduped.append(item)
    return deduped[:limit * 2]


def _save_ai_listing_evidence(game_id: int | None, game_title: str, store_name: str, candidate: dict, detail_text: str, result: dict, body_hash: str):
    with state.DB_LOCK:
        conn = db.get_db_connection()
        ensure_ai_schema(conn)
        if game_id is None:
            game_row = conn.execute("SELECT id FROM games WHERE title=? LIMIT 1", (game_title,)).fetchone()
            game_id = int(game_row["id"]) if game_row else None
        conn.execute("""
            INSERT INTO ai_listing_evidence(game_id,game_title,store_name,listing_title,listing_url,detail_text,decision,item_type,platform,sale_status,confidence,price_eur,price_evidence,reason,body_hash,checked_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(listing_url) DO UPDATE SET
              game_id=excluded.game_id,game_title=excluded.game_title,store_name=excluded.store_name,
              listing_title=excluded.listing_title,detail_text=excluded.detail_text,decision=excluded.decision,
              item_type=excluded.item_type,platform=excluded.platform,sale_status=excluded.sale_status,
              confidence=excluded.confidence,price_eur=excluded.price_eur,price_evidence=excluded.price_evidence,
              reason=excluded.reason,body_hash=excluded.body_hash,checked_at=excluded.checked_at
        """, (game_id, game_title, store_name, candidate.get("title", ""), candidate.get("url", ""), detail_text[:5200], result.get("decision", "review"), result.get("item_type"), result.get("platform"), result.get("sale_status"), result.get("confidence"), result.get("price_eur"), result.get("price_evidence"), result.get("reason"), body_hash, state.utc_now_str()))
        row = conn.execute("SELECT id FROM ai_listing_evidence WHERE listing_url=?", (candidate.get("url", ""),)).fetchone()
        evidence_id = row["id"] if row else None
        if evidence_id is not None:
            try:
                conn.execute("DELETE FROM listing_evidence_fts WHERE evidence_id=?", (str(evidence_id),))
                conn.execute("INSERT INTO listing_evidence_fts(evidence_id,game_title,listing_title,detail_text,store_name) VALUES(?,?,?,?,?)", (str(evidence_id), game_title, candidate.get("title", ""), detail_text[:8000], store_name))
            except sqlite3.OperationalError:
                pass
        conn.commit()
        conn.close()
    _upsert_ai_embedding("listing", candidate.get("url", ""), game_title + " " + candidate.get("title", "") + " " + detail_text[:5000])
