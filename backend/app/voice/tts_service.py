"""Sarvam Bulbul v4 Flash Text-to-Speech (TTS) service."""

from __future__ import annotations

import base64
import io
import logging
import re
import wave
from typing import Any

import httpx
import numpy as np

from app.core.config import get_settings

logger = logging.getLogger("lumos.voice.tts")

SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"


def _detect_tts_language(text: str, hint: str | None = None) -> str:
    """Pick language code for Bulbul v4 Flash (en-IN or hi-IN)."""
    if hint in {"en-IN", "hi-IN"}:
        return hint
    # If Devanagari characters are present, prefer hi-IN; otherwise en-IN handles English & Hinglish cleanly
    if re.search(r"[\u0900-\u097F]", text):
        return "hi-IN"
    return "en-IN"


def _compute_wav_amplitude_envelope(wav_bytes: bytes, slices: int = 12) -> list[float]:
    """Compute normalized [0.0..1.0] amplitude envelope for lightweight orb animation sync."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            sampwidth = wf.getsampwidth()
        if not frames or sampwidth not in (1, 2, 4):
            return [0.45]

        # Decode PCM samples without stdlib audioop (removed in Python 3.13)
        usable_len = len(frames) - (len(frames) % sampwidth)
        if usable_len <= 0:
            return [0.45]
        raw = frames[:usable_len]
        if sampwidth == 1:
            samples = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0
            scale = 36.0
        elif sampwidth == 2:
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            scale = 9000.0
        else:
            samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32)
            scale = 9000.0 * 65536.0

        if samples.size == 0:
            return [0.45]

        step = max(1, samples.size // max(1, slices))
        levels: list[float] = []
        for idx in range(0, samples.size, step):
            chunk = samples[idx : idx + step]
            if chunk.size == 0:
                continue
            rms = float(np.sqrt(np.mean(np.square(chunk))))
            norm = min(1.0, rms / scale)
            levels.append(round(norm, 2))
        return levels[:slices] or [0.45]
    except Exception:
        return [0.45]


class SarvamTTSService:
    """Async client for Sarvam Bulbul v4 Flash TTS."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0))
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def synthesize(self, text: str, language_code: str | None = None) -> dict[str, Any]:
        """Convert response text into base64 WAV audio via Sarvam Bulbul v4 Flash."""
        settings = get_settings()
        if not settings.sarvam_api_key.strip():
            raise RuntimeError("SARVAM_API_KEY is not configured.")
        clean_text = text.strip()
        if not clean_text:
            return {"audio_base64": "", "format": "wav", "amplitude_envelope": []}

        lang = _detect_tts_language(clean_text, language_code)
        headers = {
            "api-subscription-key": settings.sarvam_api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": clean_text,
            "target_language_code": lang,
            "model": settings.sarvam_tts_model,
            "speaker": settings.sarvam_tts_speaker,
            "enable_preprocessing": True,
        }

        resp = await self._get_client().post(SARVAM_TTS_URL, headers=headers, json=payload)
        if resp.status_code >= 400:
            logger.error("Sarvam TTS failed status=%s body=%s", resp.status_code, resp.text[:300])
            resp.raise_for_status()

        body = resp.json()
        audios = body.get("audios") or []
        audio_b64 = audios[0] if audios else ""
        envelope = (
            _compute_wav_amplitude_envelope(base64.b64decode(audio_b64))
            if audio_b64
            else []
        )
        return {
            "audio_base64": audio_b64,
            "format": "wav",
            "language_code": lang,
            "amplitude_envelope": envelope,
        }


tts_service = SarvamTTSService()
