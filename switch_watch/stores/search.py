import json
import re
import threading
import time
from urllib.parse import quote_plus, urljoin, urlparse

from switch_watch.config import AI_DISCOVERY_CONTEXT_CHARS, AI_DISCOVERY_MAX_LINKS, AI_DISCOVERY_VISIBLE_TEXT_CHARS, AI_MAX_DETAIL_ANALYSES_PER_STORE, LISTING_BODY_TIMEOUT_MS, MAX_BODY_CHECKS_PER_STORE, MAX_LISTING_TITLE_LEN, STORE_SEARCH_TIMEOUT_MS
from switch_watch.ai import listing
from switch_watch.ai import models
from switch_watch.ai import providers
from switch_watch import db
from switch_watch import state
from switch_watch import text

def generate_search_queries(game_title: str, store_name: str) -> list[str]:
    """Search intent is planned by the AI agent for the specific marketplace."""
    if not providers.ai_is_enabled():
        raise RuntimeError("Το AI search agent είναι υποχρεωτικό. Ενεργοποίησε το AI και ρύθμισε API key για έναν provider.")
    queries = listing.generate_ai_search_queries(game_title, store_name)
    if not queries:
        raise RuntimeError(f"Ο AI search agent δεν επέστρεψε queries για: {game_title}")
    return queries[:2]













def _goto_resilient(page, url: str, timeout_ms: int, store_name: str, purpose: str) -> bool:
    """Retry transient navigation failures; never attempts to defeat access controls."""
    last_error = None
    for attempt in range(1, 4):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            return True
        except Exception as exc:
            last_error = exc
            print(
                f"  [Parser:{store_name}] Navigation attempt {attempt}/3 failed "
                f"({purpose}): {type(exc).__name__}: {exc}"
            )
            # ERR_CONNECTION_CLOSED is a host/network-level failure. Repeating
            # every search phrase only wastes several minutes without changing
            # the request. Stop this navigation and let the store-level
            # circuit breaker skip the remaining variants.
            if "ERR_CONNECTION_CLOSED" in str(exc):
                print(
                    f"  [Parser:{store_name}] Connection closed by remote host/network; "
                    "stopping retries for this navigation."
                )
                return False
            if attempt < 3:
                try:
                    page.wait_for_timeout(700 * attempt)
                except Exception:
                    time.sleep(0.7 * attempt)

    # Last, conservative fallback: commit confirms that navigation began.
    # We still wait briefly for DOM content and do not bypass CAPTCHA/login walls.
    try:
        page.goto(url, wait_until="commit", timeout=timeout_ms)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=min(timeout_ms, 7000))
        except Exception:
            pass
        return True
    except Exception as exc:
        last_error = exc

    print(
        f"  [Parser:{store_name}] Navigation abandoned ({purpose}): "
        f"{type(last_error).__name__ if last_error else 'Error'}: {last_error}"
    )
    return False


def is_valid_listing_body(page, listing_url: str, store_name: str, game_title: str | None = None) -> bool:
    """Load a detail page. Semantic validation is exclusively performed by the AI agent."""
    try:
        if not _goto_resilient(page, listing_url, LISTING_BODY_TIMEOUT_MS, store_name, "listing detail"):
            return None
        try:
            page.wait_for_load_state("networkidle", timeout=1400)
        except Exception:
            pass
        dismiss_cookies(page)
        detail_html = page.content()
        soup = models.BeautifulSoup(detail_html, "html.parser")
        text_value = text.normalize_text((soup.body or soup).get_text(" ", strip=True))
        if not text_value:
            print(f"  [Parser:{store_name}] Empty detail page: {listing_url}")
            return None
        access_markers = (
            "captcha", "verify you are human", "checking your browser", "access denied",
            "unusual traffic", "temporarily blocked", "login to continue",
            "log in to continue", "enable javascript and cookies to continue",
            "your ip address has been blocked", "ip address has been blocked",
        )
        if any(marker in text_value for marker in access_markers):
            print(f"  [Parser:{store_name}] Detail access wall / challenge: {listing_url}")
            return None
        return True
    except Exception as exc:
        print(f"  [Parser:{store_name}] Αδυναμία φόρτωσης αγγελίας {listing_url}: {type(exc).__name__}: {exc}")
        return None


