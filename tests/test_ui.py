import json
import os
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from switch_cart_hunter import db, state
from switch_cart_hunter.runlock import run_lock
from switch_cart_hunter.web import queries
from switch_cart_hunter.web.server import CollectionHandler

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def serve(env_file):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), CollectionHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def open_page(serve):
    """Yields open(viewport=None) -> (page, errors); one headless Chromium per test."""
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except Exception as exc:
            if os.environ.get("SWITCH_REQUIRE_BROWSER"):  # CI: a missing browser is a failure, not a silent skip
                raise
            pytest.skip(f"Chromium δεν ξεκινά: {type(exc).__name__}")
        errors = []

        def open_(viewport=None, path="/"):
            page = browser.new_page(**({"viewport": viewport} if viewport else {}))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(serve + path)
            return page, errors

        yield open_
        browser.close()


def api(base, path):
    with urllib.request.urlopen(base + path) as r:
        return json.loads(r.read())


def rows(page):
    return page.locator("#list li").count()


def test_list_and_tabs(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    assert "/ 2" in page.inner_text("#bar-owned")
    assert page.get_attribute("#tab-missing", "aria-pressed") == "true"  # default tab
    assert rows(page) == 1
    page.click("#tab-wanted")
    assert rows(page) == 1
    page.click("#tab-all")
    assert rows(page) == 2
    page.reload()
    page.wait_for_selector("#list li")
    assert rows(page) == 2  # the tab the user picked is remembered
    assert errors == []


def test_grid_is_default_and_list_is_remembered(small_db, open_page):
    page, errors = open_page({"width": 390, "height": 844})
    page.wait_for_selector("#list li")
    assert page.get_attribute("#view-grid", "aria-pressed") == "true"
    cols = page.evaluate("getComputedStyle(document.getElementById('list')).gridTemplateColumns.split(' ').length")
    assert cols == 2  # two cards per row on a phone
    page.click("#view-list")
    assert "grid" not in (page.get_attribute("#list", "class") or "")
    page.reload()
    page.wait_for_selector("#list li")
    assert page.get_attribute("#view-list", "aria-pressed") == "true"  # the chosen view is remembered
    assert "grid" not in (page.get_attribute("#list", "class") or "")
    page.click("#view-grid")
    page.click("#list li .open")
    page.wait_for_selector("#panel:not([hidden])")  # a card opens the same panel
    assert errors == []


def test_grid_tiles_have_one_fixed_size(small_db, open_page):
    conn = db.get_db_connection()
    conn.execute("UPDATE games SET title = ? WHERE id = 2", ("A Very Long Game Title That Needs Three Or Four Lines On A Card",))
    conn.commit()
    conn.close()
    queries.update_game(2, "owned", None, False)  # adds the «το έχεις» line that used to grow the card
    page, errors = open_page({"width": 1440, "height": 900})
    page.click("#tab-all")
    page.wait_for_selector("#list.grid li >> nth=1")
    heights = page.eval_on_selector_all("#list.grid li .open", "els => els.map(e => e.offsetHeight)")
    assert len(heights) == 2 and len(set(heights)) == 1, heights  # content never changes a card's size
    assert errors == []


def test_search_filters(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    page.click("#tab-all")
    page.fill("#search", "zelda")
    assert rows(page) == 1
    assert errors == []


def test_panel_with_history(small_db, open_page):
    page, errors = open_page()
    page.click("#tab-all")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    panel = page.locator("[role=dialog]")
    assert "Περιγραφή" in panel.inner_text()
    assert panel.locator("svg").count() == 1
    assert panel.locator("svg polyline, svg path").count() >= 1
    first = panel.locator("#price-table .price").first.inner_text().replace("\xa0", " ")
    assert first == "56,23 €"
    page.keyboard.press("Escape")
    assert not page.locator("[role=dialog]").is_visible()
    assert page.evaluate("document.activeElement.closest('li').innerText.includes('Zelda Test')")
    assert errors == []


def test_panel_without_history(small_db, open_page):
    page, errors = open_page()
    page.click("#list li:has-text('Game Two') .open")
    page.wait_for_selector("[role=dialog]")
    assert "Δεν υπάρχει ιστορικό ακόμα" in page.inner_text("[role=dialog]")
    assert errors == []


def test_set_target_and_watch(small_db, open_page, serve):
    page, errors = open_page()
    page.click("#list li:has-text('Game Two') .open")
    page.wait_for_selector("[role=dialog]")
    page.fill("#target", "50")
    with page.expect_response(lambda r: r.request.method == "POST"):
        page.press("#target", "Enter")
    detail = api(serve, "/api/games/2")
    assert detail["target_price"] == 50 and detail["status"] == "wanted"
    with page.expect_response(lambda r: r.request.method == "POST"):
        page.click("#btn-owned")
    assert api(serve, "/api/games/2")["status"] == "owned"
    assert errors == []


def test_owned_toggle_on_the_card(small_db, open_page, serve):
    queries.update_game(2, None, 50, True)  # watched with a target: un-owning must not fall back to "wanted"
    page, errors = open_page()
    page.click("#tab-all")
    own = "#list li:has-text('Game Two') .own"
    assert page.get_attribute(own, "aria-pressed") == "false"
    with page.expect_response(lambda r: r.request.method == "POST"):
        page.click(own)
    assert api(serve, "/api/games/2")["status"] == "owned"
    page.wait_for_selector(f"{own}[aria-pressed=true]")
    with page.expect_response(lambda r: r.request.method == "POST"):
        page.click(own)
    detail = api(serve, "/api/games/2")
    assert detail["status"] == "none" and detail["target_price"] is None
    assert errors == []


def test_mobile_panel_fullscreen(small_db, open_page):
    page, errors = open_page({"width": 390, "height": 844})
    page.click("#tab-all")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    assert page.locator("[role=dialog]").bounding_box()["width"] == page.evaluate("window.innerWidth")
    assert errors == []


def test_no_settings_in_ui(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    page.click("#tab-all")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    text = page.inner_text("body")
    for word in ("API key", "Auto-Watch", "Ρυθμίσεις", "SWITCH_", "μοντέλ", "κλειδ", "AI status"):
        assert word not in text
    assert errors == []


def test_catalog_progress_screen(data_dir, env_file, monkeypatch, open_page):
    db.init_db()
    monkeypatch.setitem(state.RUNTIME_STATE, "catalog_running", True)
    monkeypatch.setitem(state.RUNTIME_STATE, "progress_completed", 5)
    monkeypatch.setitem(state.RUNTIME_STATE, "progress_total", 196)
    page, errors = open_page()
    page.wait_for_selector("text=Κατεβαίνει ο κατάλογος")
    page.wait_for_selector("text=5/196")
    assert errors == []


def _sql(sql, *args):
    conn = db.get_db_connection()
    conn.execute(sql, args)
    conn.commit()
    conn.close()


def test_wanted_game_with_only_used_listing_renders(small_db, open_page):
    _sql("DELETE FROM store_listings WHERE condition_type = 'New'")
    _sql("UPDATE user_collection SET target_price = 100 WHERE game_id = 1")
    page, errors = open_page()
    page.click("#tab-wanted")
    page.wait_for_selector("#list li")
    assert "κάτω από στόχο" in page.inner_text("#list li")
    assert errors == []


def test_hostile_title_and_url_are_inert(small_db, open_page):
    _sql("UPDATE games SET title = '<img src=x onerror=window.pwned=1>' WHERE id = 2")
    _sql("UPDATE store_listings SET listing_url = 'javascript:alert(1)' WHERE condition_type = 'Used'")
    page, errors = open_page()
    page.wait_for_selector("#list li")
    assert "<img src=x" in page.inner_text("#list li")
    assert page.locator("#list li b img").count() == 0
    page.click("#tab-all")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("#price-table .price-row")
    hrefs = page.eval_on_selector_all("#price-table a", "els => els.map(e => e.href)")
    assert len(hrefs) == 1 and hrefs[0].startswith("https://")
    assert errors == []


def test_check_already_running_message(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    with run_lock(wait_seconds=0):
        page.click("#check")
        page.wait_for_selector("text=Τρέχει ήδη έλεγχος")
    assert page.is_enabled("#check")
    assert errors == [] or all("409" in e for e in errors)  # the browser logs the 409 itself


def test_hash_opens_panel_and_back_closes_it(small_db, open_page):
    page, errors = open_page(path="/#game-1")
    page.wait_for_selector("[role=dialog]")
    assert page.inner_text("#p-title") == "Zelda Test"
    page.keyboard.press("Escape")
    assert not page.locator("[role=dialog]").is_visible()
    assert page.evaluate("location.hash") == ""
    page.click("#tab-all")
    page.click("#list li:has-text('Game Two') .open")
    page.wait_for_function("location.hash === '#game-2'")
    page.go_back()
    page.wait_for_function("!document.querySelector('#panel') || document.querySelector('#panel').hidden")
    assert errors == []


def test_slash_focuses_search_and_chip_filters(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "search"
    page.click("#bar-below")
    assert rows(page) == 1
    assert errors == []


def test_ai_cost_shown(small_db, open_page):
    page, errors = open_page()
    page.click("#tab-all")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    assert "—" in page.inner_text("#p-ai-cost")
    page.close()
    _sql("INSERT INTO ai_usage (run_id, game_id, store_id, model, input_tokens, output_tokens, cost_usd) VALUES (1, 1, 1, 'm', 1, 1, 0.0012)")
    _sql("INSERT INTO app_meta (key, value) VALUES ('last_prices_run_id', '1')")
    page, errors = open_page()
    page.wait_for_selector("#bar-ai b")
    assert "$" in page.inner_text("#bar-ai")
    page.click("#tab-all")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    assert "$" in page.inner_text("#p-ai-cost")
    assert errors == []
