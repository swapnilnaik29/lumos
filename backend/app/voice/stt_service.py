"""Sarvam Saaras v4 Speech-to-Text (STT) service."""

from __future__ import annotations

import io
import logging
import wave
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger("lumos.voice.stt")

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit PCM bytes into an in-memory WAV container without disk I/O."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


class SarvamSTTService:
    """Async client for Sarvam Saaras v4 STT supporting English, Hindi, and Hinglish."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0))

    async def close(self) -> None:
        await self._client.aclose()

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "utterance.wav",
        content_type: str = "audio/wav",
        is_raw_pcm: bool = False,
        sample_rate: int = 16000,
        language_code: str = "unknown",
    ) -> dict[str, Any]:
        """Transcribe an audio utterance via Sarvam Saaras v4."""
        settings = get_settings()
        if not settings.sarvam_api_key.strip():
            raise RuntimeError("SARVAM_API_KEY is not configured.")
        if not audio_bytes:
            return {"transcript": "", "language_code": None, "empty": True}

        payload_bytes = (
            pcm16_to_wav_bytes(audio_bytes, sample_rate=sample_rate)
            if is_raw_pcm
            else audio_bytes
        )
        if is_raw_pcm:
            filename = "utterance.wav"
            content_type = "audio/wav"

        headers = {"api-subscription-key": settings.sarvam_api_key}
        data = {
            "model": settings.sarvam_stt_model,
            "mode": settings.sarvam_stt_mode,
        }
        if language_code and language_code != "unknown":
            data["language_code"] = language_code

        files = {"file": (filename, payload_bytes, content_type)}

        resp = await self._client.post(SARVAM_STT_URL, headers=headers, data=data, files=files)
        if resp.status_code >= 400:
            logger.error("Sarvam STT failed status=%s body=%s", resp.status_code, resp.text[:300])
            resp.raise_for_status()

        body = resp.json()
        transcript = (body.get("transcript") or "").strip()
        detected_lang = body.get("language_code")
        return {
            "transcript": transcript,
            "language_code": detected_lang,
            "empty": len(transcript) == 0,
        }


stt_service = SarvamSTTService()
