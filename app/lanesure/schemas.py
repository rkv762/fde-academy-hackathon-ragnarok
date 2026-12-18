"""Request and response models per contracts/ask-api.openapi.yaml.

The body's `user` is optional and is never trusted: identity comes from the verified token (spec FR-001).
`user.role` is a plain string so that an unknown role reaches the identity check and gets a 403, not a 422.
"""
from __future__ import annotations

from typing import Any, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class BodyUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = None
    role: Optional[str] = None


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    question: str = Field(min_length=1, max_length=2000)
    user: Optional[BodyUser] = None
    conversation_id: Optional[str] = None


class AnswerEnvelope(BaseModel):
    """The response. `refused` is true only for refusals ("daily limit reached", "could not complete in time"
    and "service temporarily unavailable" are not refusals)."""

    answer: str
    value: Optional[Union[int, float, str]] = None
    sources: list[str] = Field(default_factory=list)
    refused: bool = False


def envelope(answer: str, value: Any = None, sources: list[str] | None = None, refused: bool = False) -> AnswerEnvelope:
    return AnswerEnvelope(answer=answer, value=value, sources=sources or [], refused=refused)
