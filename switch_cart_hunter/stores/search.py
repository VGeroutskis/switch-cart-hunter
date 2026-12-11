import dataclasses
import re
import time
from dataclasses import dataclass
from typing import Callable, Literal
from urllib.parse import quote_plus, urljoin, urlsplit

from switch_cart_hunter.ai import discovery
from switch_cart_hunter.ai import listing
from switch_cart_hunter.ai import models
from switch_cart_hunter.ai import providers
from switch_cart_hunter.config import LISTING_BODY_TIMEOUT_MS, MAX_DETAIL_CHECKS, STORE_SEARCH_TIMEOUT_MS
from switch_cart_hunter.stores.extract import Candidate, build_queries, detail_price, extract_candidates
from switch_cart_hunter.stores.specs import STORE_SPECS, StoreSpec
from switch_cart_hunter import state
from switch_cart_hunter import text

_IP_BLOCK_MARKERS = (
    "διευθυνση ip σου εχει αποκλειστει", "η προσβαση σου εχει περιοριστει",
    "ip address has been blocked", "your ip address has been blocked",
)
_BLOCKED_MARKERS = (
    "verify you are human", "checking your browser",
    "access denied", "unusual traffic", "robot or human",
    "login to continue", "log in to continue", "temporarily blocked",
    "something went wrong", "enable javascript and cookies to continue",
    "log in to see more", "you must log in",
    "συνδεθειτε για να δειτε", "συνδεθειτε για συνεχεια",
    "ελεγχος ασφαλειας",  # BestPrice
    "geben sie die zeichen unten ein", "enter the characters you see below",  # Amazon robot check
) + _IP_BLOCK_MARKERS
_CAPTCHA_RE = re.compile(r"(?<![a-z_])captcha\b")  # not _grecaptcha / recaptcha cookie and script names
_ERROR_TITLES = frozenset(("error page | ebay", "car.gr - σφαλμα"))


def is_access_wall(normalized_text: str) -> bool:
    return bool(_CAPTCHA_RE.search(normalized_text)) or any(m in normalized_text for m in _BLOCKED_MARKERS)


def is_error_title(title: str) -> bool:
    return text.normalize_text(title).strip() in _ERROR_TITLES


@dataclass
class Inspection:
    status: Literal["accept", "reject", "error"]
    price: float | None


def inspection_from(page_ok: bool | None, ai_ok: bool | None, ai_price: float | None, ai_result: dict | None) -> Inspection:
    """error = access wall / load failure / AI failure; an AI review without a price is a reject."""
    if page_ok is not True or (ai_ok is None and ai_result is None):
        return Inspection("error", None)
    if ai_ok is True and ai_price is not None:
        return Inspection("accept", ai_price)
    return Inspection("reject", None)


def choose_best(candidates: list[Candidate], inspect: Callable[[Candidate], Inspection], max_checks: int = MAX_DETAIL_CHECKS) -> tuple[Candidate | None, str]:
    """Cheapest accepted listing among the first `max_checks` candidates."""
    best, errored = None, False
    for c in candidates[:max_checks]:
        r = inspect(c)
        errored |= r.status == "error"
        if r.status == "accept" and r.price is not None and (best is None or r.price < best.price):
            best = dataclasses.replace(c, price=r.price)
    if best:
        return best, "found"
    return None, ("error" if errored else "not_found")


def await_auto_challenge(page, store_name: str, timeout_ms: int = 15000) -> bool:
    """Let a self-completing interstitial ("Just a moment...") finish, as a normal browser would.

    One bounded wait, no interaction: if it does not clear, the access-wall check reports `error`.
    """
    try:
        if not page.title().strip().lower().startswith("just a moment"):
            return True
        page.wait_for_function("() => !document.title.toLowerCase().startsWith('just a moment')", timeout=timeout_ms)
        return True
    except Exception:
        print(f"  [Parser:{store_name}] Browser check did not complete within {timeout_ms // 1000}s.")
        return False


