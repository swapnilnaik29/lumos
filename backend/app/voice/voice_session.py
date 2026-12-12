"""Half-duplex Bumblebee voice session state machine and Raspberry Pi orb sync."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import logging
import re
from typing import Any
import uuid

from app.core.config import get_settings
from app.services.synchronization.ws_manager import ws_manager
from app.voice.conversation_service import conversation_service
from app.voice.stt_service import stt_service
from app.voice.tts_service import tts_service

logger = logging.getLogger("lumos.voice.session")


class VoiceState(str, Enum):
    IDLE = "IDLE"
    WAKE_DETECTED = "WAKE_DETECTED"
    LISTENING = "LISTENING"
    PROCESSING_STT = "PROCESSING_STT"
    THINKING = "THINKING"
    EXECUTING_TOOL = "EXECUTING_TOOL"
    SPEAKING = "SPEAKING"
    SESSION_END = "SESSION_END"


def _voice_to_orb_state(state: VoiceState) -> str:
    mapping = {
        VoiceState.IDLE: "IDLE",
        VoiceState.WAKE_DETECTED: "WAKE",
        VoiceState.LISTENING: "LISTENING",
        VoiceState.PROCESSING_STT: "THINKING",
        VoiceState.THINKING: "THINKING",
        VoiceState.EXECUTING_TOOL: "TOOL_EXECUTION",
        VoiceState.SPEAKING: "SPEAKING",
        VoiceState.SESSION_END: "IDLE_AFTER_RESPONSE",
    }
    return mapping.get(state, "IDLE")


@dataclass
class VoiceSession:
    session_id: str
    device_id: str
    state: VoiceState = VoiceState.IDLE
    history: list[dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    cancelled: bool = False


class VoiceSessionManager:
    """Enforces strict half-duplex voice turns and synchronizes Pygame orb state."""

    def __init__(self) -> None:
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None
        self._active_session: VoiceSession | None = None

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    @staticmethod
    def _is_expired(session: VoiceSession) -> bool:
        timeout = max(5, int(get_settings().conversation_timeout_seconds))
        age = (datetime.now(timezone.utc) - session.last_activity_at).total_seconds()
        return age > timeout

    async def _set_state(
        self,
        session: VoiceSession,
        new_state: VoiceState,
        amplitude: float = 0.0,
        extra: dict[str, Any] | None = None,
    ) -> None:
        session.state = new_state
        session.last_activity_at = datetime.now(timezone.utc)
        payload: dict[str, Any] = {
            "session_id": session.session_id,
            "voice_state": new_state.value,
            "orb_state": _voice_to_orb_state(new_state),
            "amplitude": amplitude,
        }
        if extra:
            payload.update(extra)
        await ws_manager.broadcast("orb_state", payload, channels=["display", "app"])

    def get_status(self) -> dict[str, Any]:
        s = self._active_session
        settings = get_settings()
        return {
            "active": s is not None and s.state not in {VoiceState.IDLE, VoiceState.SESSION_END},
            "session_id": s.session_id if s else None,
            "device_id": s.device_id if s else None,
            "voice_state": s.state.value if s else VoiceState.IDLE.value,
            "orb_state": _voice_to_orb_state(s.state) if s else "IDLE",
            "half_duplex": settings.half_duplex,
            "wake_word": settings.wake_word,
            "vad_silence_timeout_ms": settings.vad_silence_timeout_ms,
            "sarvam_configured": bool(settings.sarvam_api_key.strip()),
        }

    async def start_wake_session(self, device_id: str = "mobile-app") -> VoiceSession:
        """Activate Bumblebee after local wake-word detection on the mobile device."""
        async with self._get_lock():
            if self._active_session is not None:
                self._active_session.cancelled = True
            session = VoiceSession(session_id=str(uuid.uuid4()), device_id=device_id)
            self._active_session = session
            await self._set_state(session, VoiceState.WAKE_DETECTED)
            await asyncio.sleep(0.05)
            if not session.cancelled and self._active_session is session:
                await self._set_state(session, VoiceState.LISTENING)
            logger.info("Wake session started id=%s device=%s", session.session_id, device_id)
            return session

    async def process_utterance(
        self,
        session_id: str | None,
        audio_bytes: bytes | None = None,
        text_override: str | None = None,
        filename: str = "utterance.wav",
        content_type: str = "audio/wav",
        is_raw_pcm: bool = False,
        sample_rate: int = 16000,
    ) -> dict[str, Any]:
        """Process one complete user utterance in strict half-duplex without holding lock during I/O."""
        lock = self._get_lock()
        transcript = (text_override or "").strip()
        detected_lang: str | None = None

        async with lock:
            session = self._active_session
            if (
                session is not None
                and session.state in {VoiceState.LISTENING, VoiceState.SPEAKING}
                and self._is_expired(session)
            ):
                logger.info("Expiring stale voice session id=%s state=%s", session.session_id, session.state.value)
                session.cancelled = True
                self._active_session = None
                session = None

            if session is None or (session_id and session.session_id != session_id):
                session = VoiceSession(
                    session_id=session_id or str(uuid.uuid4()),
                    device_id="mobile-app",
                    state=VoiceState.LISTENING,
                )
                self._active_session = session

            # Half-duplex guard: do not accept mic audio while PROCESSING_STT/THINKING/EXECUTING_TOOL/SPEAKING
            if session.state in {
                VoiceState.PROCESSING_STT,
                VoiceState.THINKING,
                VoiceState.EXECUTING_TOOL,
                VoiceState.SPEAKING,
            }:
                return {
                    "error": f"Half-duplex active: cannot accept utterance during {session.state.value}",
                    "state": session.state.value,
                    "session_id": session.session_id,
                }

            if not transcript:
                if not audio_bytes:
                    await self._set_state(session, VoiceState.LISTENING)
                    return {
                        "session_id": session.session_id,
                        "empty": True,
                        "transcript": "",
                        "response_text": "",
                        "audio_base64": "",
                        "state": VoiceState.LISTENING.value,
                    }
                await self._set_state(session, VoiceState.PROCESSING_STT)
            else:
                await self._set_state(session, VoiceState.THINKING)

            history_snapshot = list(session.history)

        # --- Step 1: STT (network I/O performed outside lock so cancel/half-duplex checks never block) ---
        if not transcript:
            try:
                stt_res = await stt_service.transcribe(
                    audio_bytes=audio_bytes or b"",
                    filename=filename,
                    content_type=content_type,
                    is_raw_pcm=is_raw_pcm,
                    sample_rate=sample_rate,
                )
            except Exception as exc:
                logger.exception("STT failed")
                async with lock:
                    if not session.cancelled and self._active_session is session:
                        await self._set_state(session, VoiceState.LISTENING)
                return {
                    "session_id": session.session_id,
                    "error": f"STT error: {exc}",
                    "state": VoiceState.LISTENING.value,
                }

            async with lock:
                if session.cancelled or self._active_session is not session:
                    return {"session_id": session.session_id, "cancelled": True, "state": VoiceState.IDLE.value}
                transcript = stt_res.get("transcript", "")
                detected_lang = stt_res.get("language_code")
                if not transcript:
                    await self._set_state(session, VoiceState.LISTENING)
                    return {
                        "session_id": session.session_id,
                        "empty": True,
                        "transcript": "",
                        "response_text": "",
                        "audio_base64": "",
                        "state": VoiceState.LISTENING.value,
                    }
                await self._set_state(session, VoiceState.THINKING)

        if session.cancelled or self._active_session is not session:
            return {"session_id": session.session_id, "cancelled": True, "state": VoiceState.IDLE.value}

        goodbye_match = bool(
            re.search(
                r"\b(bye|goodbye|good bye|see you|exit|turn off|go to sleep|that's all|nothing else)\b",
                transcript.lower(),
            )
        )
        if goodbye_match and len(transcript.split()) <= 5:
            reply_text = "Bye! Call me whenever you need me."
            tools_used: list[str] = []
            tts_res: dict[str, Any] = {"audio_base64": "", "format": "wav", "amplitude_envelope": []}
            try:
                tts_res = await tts_service.synthesize(reply_text, language_code=detected_lang)
            except Exception as exc:
                logger.warning("TTS synthesis failed on goodbye: %s", exc)
            envelope = tts_res.get("amplitude_envelope") or [0.45]
            async with lock:
                if session.cancelled or self._active_session is not session:
                    return {"session_id": session.session_id, "cancelled": True, "state": VoiceState.IDLE.value}
                await self._set_state(
                    session,
                    VoiceState.SPEAKING,
                    amplitude=max(envelope),
                    extra={"amplitude_envelope": envelope},
                )
            return {
                "session_id": session.session_id,
                "empty": False,
                "end_conversation": True,
                "transcript": transcript,
                "response_text": reply_text,
                "tools_used": tools_used,
                "audio_base64": tts_res.get("audio_base64", ""),
                "audio_format": tts_res.get("format", "wav"),
                "amplitude_envelope": envelope,
                "state": VoiceState.SPEAKING.value,
            }

        async def _on_tool_start(tool_name: str) -> None:
            async with lock:
                if not session.cancelled and self._active_session is session:
                    await self._set_state(session, VoiceState.EXECUTING_TOOL, extra={"tool": tool_name})

        async def _on_tool_end(_tool_name: str) -> None:
            async with lock:
                if not session.cancelled and self._active_session is session:
                    await self._set_state(session, VoiceState.THINKING)

        # --- Step 2: LLM + MCP Tools (outside lock) ---
        new_history: list[dict[str, Any]] | None = None
        try:
            conv_res = await conversation_service.generate_reply(
                user_text=transcript,
                history=history_snapshot,
                on_tool_start=_on_tool_start,
                on_tool_end=_on_tool_end,
            )
            new_history = conv_res["history"]
            reply_text = conv_res["reply_text"]
            tools_used = conv_res["tools_used"]
        except Exception:
            logger.exception("DeepSeek conversation failed")
            reply_text = "Sorry, I had trouble reaching my brain just now. Try again in a moment."
            tools_used = []

        if session.cancelled or self._active_session is not session:
            return {"session_id": session.session_id, "cancelled": True, "state": VoiceState.IDLE.value}

        # --- Step 3: TTS (outside lock) ---
        tts_res = {"audio_base64": "", "format": "wav", "amplitude_envelope": []}
        try:
            tts_res = await tts_service.synthesize(reply_text, language_code=detected_lang)
        except Exception as exc:
            logger.warning("TTS synthesis failed (returning text only): %s", exc)

        envelope = tts_res.get("amplitude_envelope") or [0.55]
        peak_amp = max(envelope) if envelope else 0.55

        async with lock:
            if session.cancelled or self._active_session is not session:
                return {"session_id": session.session_id, "cancelled": True, "state": VoiceState.IDLE.value}
            if new_history is not None:
                session.history = new_history
            await self._set_state(
                session,
                VoiceState.SPEAKING,
                amplitude=peak_amp,
                extra={"amplitude_envelope": envelope},
            )

        end_conv = goodbye_match or any(
            t in {"start_study_session", "start_pomodoro"} for t in tools_used
        )

        return {
            "session_id": session.session_id,
            "empty": False,
            "end_conversation": end_conv,
            "transcript": transcript,
            "response_text": reply_text,
            "tools_used": tools_used,
            "audio_base64": tts_res.get("audio_base64", ""),
            "audio_format": tts_res.get("format", "wav"),
            "amplitude_envelope": envelope,
            "state": VoiceState.SPEAKING.value,
        }

    async def playback_done(self, session_id: str | None = None, continue_listening: bool = True) -> dict[str, Any]:
        """Called by mobile after TTS audio playback completes to resume LISTENING or end."""
        async with self._get_lock():
            session = self._active_session
            if session is None or (session_id and session.session_id != session_id):
                return {"active": False, "state": VoiceState.IDLE.value}
            if continue_listening and not session.cancelled:
                await self._set_state(session, VoiceState.LISTENING)
                return {"active": True, "session_id": session.session_id, "state": VoiceState.LISTENING.value}
            await self._set_state(session, VoiceState.SESSION_END)
            self._active_session = None
            await ws_manager.broadcast(
                "orb_state",
                {"session_id": session.session_id, "voice_state": "IDLE", "orb_state": "IDLE", "amplitude": 0.0},
                channels=["display", "app"],
            )
            return {"active": False, "session_id": session.session_id, "state": VoiceState.IDLE.value}

    async def end_session(self, session_id: str | None = None) -> dict[str, Any]:
        """Cancel and close the active Bumblebee voice session."""
        async with self._get_lock():
            session = self._active_session
            if session is None or (session_id and session.session_id != session_id):
                await ws_manager.broadcast(
                    "orb_state",
                    {"voice_state": "IDLE", "orb_state": "IDLE", "amplitude": 0.0},
                    channels=["display", "app"],
                )
                return {"active": False, "state": VoiceState.IDLE.value}
            session.cancelled = True
            await self._set_state(session, VoiceState.SESSION_END)
            self._active_session = None
            await ws_manager.broadcast(
                "orb_state",
                {"session_id": session.session_id, "voice_state": "IDLE", "orb_state": "IDLE", "amplitude": 0.0},
                channels=["display", "app"],
            )
            logger.info("Voice session ended id=%s", session.session_id)
            return {"active": False, "session_id": session.session_id, "state": VoiceState.IDLE.value}


voice_session_manager = VoiceSessionManager()
