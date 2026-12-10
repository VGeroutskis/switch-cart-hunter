from dataclasses import dataclass


@dataclass(frozen=True)
class StoreSpec:
    name: str
    search_url: str
    listing_url_re: str | None
    append_platform: bool
    price_selectors: tuple[str, ...] = ()
    form_search: bool = False
    lowest_price_re: str | None = None  # cheapest-shop price in visible text; beats the featured-shop JSON-LD
    ai_price_allowed: bool = True  # False: only a code-extracted price may be saved
    use_profile: bool = False  # run in the persistent browser profile (its cookies), one at a time


_SPECS = (
    StoreSpec(
        "Skroutz", "https://www.skroutz.gr/search?keyphrase={query}", r"^/s/\d+/", False,
        lowest_price_re=r"από\s+(\d{1,3}(?:\.\d{3})*,\d{2})\s*€\s+σε\s+\d+\s+καταστήματα",
        use_profile=True,  # the profile keeps the Cloudflare clearance cookie; fresh contexts get challenged
    ),
    # BestPrice / Xe.gr: listing pattern unconfirmed (access walls), None -> AI discovery fallback.
    StoreSpec("BestPrice", "https://www.bestprice.gr/search?q={query}", None, False),
    StoreSpec(
        "Amazon.de", "https://www.amazon.de/s?k={query}&i=videogames", r"/dp/[A-Z0-9]{10}", False,
        # Buy-box containers only: a page-wide .a-price also matches recommendation carousels.
        price_selectors=(
            "#corePrice_feature_div .a-offscreen", "#corePriceDisplay_desktop_feature_div .a-offscreen",
            "#apex_desktop .a-offscreen",
        ),
        ai_price_allowed=False,  # no buy box = not offered for delivery; the page's other prices belong to other products
    ),
    StoreSpec("Vendora", "https://vendora.gr/items?q={query}", r"^/items/[a-z0-9]+/", True),
    StoreSpec(
        "Insomnia", "https://www.insomnia.gr/classifieds/category/96-nintendo-games/",
        r"^/classifieds/item/\d+", False, form_search=True,
    ),
    StoreSpec("Vinted", "https://www.vinted.gr/catalog?search_text={query}", r"^/items/\d+", True),
    StoreSpec(
        "Facebook Marketplace",
        "https://www.facebook.com/marketplace/category/search/?query={query}",
        r"^/marketplace/item/\d+", True, use_profile=True,
    ),
    StoreSpec(
        "Car.gr",
        "https://www.car.gr/xyma/5855/nintendo-switch-games.html?category=5855&lang=el&offertype=%CE%A0%CF%89%CE%BB%CE%B5%CE%AF%CF%84%CE%B1%CE%B9",
        r"^/xyma/view/", False, form_search=True,
    ),
    StoreSpec(
        "Xe.gr", "https://www.xe.gr/search?System.item_type=re_classifieds&Transaction.keyword={query}",
        None, True,
    ),
    StoreSpec("eBay.de", "https://www.ebay.de/sch/i.html?_nkw={query}&LH_PrefLoc=3", r"^/itm/\d+", True),
)

STORE_SPECS: dict[str, StoreSpec] = {s.name: s for s in _SPECS}
