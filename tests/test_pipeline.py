import pytest
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from switch_cart_hunter.ai import listing, models, providers
from switch_cart_hunter.db import get_db_connection
from switch_cart_hunter.stores.extract import Candidate, PriceFinding
from switch_cart_hunter.stores.search import Inspection, choose_best, inspection_from, is_access_wall, is_error_title

GAME = "The Legend of Zelda: Echoes of Wisdom"


def cand(name):
    return Candidate(name, f"https://s/{name}", None, 1.0)


def run(cands, verdicts, **kw):
    calls = []

    def inspect(c):
        calls.append(c.title)
        return verdicts[c.title]

    return choose_best(cands, inspect, **kw), calls


def test_picks_cheapest_accepted():
    cs = [cand("A"), cand("B"), cand("C")]
    (best, status), _ = run(cs, {"A": Inspection("accept", 40.0), "B": Inspection("reject", None), "C": Inspection("accept", 35.0)})
    assert (best.title, status) == ("C", "found")


def test_checks_at_most_five():
    cs = [cand(str(i)) for i in range(8)]
    (best, status), calls = run(cs, {c.title: Inspection("reject", None) for c in cs})
    assert (best, status) == (None, "not_found")
    assert len(calls) == 5


def test_wall_without_accept_is_error():
    cs = [cand("A"), cand("B")]
    assert run(cs, {"A": Inspection("reject", None), "B": Inspection("error", None)})[0] == (None, "error")


def test_accept_without_price_skipped():
    assert run([cand("A")], {"A": Inspection("accept", None)})[0] == (None, "not_found")


def test_no_candidates_is_not_found():
    assert choose_best([], lambda c: None) == (None, "not_found")


def _ai_result(**over):
    base = dict(decision="accept", item_type="game", platform="switch_1", sale_status="for_sale",
                confidence=0.9, price_eur=99.0, price_evidence="99,00 €")
    return models.ListingAIResult(**{**base, **over})


def _fake_ai(monkeypatch, result):
    def fn(messages, info):
        return ModelResponse(parts=[TextPart(result.model_dump_json())])

    agent = Agent(FunctionModel(fn), output_type=PromptedOutput(models.ListingAIResult), instructions=models.AI_LISTING_INSTRUCTIONS)
    monkeypatch.setattr(providers, "_AI_RUN_DECISIONS", {})
    monkeypatch.setattr(providers, "ai_is_enabled", lambda: True)
    monkeypatch.setattr(providers, "_get_ai_agent", lambda kind: agent)
    monkeypatch.setattr(providers, "_run_ai_agent_sync", lambda a, prompt: a.run_sync(prompt).output)


HTML = "<html><body><h1>The Legend of Zelda Echoes of Wisdom</h1><p>Τιμή 99,00 €</p></body></html>"


def _analyze(candidate_price=None, code_price=None):
    c = Candidate("The Legend of Zelda Echoes of Wisdom", "https://s/item", candidate_price, 1.0)
    return listing.analyze_listing_with_ai(GAME, "Skroutz", c, HTML, code_price, persist=False)


def test_analyze_listing_accept_uses_code_price(synthetic_db, monkeypatch):
    _fake_ai(monkeypatch, _ai_result())
    conn = get_db_connection()
    before = conn.execute("SELECT COUNT(*) FROM ai_listing_evidence").fetchone()[0]
    conn.close()
    ok, price, _ = _analyze(code_price=PriceFinding(55.0, "jsonld"))
    assert (ok, price) == (True, 55.0)
    conn = get_db_connection()
    assert conn.execute("SELECT COUNT(*) FROM ai_listing_evidence").fetchone()[0] == before
    conn.close()


def test_analyze_listing_falls_back_to_verified_ai_price(monkeypatch):
    _fake_ai(monkeypatch, _ai_result())
    assert _analyze()[:2] == (True, 99.0)


def test_analyze_listing_unverifiable_ai_price_is_failure(monkeypatch):
    _fake_ai(monkeypatch, _ai_result(price_evidence="τιμή 12,00 €"))
    assert _analyze()[:2] == (None, None)


def test_analyze_listing_reject_platform(monkeypatch):
    _fake_ai(monkeypatch, _ai_result(platform="switch_2"))
    assert _analyze(code_price=PriceFinding(55.0, "jsonld"))[0] is False