def dismiss_cookies(page):
    for label in ["Alles akzeptieren", "Akzeptieren", "Αποδοχή", "Συμφωνώ", "Accept all", "Accept"]:
        try:
            btn = page.get_by_text(label, exact=False).first
            if btn.is_visible(timeout=350):
                btn.click()
                time.sleep(0.15)
                break
        except Exception:
            pass










SITE_CARD_SELECTORS = {
    "Skroutz": (
        "[data-testid*='product']", "[data-testid*='sku']",
        "article[class*='sku']", "article[class*='product']",
        "[class*='sku-card']", "[class*='product-card']", "article"
    ),
    "BestPrice": (
        "[data-testid*='product']", "[class*='product-item']",
        "[class*='product-box']", "[class*='item-card']",
        "[class*='product']", "article"
    ),
    "Vendora": (
        "[data-testid*='item']", "[data-testid*='listing']",
        "article", "[class*='item-card']", "[class*='listing']"
    ),
    "Insomnia": (
        "a[href*='/classifieds/item/']", ".ipsDataItem",
        "[data-role='searchResult']", "article[class*='classified']",
        "[class*='classified']", "article"
    ),
    "Vinted": (
        "[data-testid^='product-item-id-']",
        "[data-testid='grid-item']",
        ".feed-grid__item", "article"
    ),
    "Facebook Marketplace": (
        "div[role='article']", "[data-testid*='marketplace']"
    ),
    "Car.gr": (
        "a[href*='/xyma/view/']", "[data-testid*='listing']",
        "[class*='listing-item']", "[class*='classified-item']",
        "article[class*='listing']", "[class*='listing']", "article",
        "[class*='offer']", "[class*='result']"
    ),
    "Xe.gr": (
        "[data-testid*='result']", "[class*='search-result']",
        "[class*='result-item']", "article[class*='result']",
        "[class*='result']", "article"
    ),
}











def _ai_discover_candidates(soup: models.BeautifulSoup, target_url: str, store_name: str, game_title: str) -> list[dict]:
    """Let the LLM interpret the complete rendered search page and extract listing candidates."""
    if not providers.ai_is_enabled():
        raise RuntimeError("AI-only parsing is enabled; configure an API key for at least one model in the provider chain.")

    # This is transport serialization, not semantic parsing: the model decides which
    # anchors are listings and which nearby text represents each title/price.
    with providers._AI_DISCOVERY_PAGE_LOCK:
        providers._AI_DISCOVERY_NEXT_PAGES.pop((threading.get_ident(), target_url), None)
    links = []
    seen_hrefs = set()
    for anchor in soup.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        absolute = urljoin(target_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        if absolute in seen_hrefs:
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
            "anchor_text": re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))[:AI_DISCOVERY_CONTEXT_CHARS],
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
    source_urls = set()
    for item in links:
        u = urlparse(item["url"])
        source_urls.add(u._replace(query="", fragment="").geturl().rstrip("/"))
    source_text = visible_text + " " + " ".join(x["nearby_context"] for x in links)
    next_pages = []
    for raw_next in result.next_page_urls:
        absolute_next = urljoin(target_url, (raw_next or "").strip())
        parsed_next = urlparse(absolute_next)
        canonical_next = parsed_next._replace(query="", fragment="").geturl().rstrip("/")
        if canonical_next in source_urls and parsed_next.netloc.lower() == urlparse(target_url).netloc.lower():
            if canonical_next not in next_pages:
                next_pages.append(canonical_next)
    with providers._AI_DISCOVERY_PAGE_LOCK:
        providers._AI_DISCOVERY_NEXT_PAGES[(threading.get_ident(), target_url)] = next_pages[:4]
    candidates = []
    seen = set()
    for item in result.candidates:
        raw_url = (item.url or "").strip()
        # Some Amazon rendered pages expose selector-like href values (e.g.
        # "/.s-asin a:has(h2)") rather than product URLs. They are not listings.
        if (
            not raw_url
            or re.search(r"\s", raw_url)
            or ":has(" in raw_url.lower()
            or "a:has(" in raw_url.lower()
            or "/.s-asin" in raw_url.lower()
        ):
            print(f"  [AI:{store_name}:Discovery] Rejected malformed listing URL: {raw_url[:180]}")
            continue
        absolute = urljoin(target_url, raw_url)
        parsed = urlparse(absolute)
        canonical = parsed._replace(query="", fragment="").geturl().rstrip("/")
        if canonical not in source_urls or parsed.netloc.lower() != urlparse(target_url).netloc.lower():
            print(f"  [AI:{store_name}:Discovery] Ignored URL not present in page inventory: {raw_url[:180]}")
            continue
        if canonical in seen:
            continue
        title = re.sub(r"\s+", " ", (item.title or "")).strip()[:MAX_LISTING_TITLE_LEN]
        if not title:
            continue
        price = None
        quote = (item.price_evidence or "").strip()
        if item.price_eur is not None and quote:
            normalized_source = text.normalize_text(source_text)
            if text.normalize_text(quote) in normalized_source:
                try:
                    numeric = float(item.price_eur)
                    if 0 < numeric <= 10000:
                        price = round(numeric, 2)
                except (TypeError, ValueError):
                    price = None
        seen.add(canonical)
        candidates.append({
            "title": title,
            "price": price,
            "price_evidence": quote if price is not None else None,
            "url": canonical,
            "discovery_confidence": float(item.confidence),
            "discovery_context": item.context[:500],
        })
    print(f"  [AI:{store_name}:Discovery] candidates={len(candidates)} | {result.page_assessment[:240]}")
    for candidate in candidates:
        price_label = f"{candidate['price']:.2f} EUR" if candidate["price"] is not None else "DETAIL_PRICE_REQUIRED"
        print(f"  [AI:{store_name}:Discovery] {candidate['title']!r} | {price_label} | {candidate['url']}")
    return candidates



