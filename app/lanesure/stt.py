"""In-memory speech-to-text for live voice questions using faster-whisper with automatic language detection.

Audio bytes (WebM/Opus, OGG, MP4, WAV, etc.) are decoded in memory with PyAV to 16 kHz mono float32 — no temp files,
no ffmpeg subprocess, and no audio or transcript text is ever logged or stored.
"""
from __future__ import annotations

import io
import threading
from dataclasses import dataclass

MAX_AUDIO_BYTES = 2 * 1024 * 1024
MAX_AUDIO_DURATION_S = 60.0
SAMPLE_RATE = 16000


class SttUnavailableError(RuntimeError):
    """Raised when faster-whisper or its model cannot be loaded."""


class AudioDecodeError(ValueError):
    """Raised when uploaded bytes cannot be decoded as audio or exceed duration limits."""


@dataclass
class TranscriptionResult:
    text: str
    language: str
    language_probability: float


_model_lock = threading.Lock()
_models: dict[str, object] = {}


def _get_model(model_size: str):
    with _model_lock:
        if model_size in _models:
            return _models[model_size]
        try:
            from faster_whisper import WhisperModel

            model = WhisperModel(model_size, device="cpu", compute_type="int8")
        except Exception as exc:
            raise SttUnavailableError(f"Whisper unavailable: {type(exc).__name__}") from exc
        _models[model_size] = model
        return model


def decode_audio(raw: bytes):
    """Decode encoded audio bytes into a 16 kHz mono float32 numpy array."""
    if not raw:
        raise AudioDecodeError("Empty audio payload")
    try:
        import av
        import numpy as np
    except Exception as exc:
        raise SttUnavailableError(f"Audio decoder unavailable: {type(exc).__name__}") from exc

    chunks: list[np.ndarray] = []
    total_samples = 0
    max_samples = int(MAX_AUDIO_DURATION_S * SAMPLE_RATE)

    try:
        with av.open(io.BytesIO(raw)) as container:
            stream = next((s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                raise AudioDecodeError("No audio stream found")
            resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(stream):
                for out_frame in resampler.resample(frame):
                    arr = out_frame.to_ndarray().reshape(-1).astype(np.float32, copy=False)
                    chunks.append(arr)
                    total_samples += len(arr)
                    if total_samples > max_samples:
                        raise AudioDecodeError("Audio exceeds maximum duration")
            for out_frame in resampler.resample(None):
                arr = out_frame.to_ndarray().reshape(-1).astype(np.float32, copy=False)
                chunks.append(arr)
                total_samples += len(arr)
    except AudioDecodeError:
        raise
    except Exception as exc:
        raise AudioDecodeError(f"Could not decode audio: {type(exc).__name__}") from exc

    if not chunks or total_samples == 0:
        raise AudioDecodeError("Audio contains no samples")
    return np.concatenate(chunks)


def transcribe_audio(raw: bytes, model_size: str = "small") -> TranscriptionResult:
    """Transcribe audio bytes with automatic language detection (English, Hindi, Hinglish)."""
    audio = decode_audio(raw)
    model = _get_model(model_size)
    segments, info = model.transcribe(audio, beam_size=5, language=None, task="transcribe", vad_filter=True)
    text = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
    lang = (info.language or "en").lower()
    prob = round(float(info.language_probability or 0.0), 3)

    # Whisper frequently mislabels spoken Hindi as Urdu because they are phonetically nearly identical;
    # re-decode as Hindi so users get Devanagari Hindi instead of Urdu script.
    if lang == "ur":
        segments, _ = model.transcribe(audio, beam_size=5, language="hi", task="transcribe", vad_filter=True)
        text = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
        lang = "hi"

    return TranscriptionResult(text=text, language=lang, language_probability=prob)