def test_provider_failover_after_first_agent_fails(monkeypatch):
    def boom(messages, info):
        raise RuntimeError("provider down")

    def ok(messages, info):
        return ModelResponse(parts=[TextPart(_ai_result().model_dump_json())])

    agents = {
        ("listing", "m1"): Agent(FunctionModel(boom), output_type=PromptedOutput(models.ListingAIResult)),
        ("listing", "m2"): Agent(FunctionModel(ok), output_type=PromptedOutput(models.ListingAIResult)),
    }
    monkeypatch.setattr(providers, "_AI_AGENTS", agents)
    monkeypatch.setattr(providers, "_AI_PROVIDER_COOLDOWN", {})
    monkeypatch.setattr(providers, "_AI_PROVIDER_HEALTH", {})
    monkeypatch.setitem(providers.AI_RUNTIME, "last_error", None)
    monkeypatch.setattr(providers, "ai_model_chain", lambda: ["m1", "m2"])
    monkeypatch.setattr(providers, "_provider_configured", lambda m: True)
    monkeypatch.setattr(providers, "_wait_for_provider_slot", lambda p: None)
    monkeypatch.setattr(providers, "_agent_for_model", lambda kind, m: agents[(kind, m)])
    out = providers._run_ai_agent_sync(agents[("listing", "m1")], "{}")
    assert out.price_eur == 99.0


def test_inspection_from_branches():
    assert inspection_from(None, None, None, None) == Inspection("error", None)
    assert inspection_from(True, None, None, None) == Inspection("error", None)
    assert inspection_from(True, None, None, {"decision": "accept"}) == Inspection("reject", None)
    assert inspection_from(True, False, None, {}) == Inspection("reject", None)
    assert inspection_from(True, True, 35.0, {}) == Inspection("accept", 35.0)


def test_cache_hit_applies_same_acceptance_predicate(synthetic_db, monkeypatch):
    # Fresh result: decision=accept but platform=switch_2 -> rejected, yet stored with decision='accept'.
    _fake_ai(monkeypatch, _ai_result(platform="switch_2"))
    calls = []
    real = providers._run_ai_agent_sync
    monkeypatch.setattr(providers, "_run_ai_agent_sync", lambda a, p: calls.append(1) or real(a, p))
    c = Candidate("The Legend of Zelda Echoes of Wisdom", "https://s/item", None, 1.0)
    code = PriceFinding(55.0, "jsonld")
    first = listing.analyze_listing_with_ai(GAME, "Skroutz", c, HTML, code, persist=True)
    second = listing.analyze_listing_with_ai(GAME, "Skroutz", c, HTML, code, persist=True)
    assert len(calls) == 1  # second call was a cache hit
    assert first[0] is False and second[0] is False


def test_cache_hit_accepted_without_price_is_review(synthetic_db, monkeypatch):
    _fake_ai(monkeypatch, _ai_result(price_evidence="τιμή 12,00 €"))  # unverifiable -> no price
    c = Candidate("The Legend of Zelda Echoes of Wisdom", "https://s/item", None, 1.0)
    first = listing.analyze_listing_with_ai(GAME, "Skroutz", c, HTML, None, persist=True)
    second = listing.analyze_listing_with_ai(GAME, "Skroutz", c, HTML, None, persist=True)
    assert first[:2] == second[:2] == (None, None)


def test_access_wall_markers():
    assert not is_access_wall("... _grecaptcha αυτο το cookie χρησιμοποιειται ...")
    assert not is_access_wall("recaptcha badge")
    assert is_access_wall("please complete the captcha to continue")
    assert is_access_wall("verify you are human")
    assert is_access_wall("διευθυνση ip σου εχει αποκλειστει")
    assert is_access_wall("συνδεθειτε για να δειτε περισσοτερα")
    assert is_access_wall("ελεγχος ασφαλειας")
    assert is_access_wall("geben sie die zeichen unten ein")
    assert not is_access_wall("the legend of zelda error page of the manual")


def test_error_title():
    assert is_error_title("Error Page | eBay") and is_error_title("Car.gr - Σφάλμα")
    assert not is_error_title("Zelda | eBay")


def test_ai_disabled_is_error_not_reject(monkeypatch):
    monkeypatch.setattr(providers, "ai_is_enabled", lambda: False)
    assert _analyze() == (None, None, None)


def test_amazon_without_code_price_rejects_ai_price(monkeypatch):
    _fake_ai(monkeypatch, _ai_result())
    c = Candidate("The Legend of Zelda Echoes of Wisdom", "https://www.amazon.de/dp/B0D7J3PC7H", None, 1.0)
    assert listing.analyze_listing_with_ai(GAME, "Amazon.de", c, HTML, None, persist=False) == (False, None, None)
    ok, price, _ = listing.analyze_listing_with_ai(GAME, "Amazon.de", c, HTML, PriceFinding(54.18, "selector"), persist=False)
    assert (ok, price) == (True, 54.18)
