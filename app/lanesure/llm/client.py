"""Model client (T020): OpenAI-compatible calls through LLM_CHAIN, cheap model first, fallback on failure.

No model identifier is hard-coded; the chain comes from settings. Each call is bounded by the request's time left,
checked against the daily ledger first, and its usage and cost captured. The model only classifies and phrases;
retrieved text goes in a quoted data slot (llm/prompts.py), never in the instructions.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .budget import SpendLedger


class LimitReached(Exception):
    """The daily spend cap is reached: no model call was made."""


class ModelUnavailable(Exception):
    """Every model in the chain failed or timed out."""


class InvalidModelOutput(Exception):
    """The output did not satisfy the caller's validator."""


@dataclass
class ModelResult:
    text: str
    parsed: Any = None
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float | None = None  # as reported by the provider; None when it reports none
    latency_ms: int = 0
    fallback_used: bool = False
    attempts: list[dict] = field(default_factory=list)  # one entry per try, for the audit trail (no text)


ClientFactory = Callable[[str, str], Any]  # (base_url, api_key) -> an object with chat.completions.create


def _default_factory(base_url: str, api_key: str):
    from openai import OpenAI

    return OpenAI(base_url=base_url, api_key=api_key or "none", max_retries=0)


class ModelClient:
    def __init__(self, chain: list[tuple[str, str, str]], ledger: SpendLedger, client_factory: ClientFactory | None = None,
                 on_event: Callable[[str, dict], None] | None = None, per_call_timeout_s: float = 20.0):
        self.chain = chain
        self.ledger = ledger
        self._factory = client_factory or _default_factory
        self._on_event = on_event or (lambda kind, data: None)
        self.per_call_timeout_s = per_call_timeout_s

    def _usable(self) -> list[tuple[str, str, str]]:
        # An entry whose key variable is empty is skipped; the name NONE means no key is needed (local model).
        return [e for e in self.chain if e[2] == "NONE" or os.environ.get(e[2], "").strip()]

    def call(self, task: str, messages: list[dict], *, validator: Callable[[str], Any] | None = None,
             max_tokens: int = 400, time_left_s: float | None = None, json_mode: bool = False) -> ModelResult:
        if not self.ledger.allow():
            self._on_event("budget.event", {"outcome": "limit_reached", "task": task})
            raise LimitReached()
        entries = self._usable()
        if not entries:
            raise ModelUnavailable("no model is configured")
        result = ModelResult(text="")
        started = time.monotonic()
        for index, (base_url, model, key_name) in enumerate(entries):
            remaining = None if time_left_s is None else time_left_s - (time.monotonic() - started)
            timeout = self.per_call_timeout_s if remaining is None else min(self.per_call_timeout_s, remaining)
            if timeout <= 1.0:
                break  # not enough time left for another call
            t0 = time.monotonic()
            try:
                client = self._factory(base_url, "" if key_name == "NONE" else os.environ.get(key_name, ""))
                kwargs: dict[str, Any] = dict(model=model, messages=messages, max_tokens=max_tokens, temperature=0,
                                              timeout=timeout)
                if "openrouter" in base_url:
                    kwargs["extra_body"] = {"usage": {"include": True}}  # ask the provider to report the cost
                if json_mode:
                    kwargs["response_format"] = {"type": "json_object"}
                resp = client.chat.completions.create(**kwargs)
                text = (resp.choices[0].message.content or "").strip()
                usage = getattr(resp, "usage", None)
                tin = int(getattr(usage, "prompt_tokens", 0) or 0)
                tout = int(getattr(usage, "completion_tokens", 0) or 0)
                cost = getattr(usage, "cost", None)
                if cost is None and isinstance(getattr(usage, "model_extra", None), dict):
                    cost = usage.model_extra.get("cost")
                cost = float(cost) if cost is not None else None
                latency = int((time.monotonic() - t0) * 1000)
                self.ledger.record(cost)
                attempt = {"model": model, "outcome": "ok", "tokens_in": tin, "tokens_out": tout, "cost_usd": cost,
                           "latency_ms": latency, "task": task, "fallback": index > 0}
                result.attempts.append(attempt)
                self._on_event("model.call", attempt)
                parsed = None
                if validator is not None:
                    try:
                        parsed = validator(text)
                    except Exception as exc:  # invalid structure: try the next model in the chain
                        attempt["outcome"] = "invalid_output"
                        result.attempts[-1] = attempt
                        self._on_event("model.call", {**attempt, "reason": type(exc).__name__})
                        continue
                result.text, result.parsed, result.model = text, parsed, model
                result.tokens_in, result.tokens_out, result.cost_usd = tin, tout, cost
                result.latency_ms, result.fallback_used = latency, index > 0
                return result
            except Exception as exc:  # timeout, rate limit, server error: fall back to the next model
                attempt = {"model": model, "outcome": "error", "reason": type(exc).__name__, "task": task,
                           "latency_ms": int((time.monotonic() - t0) * 1000), "fallback": index > 0}
                result.attempts.append(attempt)
                self._on_event("model.call", attempt)
                if not self.ledger.allow():
                    raise LimitReached()
        if any(a["outcome"] == "invalid_output" for a in result.attempts):
            raise InvalidModelOutput()
        raise ModelUnavailable("all models failed")


def json_validator(required: tuple[str, ...] = ()) -> Callable[[str], dict]:
    """A validator for structured output: a JSON object with the required keys."""

    def check(text: str) -> dict:
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1] if start != -1 and end != -1 else text)
        if not isinstance(data, dict) or any(k not in data for k in required):
            raise ValueError("missing keys")
        return data

    return check
