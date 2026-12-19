"""Speech to text for the helpline recording (T034): faster-whisper, timestamps kept, cached by file hash.

The WAV is read into an array first (16 kHz mono float32), so no external audio decoder is needed. Names heard are
checked against the claims database by the caller (they are the weakest part of speech recognition).
"""
from __future__ import annotations

import hashlib
import json
import wave
from dataclasses import dataclass, field
from pathlib import Path


REVIEWED_DIR = Path(__file__).parent / "reviewed" / "speech"


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class SpeechResult:
    segments: list[Segment] = field(default_factory=list)
    confidence: float | None = None
    language: str | None = None
    error: str | None = None

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments)


def _load_wav(path: str):
    import numpy as np

    with wave.open(path, "rb") as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError("only 16-bit PCM WAV is supported")
    audio = np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0
    if ch > 1:
        audio = audio.reshape(-1, ch).mean(axis=1)
    if rate != 16000:  # simple linear resample
        idx = np.linspace(0, len(audio) - 1, int(len(audio) * 16000 / rate))
        audio = np.interp(idx, np.arange(len(audio)), audio).astype("float32")
    return audio


def transcribe(path: str, cache_dir: Path | None = None, model_size: str = "small") -> SpeechResult:
    data = Path(path).read_bytes()
    key = hashlib.sha256(data).hexdigest()
    cache = (cache_dir / f"{key}.json") if cache_dir else None
    # a reviewed transcript kept in the repository (matched by the audio file's hash) is used first, so a clean checkout, CI and the
    # container image answer without the speech model; the local cache comes next
    for found in (REVIEWED_DIR / f"{key}.json", cache):
        if found and found.exists():
            d = json.loads(found.read_text(encoding="utf-8"))
            return SpeechResult([Segment(**s) for s in d["segments"]], d.get("confidence"), d.get("language"))
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segs, info = model.transcribe(_load_wav(path), beam_size=5, language="en", vad_filter=True)
        segments, logps = [], []
        for s in segs:
            segments.append(Segment(round(s.start, 2), round(s.end, 2), s.text.strip()))
            logps.append(s.avg_logprob)
        import math

        conf = round(math.exp(sum(logps) / len(logps)), 3) if logps else None
        res = SpeechResult(segments, conf, info.language)
    except Exception as exc:  # no model, no network, unreadable audio
        return SpeechResult(error=f"{type(exc).__name__}: {exc}"[:200])
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"segments": [s.__dict__ for s in res.segments], "confidence": res.confidence,
                                     "language": res.language}), encoding="utf-8")
    return res
