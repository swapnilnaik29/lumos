"""Tests for Bumblebee voice state machine, MCP tools, and Sarvam integration."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
import sys
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.database.session import init_db
from app.main import create_app
from app.mcp.server import mcp_server
from app.mcp.tool_registry import (
    TOOL_FUNCTIONS,
    add_todo,
    cancel_timer,
    change_ui_theme,
    create_alarm,
    create_reminder,
    delete_alarm,
    delete_reminder,
    get_alarms,
    get_attention_analytics,
    get_current_datetime,
    get_current_posture_status,
    get_current_study_session,
    get_pomodoro_status,
    get_posture_analytics,
    get_posture_history,
    get_reminders,
    get_study_analytics,
    get_timer_stopwatch_status,
    get_todos,
    get_weather,
    mark_todo_complete,
    navigate_ui,
    pause_pomodoro,
    pause_stopwatch,
    pause_timer,
    remove_todo,
    reset_stopwatch,
    resume_pomodoro,
    resume_stopwatch,
    resume_timer,
    start_pomodoro,
    start_stopwatch,
    start_study_session,
    start_timer,
    stop_pomodoro,
    stop_study_session,
    update_alarm,
    update_reminder,
    update_todo,
)
from app.voice.stt_service import filter_background_noise_wav, pcm16_to_wav_bytes
from app.voice.voice_session import VoiceSessionManager, VoiceState


def test_mcp_server_registers_all_required_tools():
    expected = {
        "create_alarm",
        "get_alarms",
        "update_alarm",
        "delete_alarm",
        "create_reminder",
        "get_reminders",
        "update_reminder",
        "delete_reminder",
        "add_todo",
        "get_todos",
        "remove_todo",
        "mark_todo_complete",
        "update_todo",
        "start_study_session",
        "stop_study_session",
        "get_current_study_session",
        "get_study_analytics",
        "start_pomodoro",
        "pause_pomodoro",
        "resume_pomodoro",
        "stop_pomodoro",
        "get_pomodoro_status",
        "get_current_posture_status",
        "get_posture_analytics",
        "get_posture_history",
        "get_attention_analytics",
        "navigate_ui",
    }
    assert expected.issubset(set(TOOL_FUNCTIONS.keys()))
    tools = asyncio.run(mcp_server.list_tools())
    registered_names = {t.name for t in tools}
    assert expected.issubset(registered_names)


def test_mcp_productivity_and_session_tools_end_to_end():
    init_db()

    async def _run():
        # Alarms
        a = await create_alarm(label="Morning", time_hhmm="07:00")
        aid = a["alarm"]["id"]
        assert (await get_alarms())["count"] >= 1
        upd_a = await update_alarm(aid, enabled=False)
        assert upd_a["alarm"]["enabled"] is False
        assert (await delete_alarm(aid))["status"] == "deleted"

        # Reminders
        r = await create_reminder(title="Drink water", minutes_from_now=30)
        rid = r["reminder"]["id"]
        assert (await get_reminders())["count"] >= 1
        upd_r = await update_reminder(rid, completed=True)
        assert upd_r["reminder"]["completed"] is True
        assert (await delete_reminder(rid))["status"] == "deleted"

        # Todos (completing immediately deletes from active list & triggers 3s strike anim)
        t = await add_todo(title="Complete DSA assignment", priority="high")
        tid = t["todo"]["id"]
        assert (await get_todos())["count"] >= 1
        upd_t = await update_todo(tid, title="Complete DSA assignment v2")
        assert upd_t["todo"]["title"] == "Complete DSA assignment v2"
        done_res = await mark_todo_complete(tid, completed=True)
        assert done_res["status"] == "completed_and_deleted"
        assert all(item["id"] != tid for item in (await get_todos())["todos"])

        t2 = await add_todo(title="Temporary task", priority="low")
        assert (await remove_todo(t2["todo"]["id"]))["status"] == "deleted"

        # Minimal dynamic prompt context must NOT inject date/day/time
        from app.voice.conversation_service import build_dynamic_user_context

        ctx = build_dynamic_user_context()
        assert "LocalTime" not in ctx and "DaysLeftInMonth" not in ctx and "Day:" not in ctx

        # Study session & Pomodoro (including pause/resume)
        s = await start_study_session(session_type="simple")
        assert s["status"] == "started"
        cur = await get_current_study_session()
        assert cur["active"] is True
        assert (await stop_study_session())["status"] == "stopped"

        pomo = await start_pomodoro()
        assert pomo["status"] == "started"
        assert (await pause_pomodoro())["status"] == "paused"
        assert (await resume_pomodoro())["status"] == "resumed"
        p_status = await get_pomodoro_status()
        assert p_status["active"] is True
        assert (await stop_pomodoro())["status"] == "stopped"

        # Analytics & posture
        assert "posture_monitoring_enabled" in (await get_current_posture_status())
        assert "posture_correct_percent" in (await get_posture_analytics())
        assert "events" in (await get_posture_history())
        assert "attention_percent" in (await get_attention_analytics())
        assert "today_focused_seconds" in (await get_study_analytics())

        # UI Navigation, Theme, Weather, Datetime, Stopwatch & Timer
        nav = await navigate_ui(page="alarms", action="open")
        assert nav == {"status": "navigated", "page": "alarms", "action": "open"}
        assert (await change_ui_theme("winter"))["ui_theme"] == "winter"
        assert (await change_ui_theme("pastel"))["ui_theme"] == "pastel"
        assert "available" in (await get_weather())
        dt_info = await get_current_datetime()
        assert "days_left_in_month" in dt_info and "day_of_week" in dt_info

        sw = await start_stopwatch()
        assert sw["stopwatch"]["state"] == "running"
        assert (await pause_stopwatch())["stopwatch"]["state"] == "paused"
        assert (await resume_stopwatch())["stopwatch"]["state"] == "running"
        assert (await reset_stopwatch())["stopwatch"]["state"] == "idle"

        tm = await start_timer(duration_seconds=60, label="Tea")
        assert tm["timer"]["state"] == "running"
        assert (await pause_timer())["timer"]["state"] == "paused"
        assert (await resume_timer())["timer"]["state"] == "running"
        assert (await cancel_timer())["timer"]["state"] == "idle"
        assert "stopwatch" in (await get_timer_stopwatch_status())

    asyncio.run(_run())


def test_half_duplex_voice_session_and_sarvam_pipeline():
    init_db()
    mgr = VoiceSessionManager()
    wav_bytes = pcm16_to_wav_bytes(b"\x00\x01" * 800, sample_rate=16000)
    fake_tts_b64 = base64.b64encode(wav_bytes).decode("ascii")

    async def _run():
        sess = await mgr.start_wake_session(device_id="test-phone")
        assert sess.state == VoiceState.LISTENING

        with (
            patch(
                "app.voice.voice_session.stt_service.transcribe",
                new=AsyncMock(return_value={"transcript": "Show me alarms", "language_code": "en-IN", "empty": False}),
            ),
            patch(
                "app.voice.voice_session.conversation_service.generate_reply",
                new=AsyncMock(
                    return_value={
                        "reply_text": "Opening your alarms.",
                        "tools_used": ["navigate_ui"],
                        "history": [],
                    }
                ),
            ),
            patch(
                "app.voice.voice_session.tts_service.synthesize",
                new=AsyncMock(
                    return_value={
                        "audio_base64": fake_tts_b64,
                        "format": "wav",
                        "amplitude_envelope": [0.4, 0.7],
                    }
                ),
            ),
        ):
            res = await mgr.process_utterance(session_id=sess.session_id, audio_bytes=wav_bytes)
            assert res["transcript"] == "Show me alarms"
            assert res["response_text"] == "Opening your alarms."
            assert res["state"] == VoiceState.SPEAKING.value

            # Strict half-duplex: reject new utterance while SPEAKING
            blocked = await mgr.process_utterance(session_id=sess.session_id, audio_bytes=wav_bytes)
            assert "Half-duplex active" in blocked["error"]

        resumed = await mgr.playback_done(session_id=sess.session_id, continue_listening=True)
        assert resumed["state"] == VoiceState.LISTENING.value

        ended = await mgr.end_session(session_id=sess.session_id)
        assert ended["state"] == VoiceState.IDLE.value

    asyncio.run(_run())


def test_voice_rest_endpoints():
    app = create_app()
    with TestClient(app) as client:
        st = client.get("/api/v1/voice/status")
        assert st.status_code == 200
        assert st.json()["wake_word"] == "Bumblebee"

        wk = client.post("/api/v1/voice/wake", json={"device_id": "test-phone"})
        assert wk.status_code == 200
        sid = wk.json()["session_id"]

        end = client.post("/api/v1/voice/end", json={"session_id": sid})
        assert end.status_code == 200
        assert end.json()["active"] is False

        # LAN POST /swipe (0 -> left, 1 -> right)
        s0 = client.post("/swipe", json={"value": 0})
        assert s0.status_code == 200
        assert s0.json()["direction"] == "left"

        s1 = client.post("/swipe", content="1")
        assert s1.status_code == 200
        assert s1.json()["direction"] == "right"

        s_bad = client.post("/swipe", json={"value": 9})
        assert s_bad.status_code == 400

        # Cached posture/attention voice cues (synthesized once, then served from cache)
        mock_synth = AsyncMock(
            return_value={"audio_base64": base64.b64encode(b"RIFFtest").decode("ascii")}
        )
        with patch("app.api.routes.voice.tts_service.synthesize", new=mock_synth):
            c1 = client.get("/api/v1/voice/cues?name=Swapnil")
            assert c1.status_code == 200
            cues1 = c1.json()["cues"]
            assert "attention_lost" in cues1 and "posture_slouch" in cues1
            first_calls = mock_synth.await_count

            c2 = client.get("/api/v1/voice/cues?name=Swapnil")
            assert c2.status_code == 200
            assert mock_synth.await_count == first_calls  # 0 extra TTS calls on cache hit


def test_stt_noise_gate_rejects_faint_noise_and_keeps_loud_speech():
    import struct

    # Faint background noise (amplitude ~100) -> rejected
    faint_pcm = struct.pack("<" + "h" * 4000, *([100, -100] * 2000))
    _, ok_faint = filter_background_noise_wav(pcm16_to_wav_bytes(faint_pcm))
    assert ok_faint is False

    # Reasonably loud main speaker (amplitude ~6000) -> accepted & cleaned
    loud_pcm = struct.pack("<" + "h" * 4000, *([6000, -6000] * 2000))
    cleaned, ok_loud = filter_background_noise_wav(pcm16_to_wav_bytes(loud_pcm))
    assert ok_loud is True
    assert len(cleaned) > 44


def test_openai_schemas_match_tool_functions_and_input_validation():
    from app.mcp.tool_registry import OPENAI_TOOL_SCHEMAS

    schema_names = {s["function"]["name"] for s in OPENAI_TOOL_SCHEMAS}
    assert schema_names == set(TOOL_FUNCTIONS.keys())

    async def _run():
        assert "error" in (await create_alarm(label="Bad", time_hhmm="25:99"))
        assert "error" in (await create_reminder(title="Bad", time_hhmm="invalid"))
        assert "error" in (await create_reminder(title="Bad", remind_at_iso="not-a-date"))
        assert "error" in (await add_todo(title="Bad", due_at_iso="not-a-date"))

    asyncio.run(_run())


def test_tts_envelope_numpy_and_client_recreation():
    import struct
    from app.voice.stt_service import SarvamSTTService
    from app.voice.tts_service import SarvamTTSService, _compute_wav_amplitude_envelope

    loud_pcm = struct.pack("<" + "h" * 2000, *([6000, -6000] * 1000))
    env = _compute_wav_amplitude_envelope(pcm16_to_wav_bytes(loud_pcm), slices=8)
    assert len(env) == 8
    assert all(0.0 <= v <= 1.0 for v in env)
    assert max(env) > 0.5

    async def _run():
        stt = SarvamSTTService()
        tts = SarvamTTSService()
        c1 = stt._get_client()
        t1 = tts._get_client()
        await stt.close()
        await tts.close()
        c2 = stt._get_client()
        t2 = tts._get_client()
        assert c2 is not c1 and not c2.is_closed
        assert t2 is not t1 and not t2.is_closed
        await stt.close()
        await tts.close()

    asyncio.run(_run())


def test_voice_session_non_blocking_half_duplex_and_cancellation():
    mgr = VoiceSessionManager()
    wav_bytes = pcm16_to_wav_bytes(b"\x00\x01" * 800, sample_rate=16000)

    async def _run():
        sess = await mgr.start_wake_session(device_id="test-phone")
        stt_started = asyncio.Event()
        release_stt = asyncio.Event()

        async def slow_stt(**_kwargs):
            stt_started.set()
            await release_stt.wait()
            return {"transcript": "Hello", "language_code": "en-IN", "empty": False}

        with patch("app.voice.voice_session.stt_service.transcribe", side_effect=slow_stt):
            first_task = asyncio.create_task(
                mgr.process_utterance(session_id=sess.session_id, audio_bytes=wav_bytes)
            )
            await asyncio.wait_for(stt_started.wait(), timeout=2.0)

            # Concurrent utterance must immediately return Half-duplex error without blocking on STT
            second = await asyncio.wait_for(
                mgr.process_utterance(session_id=sess.session_id, audio_bytes=wav_bytes),
                timeout=1.0,
            )
            assert "Half-duplex active" in second["error"]

            # end_session must immediately cancel without waiting for slow_stt
            ended = await asyncio.wait_for(mgr.end_session(session_id=sess.session_id), timeout=1.0)
            assert ended["active"] is False

            release_stt.set()
            first_res = await asyncio.wait_for(first_task, timeout=2.0)
            assert first_res.get("cancelled") is True

    asyncio.run(_run())
