"""Regenerate offline fixtures from recon pages (tests/fixtures/raw, gitignored) and the evidence DB.

Usage: python tests/make_fixtures.py <copy-of-nswitchex_normalized.db>
"""
import gzip
import json
import sqlite3
import sys
from pathlib import Path

from bs4 import BeautifulSoup

FIX = Path(__file__).parent / "fixtures"
RAW = FIX / "raw"
STORES = ("Skroutz", "Amazon.de", "Vendora", "Vinted", "Insomnia")
EXPECTED_PRICE = {2: 76.46, 9: 49.99, 14: 150.00, 24: 150.00, 25: 55.00, 26: 60.00, 29: 60.00, 37: 99.00}

# Quote not present in the stored detail_text, so the quote check correctly rejects them:
# 2 = Amazon DOM-evidence quote ("[class*='price']: ..."), 25 = Skroutz "55,00 €" cut off by the 5200-char text.
DROP_IDS = {2, 25}


def strip(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["script", "style", "svg", "noscript"]):
        if tag.name == "script" and tag.get("type") == "application/ld+json":
            continue
        tag.decompose()
    return str(soup)


def main(db_copy: str) -> None:
    for store in STORES:
        for kind, raw_name in (("search", f"{store}.html"), ("detail", f"{store}_detail.html")):
            html = strip((RAW / raw_name).read_text(encoding="utf-8", errors="replace"))
            out = FIX / f"{store}_{kind}.html.gz"
            out.write_bytes(gzip.compress(html.encode("utf-8"), mtime=0))
            print(out.name, out.stat().st_size)
    conn = sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, store_name, game_title, listing_title, detail_text, price_evidence "
        "FROM ai_listing_evidence WHERE decision='accept' ORDER BY id"
    ).fetchall()
    data = [{**dict(r), "expected_price": EXPECTED_PRICE.get(r["id"])} for r in rows if r["id"] not in DROP_IDS]
    (FIX / "evidence.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("evidence rows", len(data))


if __name__ == "__main__":
    main(sys.argv[1])
