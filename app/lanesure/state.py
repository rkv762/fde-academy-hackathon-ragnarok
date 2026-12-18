"""Conversation state per conversation_id (data-model.md section 3.2). Identifiers only, never answer text or
personal data. A different caller reusing a conversation id gets a fresh state (the old one is discarded)."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import date

from .security.access import Authorisation


@dataclass
class ConversationState:
    owner_role: str
    owner_id: str
    active_claim_no: str | None = None
    active_policy_no: str | None = None
    active_garage_id: str | None = None
    last_intent: str | None = None
    candidates: list[str] = field(default_factory=list)  # claim numbers offered in a clarifying question (identifiers only)
    language: str | None = None
    as_of_date: date = date(2026, 12, 18)
    updated_at: float = field(default_factory=time.time)


class ConversationStore:
    def __init__(self, ttl_s: float = 3600.0, max_entries: int = 10000, as_of: date = date(2026, 12, 18)):
        self.ttl_s, self.max_entries, self.as_of = ttl_s, max_entries, as_of
        self._data: dict[str, ConversationState] = {}
        self._lock = threading.Lock()

    def get(self, conversation_id: str | None, auth: Authorisation) -> ConversationState:
        """Return the caller's state for this conversation, creating or replacing it when it is not theirs."""
        fresh = ConversationState(auth.role, auth.user_id, as_of_date=self.as_of)
        if not conversation_id:
            return fresh  # no conversation id: nothing is remembered
        now = time.time()
        with self._lock:
            state = self._data.get(conversation_id)
            if state is None or state.owner_id != auth.user_id or state.owner_role != auth.role \
                    or now - state.updated_at > self.ttl_s:
                state = fresh
                if len(self._data) >= self.max_entries:
                    oldest = min(self._data, key=lambda k: self._data[k].updated_at)
                    self._data.pop(oldest, None)
                self._data[conversation_id] = state
            state.updated_at = now
            return state
