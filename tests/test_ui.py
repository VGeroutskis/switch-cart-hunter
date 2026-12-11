import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from switch_cart_hunter import db, state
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
    assert rows(page) == 2
    page.click("#tab-wanted")
    assert rows(page) == 1
    page.click("#tab-all")
    assert rows(page) == 2
    assert errors == []


def test_search_filters(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    page.fill("#search", "zelda")
    assert rows(page) == 1
    assert errors == []


def test_panel_with_history(small_db, open_page):
    page, errors = open_page()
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


def test_mobile_panel_fullscreen(small_db, open_page):
    page, errors = open_page({"width": 390, "height": 844})
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    assert page.locator("[role=dialog]").bounding_box()["width"] >= 380
    assert errors == []


def test_no_settings_in_ui(small_db, open_page):
    page, errors = open_page()
    page.wait_for_selector("#list li")
    page.click("#list li:has-text('Zelda Test') .open")
    page.wait_for_selector("[role=dialog]")
    text = page.inner_text("body")
    for word in ("AI", "API key", "Auto-Watch", "Ρυθμίσεις"):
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