def _consume_ai_next_pages(page_url: str) -> list[str]:
    with providers._AI_DISCOVERY_PAGE_LOCK:
        return providers._AI_DISCOVERY_NEXT_PAGES.pop((threading.get_ident(), page_url), [])

def _parse_cards(
    soup: models.BeautifulSoup,
    target_url: str,
    store_name: str,
    game_title: str,
    card_selectors: tuple[str, ...] | None = None,
) -> list[dict]:
    """All marketplace result interpretation is delegated to the discovery agent."""
    return _ai_discover_candidates(soup, target_url, store_name, game_title)


def parse_amazon_de(soup: models.BeautifulSoup, game_title: str, target_url: str = "https://www.amazon.de/") -> list[dict]:
    return _ai_discover_candidates(soup, target_url, "Amazon.de", game_title)


def parse_ebay_de(soup: models.BeautifulSoup, game_title: str, target_url: str = "https://www.ebay.de/") -> list[dict]:
    return _ai_discover_candidates(soup, target_url, "eBay.de", game_title)


def parse_generic_marketplace(
    soup: models.BeautifulSoup,
    target_url: str,
    store_name: str,
    game_title: str
) -> list[dict]:
    """Compatibility wrapper; dispatches to site-specific card selectors."""
    return _parse_cards(soup, target_url, store_name, game_title)


