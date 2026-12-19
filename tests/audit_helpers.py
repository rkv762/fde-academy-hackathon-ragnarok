"""Helpers shared by the audit tests (plain module, importable from the test files)."""
from __future__ import annotations

import json
from pathlib import Path


def protected_index_readable(root: Path) -> bool:
    """True only when the built index actually holds readable restricted (SIU) text. A public build still writes an empty
    restricted_chunks.json, so the file existing proves nothing (UAT-31)."""
    f = Path(root) / ".index" / "restricted_chunks.json"
    try:
        chunks = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(isinstance(chunks, list) and any(c.get("text", "").strip() for c in chunks if isinstance(c, dict)))


ISS, AUD = "lanesure-test-issuer", "lanesure-assistant"
CHAIN = [("https://openrouter.ai/api/v1", "cheap-model", "AUDIT_T_KEY"), ("https://openrouter.ai/api/v1", "strong-model", "AUDIT_T_KEY")]


class FakeResp:
    def __init__(self, text, cost=0.0004, tin=100, tout=20):
        self.choices = [type("C", (), {"message": type("M", (), {"content": text})()})()]
        self.usage = type("U", (), {"prompt_tokens": tin, "completion_tokens": tout, "cost": cost})()


def scripted(script):
    """A provider whose answers follow `script`: a string is a reply, an Exception is raised, a FakeResp is returned as is."""
    state = {"i": 0, "models": []}

    def factory(base_url, api_key):
        def create(**kw):
            state["models"].append(kw["model"])
            out = script[min(state["i"], len(script) - 1)]
            state["i"] += 1
            if isinstance(out, Exception):
                raise out
            return out if isinstance(out, FakeResp) else FakeResp(out)

        return type("Cl", (), {"chat": type("Ch", (), {"completions": type("Co", (), {"create": staticmethod(create)})()})()})()

    factory.state = state
    return factory


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


def ask(client, token, question="What is the status of my claim CL-26-0001378?", **extra):
    return client.post("/ask", json={"question": question, **extra}, headers=bearer(token))


def trail(client, mint, request_id):
    r = client.get(f"/audit/requests/{request_id}", headers=bearer(mint(typ="administrator", sub="alice")))
    assert r.status_code == 200
    return r.json()["events"]


def types(events):
    return [e["type"] for e in events]
