"""Sarvam Saaras v4 Speech-to-Text (STT) service."""

from __future__ import annotations

import io
import logging
import wave
from typing import Any

import httpx
import numpy as np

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


def filter_background_noise_wav(wav_bytes: bytes) -> tuple[bytes, bool]:
    """Remove DC rumble & attenuate quiet background noise in 16-bit PCM WAV.

    Returns (cleaned_wav_bytes, has_loud_speech). If no reasonably loud speech
    is present, returns (wav_bytes, False) so we skip STT cleanly.
    """
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if sampwidth != 2 or not frames:
            return wav_bytes, True

        samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
        if samples.size < int(framerate * 0.15):
            return wav_bytes, False

        # 1. Remove DC offset
        samples = samples - np.mean(samples)

        # 2. Check if main speaker is reasonably loud (reject faint background noise)
        peak = float(np.max(np.abs(samples)))
        top_rms = float(np.sqrt(np.mean(np.square(np.sort(np.abs(samples))[-max(1, samples.size // 10) :]))))
        if peak < 1800.0 or top_rms < 650.0:
            return wav_bytes, False

        # 3. Frame-wise soft noise gate (20ms windows) to suppress background hum between words
        win = max(1, int(framerate * 0.02) * n_channels)
        pad = (-samples.size) % win
        padded = np.pad(samples, (0, pad)) if pad else samples
        blocks = padded.reshape(-1, win)
        block_rms = np.sqrt(np.mean(np.square(blocks), axis=1))
        noise_thresh = max(320.0, top_rms * 0.18)
        gains = np.where(block_rms >= noise_thresh, 1.0, 0.12)[:, None]
        cleaned = (blocks * gains).reshape(-1)[: samples.size]
        cleaned_i16 = np.clip(cleaned, -32767.0, 32767.0).astype(np.int16)

        out = io.BytesIO()
        with wave.open(out, "wb") as wf:
            wf.setnchannels(n_channels)
            wf.setsampwidth(2)
            wf.setframerate(framerate)
            wf.writeframes(cleaned_i16.tobytes())
        return out.getvalue(), True
    except Exception:
        return wav_bytes, True


class SarvamSTTService:
    """Async client for Sarvam Saaras v4 STT supporting English, Hindi, and Hinglish."""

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

        if filename.lower().endswith(".wav") or content_type == "audio/wav":
            payload_bytes, has_loud_speech = filter_background_noise_wav(payload_bytes)
            if not has_loud_speech:
                return {"transcript": "", "language_code": None, "empty": True}

        headers = {"api-subscription-key": settings.sarvam_api_key}
        data = {
            "model": settings.sarvam_stt_model,
            "mode": settings.sarvam_stt_mode,
        }
        if language_code and language_code != "unknown":
            data["language_code"] = language_code

        files = {"file": (filename, payload_bytes, content_type)}

        resp = await self._get_client().post(SARVAM_STT_URL, headers=headers, data=data, files=files)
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
