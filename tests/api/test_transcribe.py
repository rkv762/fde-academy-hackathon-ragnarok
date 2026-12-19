"""Tests for POST /transcribe (auto English/Hindi/Hinglish STT via Whisper) and Devanagari routing."""
from types import SimpleNamespace

from conftest import fake_header
from lanesure import stt
from lanesure.router import detect_language, route


def _auth_headers(ctype: str = "audio/webm"):
    return {**fake_header("customer", "CU-10146"), "Content-Type": ctype}


def test_transcribe_requires_token(api_client):
    r = api_client.post("/transcribe", content=b"audio", headers={"Content-Type": "audio/webm"})
    assert r.status_code == 401
    assert r.headers.get("X-Request-Id")


def test_transcribe_rejects_non_audio_content_type(api_client):
    r = api_client.post("/transcribe", json={"text": "hi"}, headers=fake_header("customer", "CU-10146"))
    assert r.status_code == 415


def test_transcribe_rejects_empty_audio(api_client):
    r = api_client.post("/transcribe", content=b"", headers=_auth_headers())
    assert r.status_code == 422


def test_transcribe_rejects_oversized_audio(api_client):
    r = api_client.post("/transcribe", content=b"0" * (stt.MAX_AUDIO_BYTES + 1), headers=_auth_headers())
    assert r.status_code == 413


def test_transcribe_invalid_audio_is_422(api_client, monkeypatch):
    def bad(*_args, **_kwargs):
        raise stt.AudioDecodeError("Could not decode audio")

    monkeypatch.setattr(stt, "transcribe_audio", bad)
    r = api_client.post("/transcribe", content=b"not-valid-audio", headers=_auth_headers())
    assert r.status_code == 422


def test_transcribe_unavailable_is_503(api_client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise stt.SttUnavailableError("missing")

    monkeypatch.setattr(stt, "transcribe_audio", boom)
    r = api_client.post("/transcribe", content=b"fake-audio", headers=_auth_headers())
    assert r.status_code == 503


def test_transcribe_returns_detected_language_and_text(api_client, monkeypatch):
    def ok(raw, model_size):
        assert raw == b"fake-audio"
        return stt.TranscriptionResult(text="मेरा क्लेम कितना मिलेगा", language="hi", language_probability=0.94)

    monkeypatch.setattr(stt, "transcribe_audio", ok)
    r = api_client.post("/transcribe", content=b"fake-audio", headers=_auth_headers())
    assert r.status_code == 200
    assert r.json() == {"text": "मेरा क्लेम कितना मिलेगा", "language": "hi", "language_probability": 0.94}
    assert r.headers.get("X-Request-Id")


def test_urdu_detection_retries_as_hindi(monkeypatch):
    calls = []

    class FakeModel:
        def transcribe(self, audio, beam_size=5, language=None, task="transcribe", vad_filter=True):
            calls.append(language)
            if language is None:
                return [SimpleNamespace(text="میرا کلیم")], SimpleNamespace(language="ur", language_probability=0.72)
            return [SimpleNamespace(text="मेरा क्लेम")], SimpleNamespace(language="hi", language_probability=0.91)

    monkeypatch.setattr(stt, "decode_audio", lambda raw: b"pcm")
    monkeypatch.setattr(stt, "_get_model", lambda size: FakeModel())

    res = stt.transcribe_audio(b"audio", model_size="small")
    assert calls == [None, "hi"]
    assert res.language == "hi"
    assert res.text == "मेरा क्लेम"


def test_devanagari_detected_and_routed():
    assert detect_language("मेरा क्लेम CL-26-0001231 कितना मिलेगा?") == "hi"
    assert detect_language("मेरा क्लेम का स्टेटस क्या है?") == "hi"
    assert detect_language("mere claim mein kitna paisa milega?") == "hinglish"
    assert route("मेरा क्लेम CL-26-0001231 कितना मिलेगा?").intent == "calculation"
    assert route("मेरा क्लेम का स्टेटस क्या है?").intent == "claim_status"


def test_hindi_responses_use_devanagari_and_hinglish_stays_roman():
    from lanesure import replies
    from lanesure.answers import Engine

    assert replies.pick("REFUSE_ACTION", "hi") == replies.HI_DEV["REFUSE_ACTION"]
    assert "approve" in replies.pick("REFUSE_ACTION", "hi")
    assert replies.pick("REFUSE_ACTION", "hinglish") == replies.HI["REFUSE_ACTION"]

    eng = Engine.__new__(Engine)
    assert eng.not_found(route("मेरा क्लेम कहाँ है?")).answer == "यह जानकारी मुझे LaneSure के दस्तावेज़ों या डेटा में नहीं मिली।"
    assert eng.not_found(route("mere claim ka kya hua?")).answer == "Yeh jaankari mujhe LaneSure ke documents ya data mein nahi mili."
    assert eng.not_found(route("Where is my claim?")).answer == "I cannot find this in LaneSure's documents or data."
