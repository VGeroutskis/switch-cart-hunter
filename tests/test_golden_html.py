from datetime import datetime, timezone
from pathlib import Path

import pytest

GOLDEN = Path(__file__).parent / "fixtures" / "golden_before.html.local"


def test_render_matches_golden(tmp_db, monkeypatch):
    if not GOLDEN.exists():
        pytest.skip("golden_before.html.local missing")
    import switch_watch.state
    from switch_watch.web.queries import fetch_all_stores, fetch_games_with_stores
    from switch_watch.web.render import render_html

    monkeypatch.setattr(switch_watch.state, "utc_now", lambda: datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc))
    assert render_html(fetch_games_with_stores(), fetch_all_stores()) == GOLDEN.read_text()