def _goto_resilient(page, url: str, timeout_ms: int, store_name: str, purpose: str) -> bool:
    """Retry transient navigation failures; never attempts to defeat access controls."""
    last_error = None
    for attempt in range(1, 4):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            await_auto_challenge(page, store_name)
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
        await_auto_challenge(page, store_name)
        return True
    except Exception as exc:
        last_error = exc

    print(
        f"  [Parser:{store_name}] Navigation abandoned ({purpose}): "
        f"{type(last_error).__name__ if last_error else 'Error'}: {last_error}"
    )
    return False


def is_valid_listing_body(page, listing_url: str, store_name: str, game_title: str | None = None) -> bool | None:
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
        if is_access_wall(text_value) or is_error_title(soup.title.get_text(strip=True) if soup.title else ""):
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



def _wait_for_search_results(page, spec: StoreSpec):
    """Wait once for a listing anchor (or network idle when the pattern is unknown)."""
    if spec.listing_url_re:
        try:
            page.wait_for_function(
                "re => [...document.querySelectorAll('a[href]')].some(a => new RegExp(re).test(new URL(a.href, location.href).pathname))",
                arg=spec.listing_url_re, timeout=900,
            )
            return
        except Exception:
            pass
    try:
        page.wait_for_load_state("networkidle", timeout=1200)
    except Exception:
        pass


def _has_listing_anchor(html: str, base_url: str, spec: StoreSpec) -> bool:
    soup = models.BeautifulSoup(html, "html.parser")
    return any(re.search(spec.listing_url_re, urlsplit(urljoin(base_url, a["href"])).path) for a in soup.find_all("a", href=True))


def _page_text(html: str) -> str:
    soup = models.BeautifulSoup(html, "html.parser")
    return text.normalize_text((soup.body or soup).get_text(" ", strip=True))


def _is_wall(html: str, page_text: str) -> bool:
    title = models.BeautifulSoup(html, "html.parser").title
    return is_access_wall(page_text) or is_error_title(title.get_text(strip=True) if title else "")


def _mark_blocked(store_name: str, page_text: str, query: str):
    with state._RUN_BLOCKED_STORES_LOCK:
        state._RUN_BLOCKED_STORES.add(store_name)
    if any(m in page_text for m in _IP_BLOCK_MARKERS):
        print(f"  [Parser:{store_name}] IP blocked by the marketplace; check VPN/proxy or contact the site. Δεν γίνεται παράκαμψη.")
    else:
        print(f"  [Parser:{store_name}] Access wall / challenge detected for {query!r}; δεν καταγράφεται ως μηδενικό αποτέλεσμα.")


def _search_candidates(page, spec: StoreSpec, query: str, game_title: str) -> tuple[list[Candidate], bool, bool]:
    """Returns (candidates, had_error, blocked) for one query."""
    store_name = spec.name
    target_url = spec.search_url.format(query=quote_plus(query))
    if not _goto_resilient(page, target_url, STORE_SEARCH_TIMEOUT_MS, store_name, "search"):
        return [], True, False
    _wait_for_search_results(page, spec)
    dismiss_cookies(page)
    if store_name == "Car.gr" and any(m in _page_text(page.content()) for m in _IP_BLOCK_MARKERS):
        _mark_blocked(store_name, " ".join(_IP_BLOCK_MARKERS), query)
        return [], True, True
    if spec.form_search:
        if not _submit_category_search(page, store_name, query):
            print(f"  [Parser:{store_name}] Search form unavailable; inspecting the category page.")
        _wait_for_search_results(page, spec)
    try:  # a small scroll can trigger lazy-loaded cards
        page.evaluate("window.scrollTo(0, Math.min(document.body.scrollHeight, 1200))")
        page.wait_for_timeout(180)
    except Exception:
        pass
    html = page.content()
    page_text = _page_text(html)
    if _is_wall(html, page_text):
        _mark_blocked(store_name, page_text, query)
        return [], True, True

    found = extract_candidates(html, target_url, spec, game_title)
    if found:
        return found, False, False
    if spec.listing_url_re and _has_listing_anchor(html, target_url, spec) or not spec.listing_url_re and not models.BeautifulSoup(html, "html.parser").find("a", href=True):
        # known layout with listings but none relevant, or an empty page: nothing to discover
        return [], False, False

    # Unknown layout: AI discovery fallback, with AI-selected pagination.
    had_error = False
    found = discovery.ai_discover_candidates(html, target_url, store_name, game_title)
    visited = {target_url.rstrip("/")}
    for page_url in discovery.consume_next_pages(target_url)[:3]:
        if page_url.rstrip("/") in visited:
            continue
        visited.add(page_url.rstrip("/"))
        try:
            if not _goto_resilient(page, page_url, STORE_SEARCH_TIMEOUT_MS, store_name, "AI-selected pagination"):
                had_error = True
                continue
            _wait_for_search_results(page, spec)
            page_html = page.content()
            if _is_wall(page_html, _page_text(page_html)):
                had_error = True
                print(f"  [Parser:{store_name}] Access wall on AI-selected page: {page_url}")
                continue
            found.extend(discovery.ai_discover_candidates(page_html, page_url, store_name, game_title))
        except Exception as exc:
            had_error = True
            print(f"  [Parser:{store_name}] AI-selected pagination failed: {type(exc).__name__}: {exc}")
    return found, had_error, False


