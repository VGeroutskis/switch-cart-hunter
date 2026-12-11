import json
import re
import threading
from urllib.parse import urljoin, urlparse

from switch_cart_hunter.ai import models
from switch_cart_hunter.ai import providers
from switch_cart_hunter.config import AI_DISCOVERY_CONTEXT_CHARS, AI_DISCOVERY_MAX_LINKS, AI_DISCOVERY_VISIBLE_TEXT_CHARS, MAX_LISTING_TITLE_LEN
from switch_cart_hunter.stores.extract import MIN_RELEVANCE, Candidate, relevance, title_tokens
from switch_cart_hunter import text


def consume_next_pages(page_url: str) -> list[str]:
    with providers._AI_DISCOVERY_PAGE_LOCK:
        return providers._AI_DISCOVERY_NEXT_PAGES.pop((threading.get_ident(), page_url), [])


def ai_discover_candidates(html: str, target_url: str, store_name: str, game_title: str) -> list[Candidate]:
    """Fallback for stores without a known listing URL pattern: the LLM picks listings from a filtered link inventory."""
    if not providers.ai_is_enabled():
        raise RuntimeError("AI-only parsing is enabled; configure an API key for at least one model in the provider chain.")
    soup = models.BeautifulSoup(html, "html.parser")
    with providers._AI_DISCOVERY_PAGE_LOCK:
        providers._AI_DISCOVERY_NEXT_PAGES.pop((threading.get_ident(), target_url), None)

    tokens = title_tokens(game_title)
    links = []
    seen_hrefs = set()
    for anchor in soup.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        absolute = urljoin(target_url, href)
        if urlparse(absolute).scheme not in {"http", "https"} or absolute in seen_hrefs:
            continue
        anchor_text = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        haystack = text.normalize_text(anchor_text + " " + absolute)
        if not any(t in haystack for t in tokens):
            continue
        seen_hrefs.add(absolute)
        local_context = ""
        node = anchor
        for _ in range(3):
            if node is None:
                break
            local_context = " ".join(node.stripped_strings)
            if len(local_context) >= 80:
                break
            node = node.parent
        links.append({
            "url": absolute[:700],
            "anchor_text": anchor_text[:AI_DISCOVERY_CONTEXT_CHARS],
            "aria_label": str(anchor.get("aria-label") or "")[:AI_DISCOVERY_CONTEXT_CHARS],
            "title_attribute": str(anchor.get("title") or "")[:AI_DISCOVERY_CONTEXT_CHARS],
            "nearby_context": re.sub(r"\s+", " ", local_context)[:AI_DISCOVERY_CONTEXT_CHARS],
        })
        if len(links) >= AI_DISCOVERY_MAX_LINKS:
            break

    body = soup.body or soup
    visible_text = re.sub(r"\s+", " ", body.get_text(" ", strip=True))[:AI_DISCOVERY_VISIBLE_TEXT_CHARS]
    prompt = {
        "target_game": game_title,
        "marketplace": store_name,
        "search_page_url": target_url,
        "visible_page_text": visible_text,
        "link_inventory": links,
        "task": "Find plausible individual for-sale listings for the exact target game. Extract title, exact listing URL, asking price if explicitly visible, and the exact price quote. If the card price is absent, leave it null but still return the candidate for detail-page analysis. Do not infer price."
    }
    result = providers._run_ai_agent_sync(providers._get_ai_agent("discovery"), json.dumps(prompt, ensure_ascii=False))

    # Provenance-only checks: the agent decides semantics; code only ensures it did
    # not fabricate a URL or quote that is absent from the source page.
    host = urlparse(target_url).netloc.lower()
    source_urls = {urlparse(i["url"])._replace(query="", fragment="").geturl().rstrip("/") for i in links}
    source_text = visible_text + " " + " ".join(x["nearby_context"] for x in links)
    next_pages = []
    for raw_next in result.next_page_urls:
        parsed_next = urlparse(urljoin(target_url, (raw_next or "").strip()))
        canonical_next = parsed_next._replace(query="", fragment="").geturl().rstrip("/")
        if canonical_next in source_urls and parsed_next.netloc.lower() == host and canonical_next not in next_pages:
            next_pages.append(canonical_next)
    with providers._AI_DISCOVERY_PAGE_LOCK:
        providers._AI_DISCOVERY_NEXT_PAGES[(threading.get_ident(), target_url)] = next_pages[:4]

    candidates = []
    seen = set()
    for item in result.candidates:
        raw_url = (item.url or "").strip()
        # Some Amazon rendered pages expose selector-like href values rather than product URLs.
        if not raw_url or re.search(r"\s", raw_url) or ":has(" in raw_url.lower() or "/.s-asin" in raw_url.lower():
            print(f"  [AI:{store_name}:Discovery] Rejected malformed listing URL: {raw_url[:180]}")
            continue
        parsed = urlparse(urljoin(target_url, raw_url))
        canonical = parsed._replace(query="", fragment="").geturl().rstrip("/")
        if canonical not in source_urls or parsed.netloc.lower() != host:
            print(f"  [AI:{store_name}:Discovery] Ignored URL not present in page inventory: {raw_url[:180]}")
            continue
        title = re.sub(r"\s+", " ", (item.title or "")).strip()[:MAX_LISTING_TITLE_LEN]
        score = relevance(game_title, title)
        if canonical in seen or not title or score < MIN_RELEVANCE:
            continue
        quote = (item.price_evidence or "").strip()
        price = None
        if item.price_eur is not None and quote and text.normalize_text(quote) in text.normalize_text(source_text):
            price = round(float(item.price_eur), 2)
        seen.add(canonical)
        candidates.append(Candidate(title, canonical, price, score, quote if price is not None else None, item.context[:500]))
    candidates.sort(key=lambda c: (c.price is None, c.price or 0.0, -c.relevance))
    print(f"  [AI:{store_name}:Discovery] candidates={len(candidates)} | {result.page_assessment[:240]}")
    for c in candidates:
        print(f"  [AI:{store_name}:Discovery] {c.title!r} | {f'{c.price:.2f} EUR' if c.price is not None else 'DETAIL_PRICE_REQUIRED'} | {c.url}")
    return candidates
