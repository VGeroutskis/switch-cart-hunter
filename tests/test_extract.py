import gzip
import re
from pathlib import Path

from switch_watch.stores.extract import (
    PriceFinding, build_queries, detail_price, extract_candidates, relevance,
)
from switch_watch.stores.specs import STORE_SPECS

FIX = Path(__file__).parent / "fixtures"
GAME = "The Legend of Zelda: Echoes of Wisdom"
BASE = {
    "Skroutz": "https://www.skroutz.gr", "Amazon.de": "https://www.amazon.de",
    "Vendora": "https://vendora.gr", "Vinted": "https://www.vinted.gr",
    "Insomnia": "https://www.insomnia.gr",
}


def load(store, kind):
    return gzip.open(FIX / f"{store}_{kind}.html.gz", "rt", encoding="utf-8").read()


def cands(store):
    return extract_candidates(load(store, "search"), BASE[store], STORE_SPECS[store], GAME)


def test_skroutz_candidates():
    c = cands("Skroutz")
    assert c
    assert c[0].url == "https://www.skroutz.gr/s/54530977/The-Legend-of-Zelda-Echoes-of-Wisdom-Switch-Game.html"
    assert not any("?" in x.url or "#" in x.url for x in c)
    assert len({x.url for x in c}) == len(c)


def test_amazon_candidates():
    c = cands("Amazon.de")
    assert c and all(re.fullmatch(r"https://www\.amazon\.de/dp/[A-Z0-9]{10}", x.url) for x in c)
    assert any(x.url.endswith("B0D7J3PC7H") for x in c)


def test_vinted_candidates():
    c = cands("Vinted")
    assert c
    for x in c:
        assert re.search(STORE_SPECS["Vinted"].listing_url_re, x.url.removeprefix(BASE["Vinted"]))
        assert relevance(GAME, x.title) >= 0.6


def test_insomnia_candidates():
    c = cands("Insomnia")
    for x in c:
        assert re.search(STORE_SPECS["Insomnia"].listing_url_re, x.url.removeprefix(BASE["Insomnia"]))
        assert relevance(GAME, x.title) >= 0.6


def test_irrelevant_candidates_filtered():
    assert not any("ocarina" in x.title.lower() for x in cands("Vendora"))
    urls = [x.url for x in cands("Insomnia")]
    assert not any("ocarina-of-time" in u or "skyward-sword" in u for u in urls)


def test_sorted_by_card_price():
    for store in BASE:
        prices = [x.price for x in cands(store)]
        known = [p for p in prices if p is not None]
        assert known == sorted(known)
        assert prices == known + [None] * (len(prices) - len(known))


def test_detail_price_per_store():
    assert detail_price(load("Skroutz", "detail"), STORE_SPECS["Skroutz"]) == PriceFinding(55.0, "jsonld")
    assert detail_price(load("Vendora", "detail"), STORE_SPECS["Vendora"]).price == 35.0
    assert detail_price(load("Insomnia", "detail"), STORE_SPECS["Insomnia"]).price == 75.0
    assert detail_price(load("Amazon.de", "detail"), STORE_SPECS["Amazon.de"]) == PriceFinding(54.18, "selector")


def test_detail_price_vinted_ron_ignored():
    assert detail_price(load("Vinted", "detail"), STORE_SPECS["Vinted"]) is None


def test_build_queries_cleans_symbols():
    v = STORE_SPECS["Vinted"]
    assert build_queries(GAME, v) == ["The Legend of Zelda Echoes of Wisdom switch", "Echoes of Wisdom switch"]
    assert build_queries("Pokémon™ Legends: Z-A", v) == ["Pokémon Legends Z A switch"]
    assert build_queries("Super Mario Bros. Wonder", STORE_SPECS["Skroutz"]) == ["Super Mario Bros. Wonder"]


def test_relevance_accents():
    assert relevance("Pokémon Legends: Z-A", "POKEMON LEGENDS Z-A Nintendo Switch") == 1.0
    assert relevance(GAME, "Zelda Breath of the Wild") < 0.6
