"""Reading images that OCR cannot read (T035): handwriting such as the surveyor's field note.

Order: (1) a reviewed transcription, keyed by the file's hash (a person read the image and wrote down what it says;
see reviewed/transcriptions.json); (2) an optional vision-capable model from LLM_CHAIN, cached by file hash;
(3) nothing, in which case the file is recorded as unreadable and the assistant says so instead of guessing.
A changed file has a different hash, so a reviewed transcription never applies to a different image.
"""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

_REVIEWED = Path(__file__).with_name("reviewed") / "transcriptions.json"


@dataclass
class VisionResult:
    text: str
    source: str  # reviewed | vision
    confidence: float | None = None


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def reviewed_transcription(data: bytes) -> VisionResult | None:
    try:
        table = json.loads(_REVIEWED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entry = table.get(file_hash(data))
    return VisionResult(entry["text"], "reviewed", 1.0) if entry else None


def transcribe_with_model(data: bytes, mime: str, model_client, cache_dir: Path | None = None) -> VisionResult | None:
    """Ask a vision-capable model to transcribe the image exactly, marking struck-through text. Cached by hash."""
    key = file_hash(data)
    cache = (cache_dir / f"{key}.json") if cache_dir else None
    if cache and cache.exists():
        return VisionResult(json.loads(cache.read_text(encoding="utf-8"))["text"], "vision")
    if model_client is None:
        return None
    url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
    messages = [{"role": "user", "content": [
        {"type": "text", "text": "Transcribe this document image exactly. Mark struck-through text as "
                                  "[struck through: ...] and initials beside a correction as (initialled XX). "
                                  "Do not add or infer anything. If it is not legible, say so."},
        {"type": "image_url", "image_url": {"url": url}}]}]
    try:
        res = model_client.call("vision_transcribe", messages, max_tokens=800)
    except Exception:
        return None
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"text": res.text}), encoding="utf-8")
    return VisionResult(res.text, "vision")


def transcribe_image(data: bytes, mime: str = "image/jpeg", model_client=None, cache_dir: Path | None = None) -> VisionResult | None:
    return reviewed_transcription(data) or transcribe_with_model(data, mime, model_client, cache_dir)