def search_store(page, store_name: str, condition_type: str, game_title: str, persist: bool = True) -> tuple[dict | None, str]:
    with state._RUN_BLOCKED_STORES_LOCK:
        if store_name in state._RUN_BLOCKED_STORES:
            print(f"  [Parser:{store_name}] Run-level circuit breaker: προηγούμενο access wall/IP block· παραλείπεται η επανάληψη.")
            return None, "error"
    if not providers.ai_is_enabled():
        print(f"  [AI:{store_name}] Agent-only mode is active; enable AI and configure an API key.")
        return None, "error"
    spec = STORE_SPECS.get(store_name)
    if spec is None:
        print(f"  [Parser:{store_name}] Δεν υπάρχει ρυθμισμένο StoreSpec.")
        return None, "error"

    candidates: list[Candidate] = []
    had_error = False
    for query in build_queries(game_title, spec):  # later queries only run when earlier ones found nothing
        try:
            candidates, err, blocked = _search_candidates(page, spec, query, game_title)
        except Exception as exc:
            candidates, err, blocked = [], True, False
            print(f"  [Parser:{store_name}] Search failed for {query!r}: {type(exc).__name__}: {exc}")
        had_error |= err
        print(f"  [Parser:{store_name}] query={query!r} candidates={len(candidates)}")
        for c in candidates if not persist else ():  # live check lists every candidate
            print(f"    {c.title[:120]} | card={c.price} | rel={c.relevance:.2f} | {c.url}")
        if candidates or blocked or (err and store_name == "BestPrice"):
            break
    if not candidates:
        return None, ("error" if had_error else "not_found")

    def inspect(c: Candidate) -> Inspection:
        print(f"  [Parser:{store_name}] DETAIL_CHECK_START | title={c.title[:120]!r} | card_price={c.price} | url={c.url}")
        if is_valid_listing_body(page, c.url, store_name, game_title) is not True:
            print(f"  [Parser:{store_name}] DETAIL_CHECK_ERROR | page load failed / access wall | url={c.url}")
            return inspection_from(None, None, None, None)
        html = page.content()
        code_price = detail_price(html, spec)
        ok, price, result = listing.analyze_listing_with_ai(game_title, store_name, c, html, code_price, persist)
        r = inspection_from(True, ok, price, result)
        status = r.status
        source = code_price.source if code_price else "ai"
        print(f"  [Parser:{store_name}] DETAIL_CHECK_{status.upper()} | price={price} ({source}) | url={c.url}")
        return r

    best, status = choose_best(candidates, inspect)
    if best:
        print(f"  [Parser:{store_name}] CHOSEN | {best.price:.2f} EUR | {best.url}")
        return {"title": best.title, "price": best.price, "url": best.url}, status
    return None, status
