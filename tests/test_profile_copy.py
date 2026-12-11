import os
import time

from switch_cart_hunter import watcher
from switch_cart_hunter.ai import models


def _files(root):
    return {os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs}


def test_copied_profile_keeps_readable_cookies(tmp_path):
    original, copy = str(tmp_path / "original"), str(tmp_path / "copy")
    cookie = {"name": "cf_clearance", "value": "abc123", "domain": ".example.com", "path": "/", "expires": time.time() + 3600}
    with models.sync_playwright() as p:
        context = p.chromium.launch_persistent_context(original, headless=True)
        context.add_cookies([cookie])
        context.close()
    os.makedirs(os.path.join(original, "Default", "Cache"), exist_ok=True)
    open(os.path.join(original, "Default", "Cache", "blob"), "wb").write(b"x" * 1024)

    watcher.copy_profile(original, copy)

    skipped = {
        f for f in _files(original)
        if any(part.endswith("Cache") for part in f.split(os.sep)[:-1]) or os.path.basename(f).startswith("Singleton")
    }
    assert os.path.join("Default", "Cache", "blob") in skipped
    # Everything else is copied, incl. "Local State" (cookie encryption key) once Chromium has written it.
    assert _files(copy) == _files(original) - skipped
    with models.sync_playwright() as p:
        context = p.chromium.launch_persistent_context(copy, headless=True)
        values = {c["name"]: c["value"] for c in context.cookies("https://example.com")}
        context.close()
    assert values.get("cf_clearance") == "abc123"


def test_copy_of_missing_profile_starts_empty(tmp_path):
    copy = str(tmp_path / "copy")
    watcher.copy_profile(str(tmp_path / "does-not-exist"), copy)
    assert os.path.isdir(copy) and os.listdir(copy) == []
