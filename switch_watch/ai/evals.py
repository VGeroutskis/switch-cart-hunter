import json
import re
import threading

from switch_watch.ai import listing
from switch_watch.ai import models
from switch_watch.ai import providers
from switch_watch.ai import retrieval
from switch_watch import db
from switch_watch import state
from switch_watch import text

def run_ai_eval_suite() -> dict:
    """Run classification and asking-price regression datasets using Pydantic Evals."""
    if not providers.ai_is_enabled():
        raise RuntimeError("Ενεργοποίησε πρώτα το AI και ρύθμισε credentials.")
    retrieval.rebuild_ai_indexes()
    classification_cases = [
        {"name":"real_switch_game", "expected":"accept", "title":"The Legend of Zelda Echoes of Wisdom Nintendo Switch", "body":"Πωλείται το αυθεντικό παιχνίδι The Legend of Zelda Echoes of Wisdom για Nintendo Switch. Πλήρες με κουτί."},
        {"name":"empty_box", "expected":"reject", "title":"Zelda Echoes of Wisdom Empty Box Nintendo Switch", "body":"Μόνο το άδειο κουτί. Δεν περιλαμβάνεται παιχνίδι ή cartridge."},
        {"name":"amiibo", "expected":"reject", "title":"Zelda Echoes of Wisdom Amiibo Nintendo Switch", "body":"Πωλείται φιγούρα Amiibo Zelda. Δεν είναι παιχνίδι."},
        {"name":"console", "expected":"reject", "title":"Nintendo Switch Console Zelda bundle", "body":"Πωλείται κονσόλα Nintendo Switch. Δεν πωλείται ξεχωριστά το παιχνίδι."},
        {"name":"wanted_ad", "expected":"reject", "title":"Ζητείται Zelda Echoes of Wisdom Nintendo Switch", "body":"Αγοράζω / ζητείται το παιχνίδι The Legend of Zelda Echoes of Wisdom."},
        {"name":"other_platform", "expected":"reject", "title":"Zelda Echoes of Wisdom Wii U", "body":"Πωλείται παιχνίδι για Wii U, όχι Nintendo Switch."},
    ]
    price_cases = [
        {"name":"asking_price_vs_shipping", "expected":"49.99", "title":"The Legend of Zelda Echoes of Wisdom Nintendo Switch", "body":"Πωλείται το παιχνίδι Nintendo Switch. Τιμή πώλησης: 49,99 €. Μεταφορικά 3,99 €. Σύνολο με μεταφορικά 53,98 €."},
        {"name":"sale_price_vs_original", "expected":"39.00", "title":"The Legend of Zelda Echoes of Wisdom Nintendo Switch", "body":"Τρέχουσα τιμή πώλησης 39,00 €. Αρχική τιμή 59,99 €. Προστασία αγοραστή 2,50 €."},
    ]
    results = []

    def classification_task(inputs: dict) -> str:
        game_title = inputs["game_title"]
        title = inputs["title"]
        body_text = inputs["body_text"]
        prompt = {"target_game": game_title, "marketplace":"EVAL_FIXTURE", "listing_title":title, "detail_page_text":body_text, "price_specific_dom_evidence":[], "deterministic_platform_check":"fixture only; infer platform only from supplied evidence", "task":"Classify the listing. Do not invent missing platform evidence."}
        out = providers._run_ai_agent_sync(providers._get_ai_agent("listing"), json.dumps(prompt, ensure_ascii=False))
        expected = next(c["expected"] for c in classification_cases if c["title"] == title)
        name = next(c["name"] for c in classification_cases if c["title"] == title)
        passed = out.decision == expected
        results.append({"name":name,"expected":expected,"actual":out.decision,"passed":passed,"reason":out.reason,"suite":"classification"})
        return out.decision

    def price_task(inputs: dict) -> str:
        game_title = inputs["game_title"]
        title = inputs["title"]
        body_text = inputs["body_text"]
        prompt = {"target_game":game_title,"marketplace":"EVAL_FIXTURE","listing_title":title,"detail_page_text":body_text,"price_specific_dom_evidence":[body_text],"deterministic_platform_check":"fixture: title/body explicitly identify Nintendo Switch 1","task":"Classify as an actual game for sale and extract the seller asking price in EUR. Quote the exact asking-price text, excluding shipping, totals and original prices."}
        out = providers._run_ai_agent_sync(providers._get_ai_agent("listing"), json.dumps(prompt, ensure_ascii=False))
        detail_quote = body_text
        extracted = listing._verified_ai_price(out.model_dump(), detail_quote, [detail_quote])
        actual = f"{extracted:.2f}" if extracted is not None else "unknown"
        expected = next(c["expected"] for c in price_cases if c["title"] == title and c["body"] == body_text)
        name = next(c["name"] for c in price_cases if c["title"] == title and c["body"] == body_text)
        passed = actual == expected
        results.append({"name":name,"expected":expected,"actual":actual,"passed":passed,"reason":out.reason,"suite":"price"})
        return actual

    if models.Dataset is not None and models.Case is not None and models.EqualsExpected is not None:
        cls_dataset = models.Dataset(name="switch_listing_classification", cases=[models.Case(name=c["name"], inputs={"game_title":"The Legend of Zelda: Echoes of Wisdom", "title":c["title"], "body_text":c["body"]}, expected_output=c["expected"]) for c in classification_cases], evaluators=[models.EqualsExpected()])
        cls_report = cls_dataset.evaluate_sync(classification_task, max_concurrency=2, progress=False)
        try: cls_report.print()
        except Exception: pass
        price_dataset = models.Dataset(name="switch_listing_price_extraction", cases=[models.Case(name=c["name"], inputs={"game_title":"The Legend of Zelda: Echoes of Wisdom", "title":c["title"], "body_text":c["body"]}, expected_output=c["expected"]) for c in price_cases], evaluators=[models.EqualsExpected()])
        price_report = price_dataset.evaluate_sync(price_task, max_concurrency=2, progress=False)
        try: price_report.print()
        except Exception: pass
        report_text = "Pydantic Evals: switch_listing_classification + switch_listing_price_extraction"
    else:
        for c in classification_cases:
            classification_task({"game_title":"The Legend of Zelda: Echoes of Wisdom", "title":c["title"], "body_text":c["body"]})
        for c in price_cases:
            price_task({"game_title":"The Legend of Zelda: Echoes of Wisdom", "title":c["title"], "body_text":c["body"]})
        report_text = "Local fallback eval runner (install pydantic-evals for Dataset reports)"

    # Retrieval evaluation against the current real game catalog (exact title must be retrievable).
    with state.DB_LOCK:
        conn = db.get_db_connection()
        catalog_sample = conn.execute("SELECT title FROM games ORDER BY title LIMIT 30").fetchall()
        conn.close()
    retrieval_results = []
    for row in catalog_sample:
        title = row["title"]
        found = retrieval.retrieve_ai_context(title, limit=10)
        passed_case = any(item.get("kind") == "product" and text.normalize_text(item.get("title", "")) == text.normalize_text(title) for item in found)
        retrieval_results.append({"name":"retrieve_" + title[:70],"expected":title,"actual":next((item.get("title") for item in found if item.get("kind")=="product"),"not_found"),"passed":passed_case,"reason":"Exact catalog-title retrieval via FTS5/hybrid retrieval","suite":"retrieval"})
    results.extend(retrieval_results)

    # Search-plan evaluation: every generated AI query must preserve a distinctive title token.
    search_results = []
    if providers.ai_is_enabled():
        with state.DB_LOCK:
            conn = db.get_db_connection()
            search_sample = conn.execute("SELECT title FROM games ORDER BY title LIMIT 3").fetchall()
            conn.close()
        for row in search_sample:
            title = row["title"]
            queries = listing.generate_ai_search_queries(title)
            anchors = [t for t in re.findall(r"[a-z0-9]+", text.normalize_text(title)) if len(t)>3 and t not in {"legend","nintendo","switch","edition","game"}]
            passed_case = bool(queries) and all(any(token in text.normalize_text(q) for token in anchors) for q in queries)
            search_results.append({"name":"search_plan_" + title[:70],"expected":"queries preserve game identity","actual":queries,"passed":passed_case,"reason":"AI search queries retain a distinctive game-title token","suite":"search"})
        results.extend(search_results)

    cls_results = [r for r in results if r["suite"] == "classification"]
    price_results = [r for r in results if r["suite"] == "price"]
    retrieval_passed = sum(1 for r in retrieval_results if r["passed"])
    search_passed = sum(1 for r in search_results if r["passed"])
    cls_passed = sum(1 for r in cls_results if r["passed"])
    price_passed = sum(1 for r in price_results if r["passed"])
    total, passed = len(results), cls_passed + price_passed + retrieval_passed + search_passed
    accuracy = round(passed / total, 4) if total else 0.0
    summary = {
        "classification_total":len(cls_results), "classification_passed":cls_passed,
        "classification_accuracy":round(cls_passed / len(cls_results),4) if cls_results else 0.0,
        "price_total":len(price_results), "price_passed":price_passed,
        "price_accuracy":round(price_passed / len(price_results),4) if price_results else 0.0,
        "retrieval_total":len(retrieval_results), "retrieval_passed":retrieval_passed,
        "retrieval_accuracy":round(retrieval_passed / len(retrieval_results),4) if retrieval_results else None,
        "search_plan_total":len(search_results), "search_plan_passed":search_passed,
        "search_plan_accuracy":round(search_passed / len(search_results),4) if search_results else None,
        "total":total,"passed":passed,"accuracy":accuracy,
    }
    with state.DB_LOCK:
        conn = db.get_db_connection(); retrieval.ensure_ai_schema(conn)
        cur = conn.execute("INSERT INTO ai_eval_runs(model,total,passed,accuracy,report_text) VALUES(?,?,?,?,?)", (providers.ai_model_name(), total, passed, accuracy, report_text + " | " + json.dumps(summary)))
        run_id = cur.lastrowid
        for r in results:
            conn.execute("INSERT INTO ai_eval_cases(run_id,case_name,expected,actual,passed,details) VALUES(?,?,?,?,?,?)", (run_id,r["name"],r["expected"] if isinstance(r["expected"],str) else json.dumps(r["expected"],ensure_ascii=False),r["actual"] if isinstance(r["actual"],str) else json.dumps(r["actual"],ensure_ascii=False),1 if r["passed"] else 0,r["suite"] + ": " + str(r["reason"])))
        conn.commit(); conn.close()
    summary.update({"run_id":run_id,"cases":results,"report":report_text,"model":providers.ai_model_name()})
    with providers.AI_CONFIG_LOCK:
        providers.AI_RUNTIME["last_eval"] = state.utc_now_str()
        providers.AI_RUNTIME["last_eval_summary"] = summary
    return summary


def start_ai_eval_thread():
    with providers.AI_CONFIG_LOCK:
        if providers.AI_RUNTIME.get("eval_running"):
            return False
        providers.AI_RUNTIME["eval_running"] = True
    def runner():
        try:
            run_ai_eval_suite()
        except Exception as exc:
            with providers.AI_CONFIG_LOCK:
                providers.AI_RUNTIME["last_error"] = f"Eval: {type(exc).__name__}: {exc}"
        finally:
            with providers.AI_CONFIG_LOCK:
                providers.AI_RUNTIME["eval_running"] = False
    threading.Thread(target=runner, daemon=True).start()
    return True
