import json
from pathlib import Path

import pytest

from switch_cart_hunter.text import extract_eur_prices, verify_ai_price

EVIDENCE = json.loads((Path(__file__).parent / "fixtures" / "evidence.json").read_text(encoding="utf-8"))


def test_extract_sup_cents():
    assert extract_eur_prices("150 00 €") == [150.0]
    assert extract_eur_prices("Τιμή 99 00 €") == [99.0]


def test_extract_existing_formats():
    assert extract_eur_prices("39,99 €") == [39.99]
    assert extract_eur_prices("€39,99") == [39.99]
    assert extract_eur_prices("129,90 €") == [129.9]
    assert extract_eur_prices("1.299,00 €") == []
    assert extract_eur_prices("54,18€") == [54.18]
    assert 76.46 in extract_eur_prices("76,46€ 76 , 46 €")


def test_extract_no_double_reads():
    assert extract_eur_prices("45 99 €") == [45.99]
    assert extract_eur_prices("37.84 €, 40.43 € 27") == [37.84, 40.43]


def test_verify_requires_token_boundary():
    assert verify_ai_price(9.99, "9,99 €", "Τιμή 29,99 €") is None
    assert verify_ai_price(55.0, "55,00 €", "Τιμή 155,00 €") is None
    assert verify_ai_price(55.0, "55,00 €", "Τιμή 55,00 € μόνο") == 55.0


@pytest.mark.parametrize("row", EVIDENCE, ids=lambda r: str(r["id"]))
def test_verify_ai_price_evidence_rows(row):
    assert verify_ai_price(row["expected_price"], row["price_evidence"], row["detail_text"]) == row["expected_price"]


def test_verify_rejects_number_not_in_quote():
    assert verify_ai_price(60.0, "55,00 €", "Τιμή 55,00 €") is None


def test_verify_rejects_quote_not_in_text():
    assert verify_ai_price(45.0, "45,00 €", "Τιμή 55,00 €") is None
