import json
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from switch_cart_hunter.config import MAX_LISTING_TITLE_LEN, MAX_VALID_PRICE_EUR, MIN_VALID_PRICE_EUR
from switch_cart_hunter.stores.specs import StoreSpec
from switch_cart_hunter.text import _parse_localized_price, clean_listing_title, extract_eur_prices, normalize_text

MIN_RELEVANCE = 0.6
_STOPWORDS = frozenset("the of and a an nintendo switch edition game".split())


@dataclass
class Candidate:
    title: str
    url: str
    price: float | None
    relevance: float
    price_evidence: str | None = None
    discovery_context: str = ""


@dataclass(frozen=True)
class PriceFinding:
    price: float
    source: Literal["lowest", "jsonld", "meta", "selector"]


def _query(text: str, spec: StoreSpec) -> str:
    text = re.sub(r"[™®©]", "", text)
    text = " ".join(re.sub(r"[:–-]", " ", text).split())
    return f"{text} switch" if spec.append_platform else text


def build_queries(game_title: str, spec: StoreSpec) -> list[str]:
    queries = [_query(game_title, spec)]
    subtitle = game_title.partition(":")[2]
    if len([t for t in re.findall(r"\w+", subtitle) if len(t) >= 3]) >= 2:
        queries.append(_query(subtitle, spec))
    return queries


def title_tokens(game_title: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", normalize_text(game_title))
    return list(dict.fromkeys(t for t in tokens if (len(t) >= 2 or t.isdigit()) and t not in _STOPWORDS))


def relevance(game_title: str, listing_title: str) -> float:
    tokens = title_tokens(game_title)
    if not tokens:
        return 0.0
    have = set(re.findall(r"[a-z0-9]+", normalize_text(listing_title)))
    return sum(t in have for t in tokens) / len(tokens)


def canonical_url(url: str, spec: StoreSpec) -> str:
    parts = urlsplit(url)
    path = parts.path
    m = re.search(spec.listing_url_re, path) if spec.listing_url_re else None
    if m and not spec.listing_url_re.startswith("^"):  # unanchored pattern (Amazon /dp/ASIN): drop the slug prefix and /ref=... suffix
        path = path[m.start():m.end()]
    return f"{parts.scheme}://{parts.netloc}{path}"


def extract_candidates(html: str, base_url: str, spec: StoreSpec, game_title: str) -> list[Candidate]:
    if not spec.listing_url_re:
        return []
    soup = BeautifulSoup(html, "html.parser")
    anchors: dict[str, list] = {}
    for a in soup.find_all("a", href=True):
        full = urljoin(base_url, a["href"])
        if re.search(spec.listing_url_re, urlsplit(full).path):
            anchors.setdefault(canonical_url(full, spec), []).append(a)

    found = []
    for url, group in anchors.items():
        texts = [a.get_text(" ", strip=True) for a in group]
        title = max(texts, key=len) or next(
            (a.get("title") or a.get("aria-label") for a in group if a.get("title") or a.get("aria-label")), ""
        )
        title = clean_listing_title(title)[:MAX_LISTING_TITLE_LEN]
        score = relevance(game_title, title)
        if score < MIN_RELEVANCE:
            continue
        found.append(Candidate(title, url, _card_price(group[0], url, spec, base_url), score))
    return sorted(found, key=lambda c: (c.price is None, c.price or 0.0, -c.relevance))


def _card_price(anchor, url: str, spec: StoreSpec, base_url: str) -> float | None:
    """First € price in the largest ancestor (<= 6 levels) that holds only this listing's links."""
    card = anchor
    for parent in list(anchor.parents)[:6]:
        urls = {
            canonical_url(urljoin(base_url, a["href"]), spec)
            for a in parent.find_all("a", href=True)
            if re.search(spec.listing_url_re, urlsplit(urljoin(base_url, a["href"])).path)
        }
        if urls != {url}:
            break
        card = parent
    prices = extract_eur_prices(card.get_text(" ", strip=True))
    return prices[0] if prices else None


def _offer_prices(node):
    if isinstance(node, list):
        for item in node:
            yield from _offer_prices(item)
    elif isinstance(node, dict):
        types = node.get("@type")
        types = types if isinstance(types, list) else [types]
        if "Offer" in types or "AggregateOffer" in types:
            if node.get("priceCurrency") == "EUR":
                yield node.get("lowPrice" if "AggregateOffer" in types else "price")
        for v in node.values():
            yield from _offer_prices(v)


def _in_range(raw) -> float | None:
    price = _parse_localized_price(str(raw)) if raw is not None else None
    return price if price is not None and MIN_VALID_PRICE_EUR <= price <= MAX_VALID_PRICE_EUR else None


def detail_price(html: str, spec: StoreSpec) -> PriceFinding | None:
    soup = BeautifulSoup(html, "html.parser")
    if spec.lowest_price_re and (m := re.search(spec.lowest_price_re, soup.get_text(" ", strip=True))):
        if (price := _in_range(m.group(1))) is not None:
            return PriceFinding(price, "lowest")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for raw in _offer_prices(data):
            if (price := _in_range(raw)) is not None:
                return PriceFinding(price, "jsonld")

    amount = soup.find("meta", property="product:price:amount")
    currency = soup.find("meta", property="product:price:currency")
    if amount and currency and currency.get("content") == "EUR":
        if (price := _in_range(amount.get("content"))) is not None:
            return PriceFinding(price, "meta")

    for selector in spec.price_selectors:
        for el in soup.select(selector):
            if (price := _in_range(el.get_text(strip=True))) is not None:
                return PriceFinding(price, "selector")
    return None