def parse_skroutz(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Skroutz", game_title)


def parse_bestprice(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "BestPrice", game_title)


def parse_vendora(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Vendora", game_title)


def parse_insomnia(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Insomnia", game_title)


def parse_vinted(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Vinted", game_title)


def parse_facebook_marketplace(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Facebook Marketplace", game_title)


def parse_car_gr(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Car.gr", game_title)


def parse_xe_gr(soup, target_url, game_title):
    return _parse_cards(soup, target_url, "Xe.gr", game_title)


SITE_PARSERS = {
    "Skroutz": parse_skroutz,
    "BestPrice": parse_bestprice,
    "Amazon.de": lambda soup, url, title: parse_amazon_de(soup, title, url),
    "Vendora": parse_vendora,
    "Insomnia": parse_insomnia,
    "Vinted": parse_vinted,
    "Facebook Marketplace": parse_facebook_marketplace,
    "Car.gr": parse_car_gr,
    "Xe.gr": parse_xe_gr,
    "eBay.de": lambda soup, url, title: parse_ebay_de(soup, title, url),
}


def _submit_category_search(page, store_name: str, game_title: str) -> bool:
    """Submit the visible search field inside the site's selected category."""
    selectors = {
        "Insomnia": (
            'input[placeholder*="Αναζήτηση σε Nintendo Games"]',
            'input[aria-label*="Αναζήτηση σε Nintendo Games"]',
            'input[name="q"][placeholder*="Nintendo"]',
        ),
        "Car.gr": (
            'input[placeholder*="Τι ψάχνεις"]',
            'input[name="q"][placeholder*="ψάχνεις"]',
            'input[name="search"][placeholder*="ψάχνεις"]',
        ),
    }.get(store_name, ())
    for selector in selectors:
        try:
            field = page.locator(selector).first
            if field.count() and field.is_visible(timeout=500):
                field.fill(game_title)
                field.press("Enter")
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=8000)
                except Exception:
                    pass
                try:
                    page.wait_for_timeout(700)
                except Exception:
                    pass
                print(f"  [Parser:{store_name}] Submitted category search via {selector!r}")
                return True
        except Exception:
            continue
    return False


def _wait_for_search_results(page, store_name: str):
    """Wait once for any known result-card shape, then briefly for late JS content."""
    selectors = SITE_CARD_SELECTORS.get(store_name, ())
    if selectors:
        try:
            combined = ", ".join(selectors)
            page.locator(combined).first.wait_for(state="attached", timeout=900)
            return
        except Exception:
            pass
    try:
        page.wait_for_load_state("networkidle", timeout=1200)
    except Exception:
        pass


def search_store(page, store_name: str, condition_type: str, game_title: str) -> tuple[dict | None, str]:
    with state._RUN_BLOCKED_STORES_LOCK:
        if store_name in state._RUN_BLOCKED_STORES:
            print(f"  [Parser:{store_name}] Run-level circuit breaker: προηγούμενο access wall/IP block· παραλείπεται η επανάληψη.")
            return None, "error"
    if not providers.ai_is_enabled():
        print(f"  [AI:{store_name}] Agent-only mode is active; enable AI and configure GROQ_API_KEY.")
        return None, "error"
    try:
        queries = generate_search_queries(game_title, store_name)
    except Exception as exc:
        print(f"  [AI:{store_name}:Search] Agent could not plan search: {type(exc).__name__}: {exc}")
        return None, "error"
    # Marketplace-specific navigation endpoints are transport details only.
    # Query wording and relevance are chosen by the AI search planner.
    if store_name == "Insomnia":
        # Browse the Nintendo Games category once; AI discovery interprets the listing cards
        # and nearby title/price text instead of relying on the username anchor.
        queries = queries[:1]
    all_candidates = []
    had_error = False

    search_urls = {
        "Skroutz": "https://www.skroutz.gr/search?keyphrase={query}",
        "BestPrice": "https://www.bestprice.gr/search?q={query}",
        "Amazon.de": "https://www.amazon.de/s?k={query}&i=videogames",
        "Vendora": "https://vendora.gr/items?q={query}",
        "Insomnia": "https://www.insomnia.gr/classifieds/category/96-nintendo-games/",
        "Vinted": "https://www.vinted.gr/catalog?search_text={query}",
        "Facebook Marketplace": "https://www.facebook.com/marketplace/category/search/?query={query}",
        "Car.gr": "https://www.car.gr/xyma/5855/nintendo-switch-games.html?category=5855&lang=el&offertype=%CE%A0%CF%89%CE%BB%CE%B5%CE%AF%CF%84%CE%B1%CE%B9",
        "Xe.gr": "https://www.xe.gr/search?System.item_type=re_classifieds&Transaction.keyword={query}",
        "eBay.de": "https://www.ebay.de/sch/i.html?_nkw={query}&LH_PrefLoc=3",
    }

    url_template = search_urls.get(store_name)
    parser = SITE_PARSERS.get(store_name)
    if not url_template or not parser:
        print(f"  [Parser:{store_name}] Δεν υπάρχει ρυθμισμένος parser/search URL.")
        return None, "error"

    for query in queries:
        target_url = url_template.format(query=quote_plus(query))
        try:
            if not _goto_resilient(
                page, target_url, STORE_SEARCH_TIMEOUT_MS, store_name, "search"
            ):
                had_error = True
                if store_name == "BestPrice":
                    print(
                        "  [Parser:BestPrice] Skipping remaining query variants "
                        "after repeated host connection failure."
                    )
                    break
                continue
            _wait_for_search_results(page, store_name)
            dismiss_cookies(page)

            if store_name == "Car.gr":
                # Detect an explicit IP block before interacting with the page.
                # This is recorded as an access error; no bypass is attempted.
                initial_soup = models.BeautifulSoup(page.content(), "html.parser")
                initial_text = text.normalize_text(
                    (initial_soup.body or initial_soup).get_text(" ", strip=True)
                )
                if (
                    "διευθυνση ip σου εχει αποκλειστει" in initial_text
                    or "η προσβαση σου εχει περιοριστει" in initial_text
                    or "ip address has been blocked" in initial_text
                    or "your ip address has been blocked" in initial_text
                ):
                    had_error = True
                    with state._RUN_BLOCKED_STORES_LOCK:
                        state._RUN_BLOCKED_STORES.add(store_name)
                    print(
                        "  [Parser:Car.gr] IP blocked by the marketplace; "
                        "check VPN/proxy or contact Car.gr. Δεν γίνεται παράκαμψη."
                    )
                    continue
                submitted = _submit_category_search(page, store_name, query)
                if not submitted:
                    print(f"  [Parser:Car.gr] Category search field not found; using category listing page.")
                _wait_for_search_results(page, store_name)
            elif store_name == "Insomnia":
                # Let the agent's query drive the site's own search form. The AI
                # interprets the returned global/category results and rejects other platforms.
                submitted = _submit_category_search(page, store_name, query)
                if not submitted:
                    print("  [Parser:Insomnia] Search form unavailable; AI will inspect the Nintendo Games category page.")

            # A small scroll can trigger lazy-loaded cards, without an
            # unbounded auto_scroll loop on infinite-scroll marketplaces.
            try:
                page.evaluate("window.scrollTo(0, Math.min(document.body.scrollHeight, 1200))")
                page.wait_for_timeout(180)
            except Exception:
                pass

            page_html = page.content()
            soup = models.BeautifulSoup(page_html, "html.parser")
            page_text = text.normalize_text((soup.body or soup).get_text(" ", strip=True))
            blocked_markers = (
                "captcha", "verify you are human", "checking your browser",
                "access denied", "unusual traffic", "robot or human",
                "login to continue", "log in to continue", "temporarily blocked",
                "something went wrong", "enable javascript and cookies to continue",
                "log in to see more", "you must log in",
                "συνδεθείτε για να δείτε", "συνδεθείτε για συνέχεια",
                "διευθυνση ip σου εχει αποκλειστει",
                "η προσβαση σου εχει περιοριστει",
                "ip address has been blocked",
                "your ip address has been blocked",
            )
            if any(marker in page_text for marker in blocked_markers):
                had_error = True
                with state._RUN_BLOCKED_STORES_LOCK:
                    state._RUN_BLOCKED_STORES.add(store_name)
                if store_name == "Car.gr" and (
                    "διευθυνση ip σου εχει αποκλειστει" in page_text
                    or "ip address has been blocked" in page_text
                ):
                    print(
                        "  [Parser:Car.gr] IP blocked by the marketplace; "
                        "check VPN/proxy or contact Car.gr. Δεν γίνεται παράκαμψη."
                    )
                else:
                    print(f"  [Parser:{store_name}] Access wall / challenge detected for {query!r}; δεν καταγράφεται ως μηδενικό αποτέλεσμα.")
                # A challenge is host/session-wide, not query-specific. Stop
                # hammering the same site with equivalent searches.
                break

            found = parser(soup, target_url, game_title)
            if found:
                all_candidates.extend(found)
            elif store_name in {"Car.gr", "Insomnia"}:
                try:
                    diagnostic_title = page.title()
                except Exception:
                    diagnostic_title = ""
                listing_links = soup.select('a[href*="/classifieds/item/"], a[href*="/xyma/view/"]')
                body_excerpt = re.sub(r"\\s+", " ", (soup.body or soup).get_text(" ", strip=True))[:260]
                print(
                    f"  [Parser:{store_name}] No candidates after category search; "
                    f"url={page.url!r}, title={diagnostic_title!r}, "
                    f"listing_links={len(listing_links)}, excerpt={body_excerpt!r}"
                )

            # Pagination decisions are made by the discovery agent from the page's
            # actual link inventory; no site-specific page-number regex is used.
            next_pages = _consume_ai_next_pages(target_url)
            visited_pages = {target_url.rstrip("/")}
            for page_url in next_pages[:3]:
                canonical_page = page_url.rstrip("/")
                if canonical_page in visited_pages:
                    continue
                visited_pages.add(canonical_page)
                try:
                    if not _goto_resilient(page, page_url, STORE_SEARCH_TIMEOUT_MS, store_name, "AI-selected pagination"):
                        had_error = True
                        continue
                    _wait_for_search_results(page, store_name)
                    page_soup = models.BeautifulSoup(page.content(), "html.parser")
                    page_text = text.normalize_text((page_soup.body or page_soup).get_text(" ", strip=True))
                    if any(marker in page_text for marker in blocked_markers):
                        had_error = True
                        print(f"  [Parser:{store_name}] Access wall on AI-selected page: {page_url}")
                        continue
                    page_found = parser(page_soup, page_url, game_title)
                    if page_found:
                        all_candidates.extend(page_found)
                except Exception as exc:
                    had_error = True
                    print(f"  [Parser:{store_name}] AI-selected pagination failed: {type(exc).__name__}: {exc}")
        except Exception as exc:
            had_error = True
            print(f"  [Parser:{store_name}] Search failed for {query!r}: {type(exc).__name__}: {exc}")
            continue

    if not all_candidates:
        return None, ("error" if had_error else "not_found")

    # Deduplicate URLs and retain the cheapest occurrence for each listing.
    by_url = {}
    for candidate in all_candidates:
        if candidate["url"] not in by_url:
            by_url[candidate["url"]] = candidate

    sorted_candidates = list(by_url.values())  # Preserve the discovery agent's relevance order.

    requires_detail_check = providers.ai_is_enabled() or (
        condition_type == "Used" or store_name == "Amazon.de" or store_name in db.GENERAL_MARKETPLACES
    )
    if requires_detail_check:
        detail_had_error = False
        detail_limit = max(MAX_BODY_CHECKS_PER_STORE, 20) if store_name == "Vendora" else MAX_BODY_CHECKS_PER_STORE
        if providers.ai_is_enabled():
            detail_limit = min(detail_limit, AI_MAX_DETAIL_ANALYSES_PER_STORE)
        for candidate in sorted_candidates[:detail_limit]:
            print(
                f"  [Parser:{store_name}] DETAIL_CHECK_START | "
                f"title={candidate['title'][:120]!r} | "
                f"card_price={(f"{candidate['price']:.2f} EUR" if candidate.get('price') is not None else 'not extracted by agent')} | url={candidate['url']}"
            )
            verified = is_valid_listing_body(page, candidate["url"], store_name, game_title)
            if verified is True:
                if providers.ai_is_enabled():
                    ai_ok, ai_price, ai_result = listing.analyze_listing_with_ai(game_title, store_name, candidate, page)
                    if ai_ok is not True:
                        detail_had_error = ai_ok is None
                        print(f"  [AI:{store_name}] Listing not accepted by AI verification: {candidate['url']}")
                        continue
                    if ai_price is not None:
                        candidate["price"] = ai_price
                    if candidate.get("price") is None:
                        print(f"  [AI:{store_name}] REVIEW: no verified asking price on detail page; not saving {candidate['url']}")
                        continue
                print(
                    f"  [Parser:{store_name}] DETAIL_CHECK_ACCEPT | "
                    f"price={candidate['price']:.2f} EUR | url={candidate['url']}"
                )
                return candidate, "found"
            if verified is None:
                detail_had_error = True
                verdict = "ERROR_OR_ACCESS_WALL"
            else:
                verdict = "REJECTED_BY_DETAIL_VALIDATION"
            print(
                f"  [Parser:{store_name}] DETAIL_CHECK_{verdict} | "
                f"price={candidate['price']:.2f} EUR | url={candidate['url']}"
            )
        return None, ("error" if detail_had_error else "not_found")

    return sorted_candidates[0], "found"
