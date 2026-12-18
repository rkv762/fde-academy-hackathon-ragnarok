"""The request pipeline: token check -> guard -> authorise -> route -> fetch -> write -> validate -> log.

The token check and authorisation happen in the API layer before this runs; the pipeline gets an Authorisation
object. Any stage may end the request early by setting `ctx.answer`. The whole request has a deadline inside the
kit's 60 seconds (`REQUEST_DEADLINE_S`, default 50); when it is reached a safe "could not complete in time" reply
is sent, never a wrong or empty answer (spec FR-025). Stage bodies are filled in by the story phases.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Callable

from . import replies
from .logging import RequestSummary, caller_hash, emit_summary
from .schemas import AnswerEnvelope, envelope
from .security.access import Authorisation
from .settings import Settings
from .state import ConversationState, ConversationStore
from .validate import scrub_envelope


@dataclass
class RequestContext:
    request_id: str
    auth: Authorisation
    question: str
    conversation_id: str | None
    settings: Settings
    state: ConversationState
    started: float = field(default_factory=time.monotonic)
    route: str = ""
    refusal_reason: str | None = None
    injection_flags: list[str] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    models_used: list[str] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    limit_reached: bool = False
    cache_hit: bool = False
    answer: AnswerEnvelope | None = None

    def time_left(self) -> float:
        """Seconds left before the internal deadline; model-call timeouts are capped by this."""
        return max(self.settings.request_deadline_s - (time.monotonic() - self.started), 0.0)

    def finish(self, env: AnswerEnvelope, route: str | None = None, reason: str | None = None) -> None:
        self.answer = env
        if route:
            self.route = route
        if reason:
            self.refusal_reason = reason


Stage = Callable[[RequestContext], None]


def stage_guard(ctx: RequestContext) -> None:  # replaced in task T058 (guard, injection screen, refusals)
    return


def stage_route(ctx: RequestContext) -> None:  # replaced in the User Story phases (router, rules first)
    ctx.route = "stub"


def stage_fetch(ctx: RequestContext) -> None:  # tools, retrieval and calculator are called from here
    return


def stage_write(ctx: RequestContext) -> None:
    if ctx.answer is None:
        ctx.finish(envelope(replies.NOT_IMPLEMENTED), "stub")


def stage_validate(ctx: RequestContext) -> None:
    if ctx.answer is not None:
        ctx.answer, findings = scrub_envelope(ctx.answer, ctx.auth)
        if findings:
            ctx.refusal_reason = "OUTPUT_BLOCKED"


DEFAULT_STAGES: list[Stage] = [stage_guard, stage_route, stage_fetch, stage_write, stage_validate]


class Pipeline:
    def __init__(self, settings: Settings, stages: list[Stage] | None = None,
                 conversations: ConversationStore | None = None):
        self.settings = settings
        self.stages = stages if stages is not None else list(DEFAULT_STAGES)
        self.conversations = conversations or ConversationStore(as_of=settings.as_of_date)

    def _run(self, ctx: RequestContext) -> None:
        for stage in self.stages:
            if ctx.answer is not None and stage is not stage_validate:
                continue  # an early exit (refusal, clarification, cannot read, limit reached) skips to validation
            stage(ctx)

    async def handle(self, auth: Authorisation, question: str, conversation_id: str | None, request_id: str) -> AnswerEnvelope:
        state = self.conversations.get(conversation_id, auth)
        ctx = RequestContext(request_id, auth, question, conversation_id, self.settings, state)
        try:
            await asyncio.wait_for(asyncio.to_thread(self._run, ctx), timeout=self.settings.request_deadline_s)
        except asyncio.TimeoutError:
            ctx.finish(envelope(replies.TIMEOUT), "timeout", "TIMEOUT")
        except Exception:  # never leak internals; the exception type is not logged with any request content
            ctx.finish(envelope(replies.INTERNAL), "error", "INTERNAL")
        env = ctx.answer or envelope(replies.INTERNAL)
        emit_summary(RequestSummary(
            request_id=request_id, caller_hash=caller_hash(self.settings.log_salt, auth.user_id), role=auth.role,
            route=ctx.route, source_ids=ctx.source_ids, refused=env.refused, refusal_reason_code=ctx.refusal_reason,
            injection_flags=ctx.injection_flags, limit_reached=ctx.limit_reached, cache_hit=ctx.cache_hit,
            models_used=ctx.models_used, tokens_in=ctx.tokens_in, tokens_out=ctx.tokens_out, cost_usd=ctx.cost_usd,
            latency_ms=int((time.monotonic() - ctx.started) * 1000)))
        return env
