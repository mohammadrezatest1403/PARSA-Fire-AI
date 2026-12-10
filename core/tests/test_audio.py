"""Tests for Core offline audio/TTS engine and endpoints."""

import io
import wave

from fastapi.testclient import TestClient
from parsa_core.app import create_app
from parsa_core.audio import OfflineTTSEngine


def test_offline_tts_engine_produces_valid_wav() -> None:
    engine = OfflineTTSEngine(enable_os_tts=False)
    wav_bytes, backend = engine.speak("سلام پارسا، سیستم آماده است.")
    assert backend == "pcm_fallback"
    assert wav_bytes[:4] == b"RIFF"

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
        assert wf.getnframes() > 0


def test_audio_endpoints() -> None:
    client = TestClient(create_app())

    status_resp = client.get("/api/v1/audio/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["tts_available"] is True
    assert "fa" in status_data["supported_languages"]

    speak_resp = client.post("/api/v1/audio/speak", json={"text": "تست صوتی پارسا"})
    assert speak_resp.status_code == 200
    assert speak_resp.headers["content-type"] == "audio/wav"
    assert speak_resp.content[:4] == b"RIFF"
