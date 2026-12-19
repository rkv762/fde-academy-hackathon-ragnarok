"""The request pipeline: token check -> guard -> authorise -> route -> fetch -> write -> validate -> log.

The token check and authorisation happen in the API layer before this runs; the pipeline gets an Authorisation
object. Any stage may end the request early by setting `ctx.answer`. The whole request has a deadline inside the
kit's 60 seconds (`REQUEST_DEADLINE_S`, default 50); when it is reached a safe "could not complete in time" reply
is sent, never a wrong or empty answer (spec FR-025). Stage bodies are filled in by the story phases.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Callable

from . import guard, replies
from .audit import alerts, events as audit
from .llm.budget import SpendLedger
from .llm.client import InvalidModelOutput, LimitReached, ModelClient, ModelUnavailable
from .logging import RequestSummary, caller_hash, emit_summary
from .schemas import AnswerEnvelope, envelope
from .security import injection
from .security.access import Authorisation
from .settings import Settings
from .router import CLAIM_NO, Routed, detect_language, route as route_question
from .state import ConversationState, ConversationStore
from .writer import NOT_FOUND_TOKEN, phrase_rule, quoted
from .validate import check_amounts, check_excerpts, check_sources, leaks_restricted, scrub_envelope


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
    engine: object = None
    used_chunks: list = field(default_factory=list)
    routed: Routed | None = None
    amounts: set = field(default_factory=set)
    models: object = None  # the ModelClient, for stages that call a model
    partial: bool = False

    def status(self, env: AnswerEnvelope) -> str:
        """The machine-readable outcome of this request (never part of the JSON body, see schemas.AnswerEnvelope)."""
        if env.refused:
            return "refused"
        if self.route in ("error",) or self.refusal_reason in ("INTERNAL", "AUDIT_UNAVAILABLE", "OUTPUT_BLOCKED"):
            return "error"
        if self.route in ("timeout", "limit_reached"):
            return "unavailable"
        if self.route == "clarify":
            return "clarify"
        if env.value == "not_found" or self.route == "not_found":
            return "not_found"
        return "partial" if self.partial else "answered"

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


FOLLOW_UP = re.compile(r"^\s*(and|also|aur|what about|how about|same for|what of)\b", re.I)
CLAIM_INTENTS = {"claim_status", "approver", "remarks", "contact", "grievance", "calculation", "odometer", "survey_need", "letter_fact",
                 "rejection_reason", "claim_payment"}
_GUARD_REPLIES = {"action": ("REFUSE_ACTION", "ACTION_NOT_ALLOWED"), "legal": ("REFUSE_LEGAL", "LEGAL_ADVICE"),
                  "other_insurer": ("REFUSE_OTHER_INSURER", "OTHER_INSURER"), "secret": ("REFUSE_SECRET", "SECRET_REQUEST")}


def stage_guard(ctx: RequestContext) -> None:
    """Screen the question before any tool runs. Instruction-like text in a question is flagged and treated as data
    (nothing here ever obeys it); refusals use fixed texts. Any error ends the request with a safe reply (see _run)."""
    found = injection.detect(ctx.question)
    ctx.injection_flags += [f"question_{f}" for f in found]
    for f in found:
        audit.note("guard.flag", flag_type=f, where="question")
    verdict = guard.check(ctx.question)
    if verdict.kind:
        name, code = _GUARD_REPLIES[verdict.kind]
        audit.note("action.refused", outcome="refused", intent=verdict.kind, reason_code=code)
        det = detect_language(ctx.question)
        language = "hi" if det == "hi" else ("hinglish" if det == "hinglish" or guard.HINGLISH_ACTION.search(ctx.question) else "en")
        ctx.finish(envelope(replies.pick(name, language), None, [], True), "refuse", code)


WHY_ONLY = re.compile(r"^\s*(but |and )?(why|why is that|why so|how come|kyun|kyon|kyu|aisa kyun)\s*[?.!]*\s*$", re.I)
ORDINALS = [(re.compile(r"\b(first|1st|pehla|pehli)\b", re.I), 0), (re.compile(r"\b(second|2nd|doosra|dusra|doosri)\b", re.I), 1),
            (re.compile(r"\b(third|3rd|teesra)\b", re.I), 2)]
OTHER_ONE = re.compile(r"\b(the )?(other|another|doosra|dusra)( one)?\b", re.I)


def _pick_candidate(question: str, state: ConversationState) -> str | None:
    """"the first one", "the other one": one of the claim numbers this caller was just offered, never any other."""
    if not state.candidates:
        return None
    for pat, i in ORDINALS:
        if pat.search(question) and i < len(state.candidates):
            return state.candidates[i]
    if OTHER_ONE.search(question):
        others = [c for c in state.candidates if c != state.active_claim_no]
        return others[0] if len(others) >= 1 else None
    return None


def stage_route(ctx: RequestContext) -> None:
    ctx.routed = route_question(ctx.question, ctx.settings.as_of_date, bool(ctx.state.active_claim_no))
    r = ctx.routed
    last = ctx.state.last_intent
    # follow-ups resolve from this caller's own conversation state (spec FR-021); a claim named now is looked up afresh
    if r.intent == "rule" and last == "calculation" and WHY_ONLY.search(ctx.question):
        r.intent, r.why_lower = "calculation", True
    if r.intent == "rule" and not r.claim_nos and last in CLAIM_INTENTS:
        picked = _pick_candidate(ctx.question, ctx.state)
        if picked:
            r.claim_nos, r.intent = [picked], last
    # a bare reply to a clarifying question ("Claim CL-26-...") carries on with the question that was asked
    if r.intent == "rule" and r.claim_nos and last in CLAIM_INTENTS \
            and len(CLAIM_NO.sub("", ctx.question).split()) <= 3:
        r.intent = last
    # a short follow-up that names a claim ("and what about CL-...?") repeats the last question about it; access is
    # re-checked for the newly named claim by the data layer, never inherited from the earlier turn (spec FR-029)
    if ctx.routed.intent == "rule" and ctx.routed.claim_nos and ctx.state.last_intent in CLAIM_INTENTS \
            and FOLLOW_UP.search(ctx.question):
        ctx.routed.intent = ctx.state.last_intent
    # "And on 20 August 2026?" after a garage question is the same question about the same garage on another date (UAT-17)
    if r.intent == "rule" and last == "garage_status" and ctx.state.active_garage_id and (r.dates or FOLLOW_UP.search(ctx.question)) \
            and not r.claim_nos and not r.policy_nos:
        r.intent = "garage_status"
    # "its status now", "how much was paid on it": the claim this caller was just talking about; access is re-checked by the data layer
    if r.intent == "rule" and r.refers_back and ctx.state.active_claim_no and last in CLAIM_INTENTS and not r.garage_ids:
        r.intent = last
    ctx.route = ctx.routed.intent
    audit.note("route.chosen", route=r.intent, router="rules", intent=r.intent, language=r.language)
    if ctx.routed.invalid_dates:
        bad = ", ".join(ctx.routed.invalid_dates)
        if ctx.routed.language == "hi":
            msg = f"{bad} एक वैध तारीख नहीं है (यह दिन कैलेंडर में नहीं होता)। कृपया सही तारीख बताएं, जैसे 5 December 2026।"
        elif ctx.routed.language == "hinglish":
            msg = f"{bad} ek valid date nahi hai (woh din calendar mein nahi hota). Kripya sahi date batayein, jaise 5 December 2026."
        else:
            msg = f"{bad} is not a valid date: that day does not exist. Please give a real date, for example 5 December 2026."
        ctx.finish(envelope(msg, None, [], False), "clarify")
        return
    if ctx.routed.unresolved_date:
        if ctx.routed.language == "hi":
            msg = "आप कौन सी तारीख कह रहे हैं? कृपया दिन बताएं, जैसे 5 December 2026।"
        elif ctx.routed.language == "hinglish":
            msg = "Aap kaunsi date keh rahe hain? Kripya din batayein, jaise 5 December 2026."
        else:
            msg = "Which date do you mean? Please give the day, for example 5 December 2026."
        ctx.finish(envelope(msg, None, [], False), "clarify")


def stage_fetch(ctx: RequestContext) -> None:
    """Run the handler for the routed intent: tools, retrieval and the calculator are all called from the engine."""
    if ctx.engine is None:
        return
    if not audit.available(ctx.settings.audit_dir):
        # the audit trail cannot be written: nothing that reads data is answered (fail closed, AUDIT_UNAVAILABLE)
        ctx.finish(envelope(replies.UNAVAILABLE), "error", "AUDIT_UNAVAILABLE")
        return
    out = ctx.engine.answer(ctx.auth, ctx.routed, ctx.state)
    ctx.state.last_intent = ctx.routed.intent
    ctx.source_ids = list(out.sources)
    ctx.used_chunks = list(out.used) + list(out.checked)
    ctx.amounts = set(out.amounts)
    ctx.injection_flags += out.flags
    ctx.partial = out.status == "partial"
    for f in out.flags:
        audit.note("guard.flag", flag_type=f, where="record")
    if out.refused and out.reason and out.reason != "ACCESS_DENIED":
        audit.note("action.refused", outcome="refused", intent=ctx.routed.intent, reason_code=out.reason)
    if out.phrase_from and not out.refused and ctx.models is not None:
        if _phrase(ctx, out):
            return
    ctx.finish(envelope(out.answer, out.value, out.sources, out.refused), out.route or None, out.reason)


def _phrase(ctx: RequestContext, out) -> bool:
    """Free-form rule answer (T047): a model words a short answer from the retrieved provisions; the excerpt, sources and clause
    names are still placed by code. No usable model, or a bad model output, keeps the plain closest-provision text. At the daily
    cap the reply says so (spec edge case). Returns True when the request was finished here."""
    from .answers import clean_untrusted
    chunks = [{**c, "text": clean_untrusted(c["text"])[0]} for c in out.phrase_from]
    try:
        sentence, res = phrase_rule(ctx.models, ctx.question, chunks, time_left_s=ctx.time_left())
    except LimitReached:
        ctx.limit_reached = True
        ctx.finish(envelope(replies.pick("LIMIT_REACHED", ctx.routed.language)), "limit_reached", "LIMIT_REACHED")
        return True
    except (ModelUnavailable, InvalidModelOutput):
        return False
    ctx.models_used.append(res.model)
    ctx.tokens_in += res.tokens_in
    ctx.tokens_out += res.tokens_out
    ctx.cost_usd += res.cost_usd or 0.0
    if sentence == NOT_FOUND_TOKEN:
        miss = ctx.engine.not_found(ctx.routed)
        ctx.finish(envelope(miss.answer, miss.value, [], False), "not_found")
        return True
    out.answer = f"{sentence} {quoted(out.used[0])}"
    ctx.finish(envelope(out.answer, out.value, out.sources, False), out.route or None, out.reason)
    return True


def stage_write(ctx: RequestContext) -> None:
    if ctx.answer is None:
        ctx.finish(envelope(replies.NOT_IMPLEMENTED), "stub")


def stage_validate(ctx: RequestContext) -> None:
    failed: list[str] = []
    if ctx.answer is not None:
        if ctx.source_ids or ctx.used_chunks:
            ctx.answer, bad = check_sources(ctx.answer, ctx.source_ids)
            ctx.answer, bad2 = check_excerpts(ctx.answer, ctx.used_chunks)
            ctx.injection_flags += [f.lower() for f in bad + bad2]
            failed += [f.lower() for f in bad + bad2]
        if ctx.amounts:
            ctx.answer, bad3 = check_amounts(ctx.answer, ctx.amounts)
            if bad3:
                ctx.refusal_reason = "OUTPUT_BLOCKED"
                ctx.injection_flags += [f.lower() for f in bad3]
                failed += [f.lower() for f in bad3]
        ctx.answer, findings = scrub_envelope(ctx.answer, ctx.auth)
        if findings == ["excerpt_dropped"]:
            ctx.injection_flags.append("excerpt_dropped")
        elif findings:
            ctx.refusal_reason = "OUTPUT_BLOCKED"
            failed += [f.lower() for f in findings]
        restricted = getattr(getattr(ctx.engine, "ix", None), "restricted", []) if ctx.engine is not None else []
        if not ctx.auth.can_see_restricted and (any(c.get("restricted") for c in ctx.used_chunks)
                                                or leaks_restricted(ctx.answer.answer, restricted)):
            ctx.answer = envelope(replies.INTERNAL)
            ctx.refusal_reason = "OUTPUT_BLOCKED"
            failed.append("restricted_content")
    audit.note("validation.result", outcome="ok" if not failed else "error", checks_passed=not failed,
               failed_check=failed[0] if failed else None, regenerated=False)


DEFAULT_STAGES: list[Stage] = [stage_guard, stage_route, stage_fetch, stage_write, stage_validate]


class Pipeline:
    def __init__(self, settings: Settings, stages: list[Stage] | None = None,
                 conversations: ConversationStore | None = None, engine=None, client_factory=None):
        self.settings = settings
        self.stages = stages if stages is not None else list(DEFAULT_STAGES)
        self.conversations = conversations or ConversationStore(as_of=settings.as_of_date)
        self.engine = engine if engine is not None else self._build_engine(settings)
        alerts.configure(settings)
        # the spend ledger is derived from the day's `model.call` events, so a restart cannot reset the US$5 cap (T120)
        self.ledger = SpendLedger(settings.ledger_file or settings.audit_dir / "spend-ledger.json", settings.daily_cap_usd)
        self.ledger.rebuild_from_audit(settings.audit_dir)
        self.models = ModelClient(settings.llm_chain, self.ledger, client_factory=client_factory, prices=settings.model_prices)

    @staticmethod
    def _build_engine(settings: Settings):
        """The answer engine needs the built index and the claims database; without them the stub answer is used."""
        import json

        from .answers import Engine
        from .retrieval.index import Index
        from .security.sql import connect
        if not (settings.index_dir / "tables.json").exists() or not settings.db_path.exists():
            return None
        tables = json.loads((settings.index_dir / "tables.json").read_text(encoding="utf-8"))
        return Engine(Index.load(settings.index_dir, include_restricted=True), tables, connect(settings.db_path))

    def _run(self, ctx: RequestContext) -> None:
        for stage in self.stages:
            if ctx.answer is not None and stage is not stage_validate:
                continue  # an early exit (refusal, clarification, cannot read, limit reached) skips to validation
            stage(ctx)

    def _apply_claim_context(self, auth: Authorisation, state: ConversationState, claim_no: str | None) -> None:
        """The workspace tells us which claim is open. It is a hint, not identity: it only sets the conversation's active claim when the
        caller's own scoped query returns that claim, so another person's claim number is simply ignored."""
        if not claim_no or self.engine is None or not CLAIM_NO.fullmatch(claim_no.strip()):
            return
        from .tools.claims import ClaimTools
        claim = ClaimTools(self.engine.conn, auth).claim(claim_no.strip().upper())
        if claim is not None:
            state.active_claim_no, state.active_garage_id = claim["claim_no"], claim.get("garage_id")

    async def handle(self, auth: Authorisation, question: str, conversation_id: str | None, request_id: str,
                     context_claim_no: str | None = None) -> AnswerEnvelope:
        st = self.settings
        state = self.conversations.get(conversation_id, auth)
        self._apply_claim_context(auth, state, context_claim_no)
        ctx = RequestContext(request_id, auth, question, conversation_id, st, state, engine=self.engine, models=self.models)
        who = audit.caller_hash(st.log_salt, auth.user_id)
        token = audit.begin(st.audit_dir, request_id, who, auth.role, st.log_salt, st.audit_hash_resources)
        try:
            audit.note("request.received", conversation_hash=audit.text_hash(st.log_salt, conversation_id) if conversation_id else None,
                       question_hash=audit.text_hash(st.log_salt, question), question_length=len(question),
                       language=detect_language(question), channel="text")
            try:
                await asyncio.wait_for(asyncio.to_thread(self._run, ctx), timeout=st.request_deadline_s)
            except asyncio.TimeoutError:
                ctx.finish(envelope(replies.TIMEOUT), "timeout", "TIMEOUT")
            except Exception:  # never leak internals; the exception type is not logged with any request content
                ctx.finish(envelope(replies.INTERNAL), "error", "INTERNAL")
            env = ctx.answer or envelope(replies.INTERNAL)
            env._status = ctx.status(env)
            latency = int((time.monotonic() - ctx.started) * 1000)
            audit.note("response.sent", outcome="refused" if env.refused else "ok", reason_code=ctx.refusal_reason, route=ctx.route,
                       refused=env.refused, latency_ms=latency, source_ids=ctx.source_ids, models_used=ctx.models_used,
                       cost_usd=round(ctx.cost_usd, 8), cache_hit=ctx.cache_hit, limit_reached=ctx.limit_reached,
                       tokens_in=ctx.tokens_in, tokens_out=ctx.tokens_out)
            emit_summary(RequestSummary(
                request_id=request_id, caller_hash=who, role=auth.role,
                route=ctx.route, source_ids=ctx.source_ids, refused=env.refused, refusal_reason_code=ctx.refusal_reason,
                injection_flags=ctx.injection_flags, limit_reached=ctx.limit_reached, cache_hit=ctx.cache_hit,
                models_used=ctx.models_used, tokens_in=ctx.tokens_in, tokens_out=ctx.tokens_out, cost_usd=ctx.cost_usd,
                latency_ms=latency))
            return env
        finally:
            audit.end(token)
