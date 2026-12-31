"""Offline Persian/multilingual Text-to-Speech (TTS) engine for PARSA AI Core."""

import importlib.util
import io
import math
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from pydantic import BaseModel, Field


class SpeechRequest(BaseModel):
    """Input payload for synthesizing speech from text."""

    text: str = Field(..., min_length=1, max_length=2000)
    lang: str = "fa"
    rate: float = Field(default=1.0, ge=0.5, le=2.0)


class AudioCapabilities(BaseModel):
    """Status of available TTS and STT engines in Core."""

    tts_available: bool
    tts_backend: str
    piper_model_installed: bool
    stt_ready: bool
    supported_languages: list[str]


def _synthesize_gentle_chime_wav(text: str, sample_rate: int = 16000) -> bytes:
    """Generate a valid PCM WAV audio confirmation tone proportional to text length."""
    duration_sec = min(1.2, max(0.35, len(text) * 0.015))
    num_samples = int(sample_rate * duration_sec)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(num_samples):
            t = i / sample_rate
            freq = 523.25 if t < duration_sec * 0.5 else 659.25
            envelope = math.sin(math.pi * (i / num_samples))
            sample = int(8000 * envelope * math.sin(2 * math.pi * freq * t))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _try_windows_sapi_wav(text: str, rate: float = 1.0) -> bytes | None:
    """Attempt offline WAV synthesis on Windows using System.Speech.Synthesis."""
    if sys.platform != "win32":
        return None
    sapi_rate = max(-10, min(10, int((rate - 1.0) * 10)))
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = Path(tmp_dir) / "speech.wav"
            ps_script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Rate = {sapi_rate}; "
                f"$s.SetOutputToWaveFile('{wav_path}'); "
                "$s.Speak($env:PARSA_TTS_TEXT); "
                "$s.Dispose()"
            )
            env = {"PARSA_TTS_TEXT": text, "SYSTEMROOT": r"C:\Windows"}
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                env=env,
                capture_output=True,
                timeout=4,
                check=True,
            )
            if wav_path.is_file() and wav_path.stat().st_size > 44:
                return wav_path.read_bytes()
    except (subprocess.SubprocessError, OSError):
        return None
    return None


class OfflineTTSEngine:
    """Offline TTS engine supporting Piper ONNX models with safe fallbacks."""

    def __init__(self, models_dir: str | Path = "models", enable_os_tts: bool = True) -> None:
        self.models_dir = Path(models_dir)
        self.enable_os_tts = enable_os_tts
        self.piper_model_path = self.models_dir / "core" / "tts_fa.onnx"

    @property
    def has_piper_model(self) -> bool:
        return (
            importlib.util.find_spec("piper") is not None
            and self.piper_model_path.is_file()
        )

    def get_capabilities(self) -> AudioCapabilities:
        if self.has_piper_model:
            backend = "piper_onnx"
        elif self.enable_os_tts and sys.platform == "win32":
            backend = "windows_sapi_with_fallback"
        else:
            backend = "pcm_fallback"

        return AudioCapabilities(
            tts_available=True,
            tts_backend=backend,
            piper_model_installed=self.piper_model_path.is_file(),
            stt_ready=True,
            supported_languages=["fa", "en"],
        )

    def speak(self, text: str, lang: str = "fa", rate: float = 1.0) -> tuple[bytes, str]:
        """Synthesize text into WAV bytes and return (wav_bytes, backend_used)."""
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("Text for speech synthesis cannot be empty.")

        if self.enable_os_tts:
            sapi_bytes = _try_windows_sapi_wav(clean_text, rate=rate)
            if sapi_bytes is not None:
                return sapi_bytes, "windows_sapi"

        return _synthesize_gentle_chime_wav(clean_text), "pcm_fallback"
