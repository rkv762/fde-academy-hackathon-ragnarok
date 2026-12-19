"""Request and response models per contracts/ask-api.openapi.yaml.

The body's `user` is optional and is never trusted: identity comes from the verified token (spec FR-001).
`user.role` is a plain string so that an unknown role reaches the identity check and gets a 403, not a 422.
"""
from __future__ import annotations

from typing import Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class BodyUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = None
    role: Optional[str] = None


class AskContext(BaseModel):
    """A UI hint only: the claim the person is looking at. It is never identity; the data layer re-checks access to it."""
    model_config = ConfigDict(extra="ignore")
    claim_no: Optional[str] = Field(default=None, max_length=24)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    question: str = Field(min_length=1, max_length=2000)
    user: Optional[BodyUser] = None
    conversation_id: Optional[str] = None
    context: Optional[AskContext] = None


class AnswerEnvelope(BaseModel):
    """The response. `refused` is true only for refusals ("daily limit reached", "could not complete in time"
    and "service temporarily unavailable" are not refusals)."""

    answer: str
    value: Optional[Union[int, float, str]] = None
    sources: list[str] = Field(default_factory=list)
    refused: bool = False
    # Machine-readable outcome (answered, clarify, partial, not_found, refused, unavailable, error). It is NOT part of the JSON body,
    # which keeps the kit's four-field contract; the API sends it in the X-Answer-Status header so a client can tell a clarifying
    # question or a failure from a real answer (review finding 4).
    _status: str = PrivateAttr(default="answered")

    @property
    def status(self) -> str:
        return self._status


def envelope(answer: str, value: Any = None, sources: list[str] | None = None, refused: bool = False) -> AnswerEnvelope:
    return AnswerEnvelope(answer=answer, value=value, sources=sources or [], refused=refused)
