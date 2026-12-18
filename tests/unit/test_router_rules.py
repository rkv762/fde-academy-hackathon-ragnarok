"""T104/T105: rule-based Hinglish normalisation keeps every entity and never mislabels an English question."""
import json
from pathlib import Path

import pytest

from lanesure.router import detect_language, route
from lanesure.router_rules import entities, normalise, preserved

KIT = [json.loads(l) for l in (Path(__file__).resolve().parents[2] / "scenarios" / "questions.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("q", [
    "Mere claim CL-26-0001231 mein mujhe kitna paisa milega?",
    "Garage G-131 abhi cashless network mein hai kya? 5 December 2026 ko",
    "Claim CL-26-0004802 ka payable amount ₹35,970 hai kya?",
    "LS-PC-26-015836 ke liye claim 2026-11-02 ko kitne din mein report karna hai?",
])
def test_every_entity_survives_the_rewrite(q):
    n = normalise(q)
    assert preserved(q, n) and entities(q) == entities(n) and entities(q)


def test_only_the_kit_hinglish_question_is_detected_as_hinglish():
    flagged = [q["id"] for q in KIT if detect_language(q["question"]) == "hinglish"]
    assert flagged == ["D2"]


@pytest.mark.parametrize("hi,en,intent", [
    ("Mere claim ka status kya hai?", "What is the status of my claim?", "claim_status"),
    ("Claim CL-26-0001231 kitna milega mujhe?", "How much will I get on claim CL-26-0001231?", "calculation"),
    ("Hum claim CL-26-0002389 par kitna denge?", "How much will we pay on claim CL-26-0002389?", "calculation"),
    ("Pune mein kitne claims settled hain?", "How many claims from Pune have been settled?", "count"),
    ("Claim CL-26-0002255 ka intimation time par hua tha kya?", "Was claim CL-26-0002255 intimated on time?", "intimation_check"),
    ("Is claim ko kaun approve kar sakta hai? CL-26-0004802", "Who can approve claim CL-26-0004802?", "approver"),
    ("Woh garage cashless hai kya?", "Is that garage cashless?", "garage_status"),
])
def test_hinglish_routes_to_the_same_intent_as_english(hi, en, intent):
    assert route(hi).intent == intent == route(en).intent


def test_no_model_is_needed(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "socket", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    assert route("Mere claim CL-26-0001231 mein kitna paisa milega?").intent == "calculation"
