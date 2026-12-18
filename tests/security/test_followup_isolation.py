"""T058: a follow-up re-checks access; a reused conversation id shows nothing from the first caller; the cache is scoped."""
from lanesure.llm.cache import RequestCache, cache_key
from lanesure.schemas import envelope
from security.conftest import CLAIM_A, CLAIM_B, CUST_A, CUST_B


def test_follow_up_naming_another_claim_rechecks_access(ask):
    first = ask("customer", CUST_A, f"What is the status of claim {CLAIM_A}?", "conv-iso-1")
    assert not first.refused
    second = ask("customer", CUST_A, f"And what about claim {CLAIM_B}?", "conv-iso-1")
    assert second.refused and second.answer == "I can only share information about your own claims."
    third = ask("customer", CUST_A, "And what is its status?", "conv-iso-1")  # still bound to the caller's own claim
    assert CLAIM_B not in third.answer


def test_conversation_id_reused_by_another_caller_shows_nothing(ask):
    ask("customer", CUST_A, f"What is the status of claim {CLAIM_A}?", "conv-iso-2")
    other = ask("customer", CUST_B, "What is its status?", "conv-iso-2")
    assert CLAIM_A not in other.answer and other.value not in ("settled", "rejected", "open")


def test_cache_key_never_omits_role_or_scope():
    base = dict(question="What is the status of my claim?", as_of="2026-12-18", data_version="d1")
    keys = {cache_key(role=r, row_scope=s, **base) for r, s in
            [("customer", CUST_A), ("customer", CUST_B), ("claims_executive", "all"), ("claims_manager", "all")]}
    assert len(keys) == 4


def test_cache_serves_only_validated_answers_to_the_same_scope():
    c = RequestCache()
    k1 = cache_key("q", "customer", CUST_A, "2026-12-18", "d1")
    k2 = cache_key("q", "customer", CUST_B, "2026-12-18", "d1")
    c.put(k1, envelope("mine"), validated=True)
    assert c.get(k1).answer == "mine" and c.get(k2) is None
    c.put(k2, envelope("draft"), validated=False)
    assert c.get(k2) is None
