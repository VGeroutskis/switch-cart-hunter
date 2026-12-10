import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

GOLDEN = Path(__file__).parent / "fixtures" / "golden_before.html.local"
STATIC = Path(__file__).parents[1] / "switch_watch" / "web" / "static"


def test_render_matches_golden_after_inlining(tmp_db, monkeypatch):
    if not GOLDEN.exists():
        pytest.skip("golden_before.html.local missing")
    import switch_watch.state
    from switch_watch.web.queries import fetch_all_stores, fetch_games_with_stores
    from switch_watch.web.render import render_html

    monkeypatch.setattr(switch_watch.state, "utc_now", lambda: datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc))
    html = render_html(fetch_games_with_stores(), fetch_all_stores())
    stores_map = re.search(r'<script type="application/json" id="stores-map">(.*?)</script>\n', html, re.S)
    html = html.replace(stores_map.group(0), "")
    html = html.replace('<link rel="stylesheet" href="/static/app.css">', "<style>" + (STATIC / "app.css").read_text() + "</style>")
    js = (STATIC / "app.js").read_text().replace(
        "const STORES_MAP = JSON.parse(document.getElementById('stores-map').textContent);",
        "const STORES_MAP = " + stores_map.group(1) + ";",
    )
    html = html.replace('<script src="/static/app.js"></script>', "<script>" + js + "</script>")
    assert html == GOLDEN.read_text()
