"""REST & WebSocket routes for Bumblebee conversational voice assistant."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import logging
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.core.config import get_settings
from app.database.repositories.repositories import get_or_create_profile
from app.database.session import SessionLocal
from app.voice.tts_service import tts_service
from app.voice.voice_session import voice_session_manager

logger = logging.getLogger("lumos.api.voice")

router = APIRouter(tags=["voice"])

_CUE_AUDIO_CACHE: OrderedDict[tuple[str, str, str], str] = OrderedDict()
_MAX_CUE_CACHE_ENTRIES = 64
_MAX_WS_AUDIO_BUFFER_BYTES = 10 * 1024 * 1024  # 10 MB safety cap


def _build_cue_texts(name: str) -> dict[str, str]:
    clean = (name or "Friend").strip() or "Friend"
    return {
        "attention_lost": f"Focus on your work, {clean}.",
        "person_absent": f"Hey {clean}, come back to your desk and focus.",
        "posture_slouch": f"Don't slouch, {clean}. Sit straight.",
        "posture_head_tilt": f"Keep your head straight, {clean}.",
        "posture_shoulder_tilt": f"Sit straight and level your shoulders, {clean}.",
        "posture_generic": f"Sit straight, {clean}.",
    }


class WakeRequest(BaseModel):
    device_id: str = "mobile-app"


class TextTurnRequest(BaseModel):
    session_id: str | None = None
    text: str


class PlaybackDoneRequest(BaseModel):
    session_id: str | None = None
    continue_listening: bool = True


class EndSessionRequest(BaseModel):
    session_id: str | None = None


@router.get("/api/v1/voice/status")
async def voice_status() -> dict[str, Any]:
    """Return current Bumblebee voice session and configuration readiness."""
    return voice_session_manager.get_status()


@router.get("/api/v1/voice/cues")
async def get_cached_voice_cues(name: str | None = None) -> dict[str, Any]:
    """Return pre-synthesized Bumblebee WAV cues for posture & attention (cached)."""
    settings = get_settings()
    if not name or not name.strip():
        with SessionLocal() as db:
            profile = get_or_create_profile(db)
            user_name = profile.name or "Friend"
    else:
        user_name = name.strip()

    speaker = settings.sarvam_tts_speaker
    texts = _build_cue_texts(user_name)
    cues: dict[str, str] = {}
    missing: list[tuple[str, str, tuple[str, str, str]]] = []

    for key, text in texts.items():
        cache_key = (key, user_name, speaker)
        if cache_key in _CUE_AUDIO_CACHE:
            _CUE_AUDIO_CACHE.move_to_end(cache_key)
            cues[key] = _CUE_AUDIO_CACHE[cache_key]
        else:
            missing.append((key, text, cache_key))

    if missing:
        async def _synth_one(key: str, text: str) -> tuple[str, str]:
            tts_res = await tts_service.synthesize(text, language_code="en-IN")
            return key, (tts_res.get("audio_base64") or "")

        results = await asyncio.gather(
            *(_synth_one(k, t) for k, t, _ in missing),
            return_exceptions=True,
        )
        for (key, _text, cache_key), res in zip(missing, results):
            if isinstance(res, BaseException):
                logger.warning("Failed to synthesize cue %s: %s", key, res)
                continue
            _, b64 = res
            if b64:
                _CUE_AUDIO_CACHE[cache_key] = b64
                if len(_CUE_AUDIO_CACHE) > _MAX_CUE_CACHE_ENTRIES:
                    _CUE_AUDIO_CACHE.popitem(last=False)
                cues[key] = b64

    return {
        "user_name": user_name,
        "speaker": speaker,
        "cues": cues,
    }


@router.post("/api/v1/voice/wake")
async def voice_wake(req: WakeRequest) -> dict[str, Any]:
    """Start a Bumblebee voice session after local wake-word detection."""
    session = await voice_session_manager.start_wake_session(device_id=req.device_id)
    return {
        "session_id": session.session_id,
        "voice_state": session.state.value,
        "orb_state": "LISTENING",
    }


@router.post("/api/v1/voice/utterance")
async def voice_utterance(
    audio: UploadFile = File(...),
    session_id: str | None = Form(default=None),
    is_raw_pcm: bool = Form(default=False),
    sample_rate: int = Form(default=16000),
) -> dict[str, Any]:
    """Upload one VAD-delimited utterance for STT -> DeepSeek+MCP -> TTS."""
    audio_bytes = await audio.read()
    return await voice_session_manager.process_utterance(
        session_id=session_id,
        audio_bytes=audio_bytes,
        filename=audio.filename or "utterance.wav",
        content_type=audio.content_type or "audio/wav",
        is_raw_pcm=is_raw_pcm,
        sample_rate=sample_rate,
    )


@router.post("/api/v1/voice/text")
async def voice_text_turn(req: TextTurnRequest) -> dict[str, Any]:
    """Run a text turn through DeepSeek+MCP+TTS (useful for testing or text fallback)."""
    return await voice_session_manager.process_utterance(
        session_id=req.session_id,
        text_override=req.text,
    )


@router.post("/api/v1/voice/playback_done")
async def voice_playback_done(req: PlaybackDoneRequest) -> dict[str, Any]:
    """Signal that mobile TTS playback completed; resumes LISTENING or ends session."""
    return await voice_session_manager.playback_done(
        session_id=req.session_id,
        continue_listening=req.continue_listening,
    )


@router.post("/api/v1/voice/end")
async def voice_end(req: EndSessionRequest) -> dict[str, Any]:
    """End/cancel the active Bumblebee voice session."""
    return await voice_session_manager.end_session(session_id=req.session_id)


@router.websocket("/ws/voice")
async def voice_websocket(websocket: WebSocket) -> None:
    """Bidirectional voice session WebSocket for mobile audio chunks & control."""
    await websocket.accept()
    audio_buffer = bytearray()
    session_id: str | None = None
    is_raw_pcm = False
    sample_rate = 16000

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            if "bytes" in message and message["bytes"] is not None:
                chunk = message["bytes"]
                if len(audio_buffer) + len(chunk) <= _MAX_WS_AUDIO_BUFFER_BYTES:
                    audio_buffer.extend(chunk)
                else:
                    logger.warning("Voice WS audio buffer limit reached; ignoring extra bytes")
                continue

            if "text" in message and message["text"] is not None:
                try:
                    data = json.loads(message["text"])
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue

                action = data.get("action")
                if action == "wake":
                    session = await voice_session_manager.start_wake_session(
                        device_id=str(data.get("device_id") or "mobile-app")
                    )
                    session_id = session.session_id
                    audio_buffer.clear()
                    await websocket.send_json(
                        {
                            "event": "wake_ack",
                            "session_id": session_id,
                            "state": session.state.value,
                        }
                    )
                elif action == "audio_config":
                    is_raw_pcm = bool(data.get("is_raw_pcm", False))
                    try:
                        parsed_sr = int(data.get("sample_rate", 16000))
                        sample_rate = max(8000, min(48000, parsed_sr))
                    except (TypeError, ValueError):
                        sample_rate = 16000
                elif action == "end_utterance":
                    chunk_bytes = bytes(audio_buffer)
                    audio_buffer.clear()
                    result = await voice_session_manager.process_utterance(
                        session_id=session_id or data.get("session_id"),
                        audio_bytes=chunk_bytes,
                        is_raw_pcm=is_raw_pcm,
                        sample_rate=sample_rate,
                    )
                    await websocket.send_json({"event": "utterance_result", **result})
                elif action == "text_turn":
                    result = await voice_session_manager.process_utterance(
                        session_id=session_id or data.get("session_id"),
                        text_override=str(data.get("text") or ""),
                    )
                    await websocket.send_json({"event": "utterance_result", **result})
                elif action == "playback_done":
                    res = await voice_session_manager.playback_done(
                        session_id=session_id or data.get("session_id"),
                        continue_listening=bool(data.get("continue_listening", True)),
                    )
                    await websocket.send_json({"event": "playback_done_ack", **res})
                elif action == "end":
                    res = await voice_session_manager.end_session(
                        session_id=session_id or data.get("session_id")
                    )
                    audio_buffer.clear()
                    await websocket.send_json({"event": "session_ended", **res})
    except WebSocketDisconnect:
        logger.info("Voice WebSocket disconnected session_id=%s", session_id)
    except Exception as exc:
        logger.exception("Voice WebSocket error: %s", exc)
    finally:
        if session_id:
            await voice_session_manager.end_session(session_id=session_id)
