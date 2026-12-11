import re
import unicodedata
from datetime import datetime, timedelta

from switch_cart_hunter.config import MAX_VALID_PRICE_EUR, MIN_VALID_PRICE_EUR

def normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def clean_listing_title(raw_title: str) -> str:
    cleaned = re.sub(r"[\s,·|•\-]+", " ", raw_title or "")
    cleaned = re.sub(r"^[\s,·|•\-]+|[\s,·|•\-]+$", "", cleaned)
    return cleaned.strip()




def parse_date_string(raw_date: str | None, reference_date: datetime) -> str | None:
    if not raw_date:
        return None
    text = raw_date.strip()

    m_days = re.search(r"in\s+(\d+)\s+days?", text, re.IGNORECASE)
    if m_days:
        days = int(m_days.group(1))
        return (reference_date + timedelta(days=days)).strftime("%Y-%m-%d")

    month_map = {
        "jan.": "Jan", "feb.": "Feb", "mar.": "Mar", "apr.": "Apr",
        "jun.": "Jun", "jul.": "Jul", "aug.": "Aug", "sep.": "Sep",
        "sept.": "Sep", "sept": "Sep", "oct.": "Oct", "nov.": "Nov", "dec.": "Dec"
    }
    cleaned = text
    for k, v in month_map.items():
        cleaned = re.sub(rf"\b{re.escape(k)}", v, cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace(".", "")

    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text


def _parse_localized_price(raw: str) -> float | None:
    value = re.sub(r"[^0-9.,]", "", raw or "")
    if not value:
        return None

    # When both separators exist, the last one is the decimal separator.
    if "," in value and "." in value:
        decimal_sep = "," if value.rfind(",") > value.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        value = value.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif "," in value or "." in value:
        sep = "," if "," in value else "."
        left, right = value.rsplit(sep, 1)
        if len(right) == 2:
            value = left.replace(sep, "") + "." + right
        elif len(right) == 3 and left:
            value = left + right
        else:
            value = left.replace(sep, "") + "." + right

    try:
        return float(value)
    except ValueError:
        return None


def extract_eur_prices(text: str, min_price: float = MIN_VALID_PRICE_EUR) -> list[float]:
    """
    Extract EUR prices in Greek/German/European formats:
    39,99 €, 39.99 €, €39,99, 1.299,00 €, 1,299.00 EUR.
    """
    if not text:
        return []

    number = r"(?:\d{1,3}(?:[.,\s]\d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{1,2})?)"
    # Most specific first; a later pattern never re-reads text an earlier one consumed
    # ("45 99 €" is 45.99, not also 99; "40,43 € 27" is 40.43, not also 27).
    patterns = (
        r"(?<![\d.,])(\d{1,3})\s(\d{2})\s*€",  # "150 00 €": cents rendered as <sup>
        rf"({number})\s*€",
        rf"({number})\s*EUR\b",
        rf"€\s*({number})",
        rf"\bEUR\s*({number})",
    )

    found, spans = [], []
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if any(match.start() < e and s < match.end() for s, e in spans):
                continue
            spans.append(match.span())
            price = _parse_localized_price(".".join(match.groups()))
            if price is not None and min_price <= price <= MAX_VALID_PRICE_EUR:
                found.append((match.start(), round(price, 2)))

    # Text order, duplicates removed.
    return list(dict.fromkeys(p for _, p in sorted(found)))


def verify_ai_price(ai_price: float | None, quote: str | None, detail_text: str) -> float | None:
    """Accept the AI price only if it is a price in its quote and the quote is in the page text."""
    if ai_price is None or not quote:
        return None
    if not any(abs(p - ai_price) <= 0.02 for p in extract_eur_prices(quote, min_price=MIN_VALID_PRICE_EUR)):
        return None

    def squash(s: str) -> str:
        return " ".join(re.sub(r"[\W_]+", " ", normalize_text(s)).split())

    q = squash(quote)
    return ai_price if q and f" {q} " in f" {squash(detail_text)} " else None
