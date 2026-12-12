"""Automated tests for LUMOS backend core logic, APIs, modes, and recovery."""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.repositories.repositories import (  # noqa: E402
    get_or_create_default_device,
    get_or_create_profile,
    recover_interrupted_sessions,
)
from app.database.session import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.models import Device, StudySession  # noqa: E402
from app.services.camera.ingestion import CameraIngestionService  # noqa: E402
from app.services.devices.service import compute_device_status  # noqa: E402
from app.services.gestures.detector import GestureDetector  # noqa: E402
from app.services.sessions.engine import SessionFocusEngine  # noqa: E402


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_lumos.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    get_or_create_profile(db)
    get_or_create_default_device(db)
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "api_test.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    with TestingSessionLocal() as db:
        get_or_create_profile(db)
        get_or_create_default_device(db)

    with TestClient(app) as tc:
        yield tc

    engine.dispose()


def test_health_and_display_state(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
    assert data["inference_device"] in ("cpu", "cuda")

    disp = client.get("/api/display/state")
    assert disp.status_code == 200
    assert disp.json()["mode"] == "normal"


def test_qr_pairing_and_reset(client: TestClient) -> None:
    qr_resp = client.get("/api/device/pairing/qr")
    assert qr_resp.status_code == 200
    qr = qr_resp.json()
    assert qr["registered"] is False
    payload = json.loads(qr["qr_payload"])

    pair_resp = client.post(
        "/api/device/pair",
        json={
            "device_id": payload["device_id"],
            "pairing_token": payload["pairing_token"],
            "user_name": "Swapnil",
        },
    )
    assert pair_resp.status_code == 200
    assert pair_resp.json()["registered"] is True

    prof = client.get("/api/profile").json()
    assert prof["name"] == "Swapnil"

    reset_resp = client.post("/api/device/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["registered"] is False


def test_camera_latest_frame_drops_stale() -> None:
    svc = CameraIngestionService(max_queue_size=1)
    img = np.zeros((120, 160, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    jpeg = buf.tobytes()

    acc1, drop1 = svc.ingest_jpeg(jpeg, "cam-test", 1, 100.0)
    assert acc1 is True and drop1 is False

    # 2nd frame arrives before 1st is consumed -> stale frame 1 is dropped, latest (2) is kept
    acc2, drop2 = svc.ingest_jpeg(jpeg, "cam-test", 2, 100.1)
    assert acc2 is True and drop2 is True

    pkt = svc.pop_next(timeout=0.1)
    assert pkt is not None and pkt.sequence == 2
    assert svc.pop_next(timeout=0.05) is None


def test_camera_frame_http_endpoint(client: TestClient) -> None:
    img = np.zeros((120, 160, 3), dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    resp = client.post(
        "/api/v1/camera/frame",
        data={"device_id": "laptop-cam-01", "sequence": "42", "timestamp": "1234.5"},
        files={"frame": ("frame.jpg", io.BytesIO(buf.tobytes()), "image/jpeg")},
    )
    assert resp.status_code == 200
    assert resp.json()["accepted"] is True
    assert resp.json()["sequence"] == 42


def test_focus_gate_and_gesture_mode_restrictions(db_session) -> None:
    eng = SessionFocusEngine()

    # Normal mode: posture gesture allowed
    ok, _, enabled = eng.apply_posture_gesture(db_session, enable=False)
    assert ok is True
    assert enabled is False
    assert eng.get_effective_posture_enabled(db_session) is False

    # Normal mode: fist toggle flips False -> True
    ok_tog, _, enabled_tog = eng.apply_posture_gesture(db_session, enable=None)
    assert ok_tog is True
    assert enabled_tog is True

    # Start Study mode -> posture forced ON, gesture rejected
    eng.start_session(db_session, session_type="simple")
    assert eng.get_mode() == "study"
    assert eng.get_effective_posture_enabled(db_session) is True

    ok_in_study, reason, _ = eng.apply_posture_gesture(db_session, enable=False)
    assert ok_in_study is False
    assert "rejected" in reason

    # Focus gate requires all 4 conditions; unknown/absent pauses focus
    eng.process_vision_observation(
        db=db_session,
        present=True,
        posture_state="incorrect",
        posture_reason="head_tilt",
        posture_quality=0.4,
        attention_state="attentive",
        attention_reason=None,
        inference_ms=12.0,
    )
    state = eng.get_current_state(db_session)
    assert state["focus_active"] is False
    assert "posture_incorrect" in (state["pause_reason"] or "")

    # Now all 4 conditions pass -> focus_active becomes True
    eng.process_vision_observation(
        db=db_session,
        present=True,
        posture_state="correct",
        posture_reason=None,
        posture_quality=0.95,
        attention_state="attentive",
        attention_reason=None,
        inference_ms=11.0,
    )
    state = eng.get_current_state(db_session)
    assert state["focus_active"] is True
    assert state["pause_reason"] is None

    eng.stop_session(db_session)
    assert eng.get_mode() == "normal"


def test_admin_distinguishes_enabled_from_connected(db_session) -> None:
    device = Device(
        device_id="disp-99",
        name="Test Display",
        device_type="display",
        registered=True,
        admin_enabled=True,
        last_heartbeat_at=datetime.now(timezone.utc) - timedelta(seconds=120),
    )
    db_session.add(device)
    db_session.commit()

    status = compute_device_status(device)
    assert status["admin_enabled"] is True
    assert status["connected"] is False


def test_restart_recovery_does_not_resume_active_sessions(db_session) -> None:
    sess = StudySession(
        session_type="simple",
        status="active",
        started_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    db_session.add(sess)
    db_session.commit()

    recovered = recover_interrupted_sessions(db_session)
    assert recovered == 1
    db_session.refresh(sess)
    assert sess.status == "interrupted_by_restart"
    assert sess.ended_at is not None


def test_tasks_alarms_reminders_weather_crud(client: TestClient) -> None:
    t = client.post("/api/tasks", json={"title": "Finish Physics", "priority": "high"})
    assert t.status_code == 201
    tid = t.json()["id"]
    assert client.put(f"/api/tasks/{tid}", json={"completed": True}).json()["completed"] is True

    a = client.post("/api/alarms", json={"label": "Morning", "time_hhmm": "07:00", "enabled": True})
    assert a.status_code == 201

    r = client.post(
        "/api/reminders",
        json={"title": "Drink water", "remind_at": datetime.now(timezone.utc).isoformat()},
    )
    assert r.status_code == 201

    w = client.put(
        "/api/weather",
        json={"location_name": "Pune", "temperature_c": 26.5, "condition": "Clear"},
    )
    assert w.status_code == 200
    assert w.json()["location_name"] == "Pune"


def test_palm_requires_05s_arming_and_zone_crossing_swipe() -> None:
    class Pt:
        def __init__(self, x: float, y: float) -> None:
            self.x = x
            self.y = y

    def make_open_palm(cx: float, cy: float) -> list[Pt]:
        pts = [Pt(cx, cy) for _ in range(21)]
        pts[0] = Pt(cx, cy + 0.15)  # wrist
        pts[9] = Pt(cx, cy)         # middle_mcp
        for pip_idx, tip_idx in [(6, 8), (10, 12), (14, 16), (18, 20)]:
            pts[pip_idx] = Pt(cx, cy - 0.05)
            pts[tip_idx] = Pt(cx, cy - 0.18)
        return pts

    def make_hand_phone(cx: float, cy: float) -> list[Pt]:
        pts = [Pt(cx, cy) for _ in range(21)]
        pts[0] = Pt(cx, cy + 0.15)    # wrist
        pts[17] = Pt(cx + 0.06, cy)   # pinky_mcp
        pts[3] = Pt(cx - 0.04, cy - 0.02)
        pts[4] = Pt(cx - 0.14, cy - 0.08)  # thumb extended
        for pip_idx, tip_idx in [(6, 8), (10, 12), (14, 16)]:
            pts[pip_idx] = Pt(cx, cy + 0.02)
            pts[tip_idx] = Pt(cx, cy + 0.06)  # curled near wrist
        pts[18] = Pt(cx + 0.06, cy - 0.04)
        pts[20] = Pt(cx + 0.10, cy - 0.16)  # pinky extended
        return pts

    det = GestureDetector(palm_arm_seconds=0.5, swipe_min_delta=0.09, swipe_cooldown_seconds=1.0)
    # Movement before 0.5s must NOT trigger a swipe
    assert det.update(make_open_palm(0.75, 0.5), now_mono=10.0) is None
    assert det.update(make_open_palm(0.25, 0.5), now_mono=10.4) is None

    # After 0.5s hold (t >= 10.5), zone-crossing Right -> Left triggers swipe_right
    assert det.update(make_open_palm(0.75, 0.5), now_mono=10.6) is None
    ev = det.update(make_open_palm(0.25, 0.5), now_mono=10.75)
    assert ev is not None
    assert ev.name == "swipe_right"

    # Hand phone (shaka) gesture after 0.15s dwell triggers hand_phone
    assert det.update(make_hand_phone(0.5, 0.5), now_mono=12.0) is None
    ev_phone = det.update(make_hand_phone(0.5, 0.5), now_mono=12.18)
    assert ev_phone is not None
    assert ev_phone.name == "hand_phone"


def test_nice_sign_gesture_and_no_namaste() -> None:
    class Pt:
        def __init__(self, x: float, y: float) -> None:
            self.x = x
            self.y = y

    def make_nice_sign(cx: float, cy: float) -> list[Pt]:
        pts = [Pt(cx, cy) for _ in range(21)]
        pts[0] = Pt(cx, cy + 0.15)  # wrist
        pts[9] = Pt(cx, cy)         # middle_mcp
        pts[4] = Pt(cx - 0.03, cy - 0.04)  # thumb tip touches index tip
        pts[8] = Pt(cx - 0.02, cy - 0.04)
        for pip_idx, tip_idx in [(10, 12), (14, 16), (18, 20)]:
            pts[pip_idx] = Pt(cx + 0.02, cy - 0.04)
            pts[tip_idx] = Pt(cx + 0.04, cy - 0.17)
        return pts

    def make_upright_palm(cx: float, cy: float) -> list[Pt]:
        pts = [Pt(cx, cy) for _ in range(21)]
        pts[0] = Pt(cx, cy + 0.15)
        pts[8] = Pt(cx, cy - 0.14)
        pts[12] = Pt(cx, cy - 0.16)
        return pts

    det = GestureDetector()

    # Nice sign 👌 after 0.15s dwell
    assert det.update(make_nice_sign(0.5, 0.5), now_mono=20.0) is None
    ev_nice = det.update(make_nice_sign(0.5, 0.5), now_mono=20.18)
    assert ev_nice is not None
    assert ev_nice.name == "nice_sign"

    # Two upright palms no longer emit namaste
    h1 = make_upright_palm(0.49, 0.5)
    h2 = make_upright_palm(0.51, 0.5)
    assert det.update_hands([h1, h2], now_mono=22.0) is None
    assert det.update_hands([h1, h2], now_mono=22.5) is None


def test_delete_session_and_clear_history(client: TestClient) -> None:
    s1 = client.post("/api/sessions/start", json={"session_type": "simple"}).json()
    client.post("/api/sessions/stop")
    s2 = client.post("/api/sessions/start", json={"session_type": "simple"}).json()
    client.post("/api/sessions/stop")

    hist = client.get("/api/sessions/history").json()
    assert len(hist) == 2

    del_one = client.delete(f"/api/sessions/{s1['id']}")
    assert del_one.status_code == 200
    assert del_one.json()["deleted"] is True

    hist_after_one = client.get("/api/sessions/history").json()
    assert len(hist_after_one) == 1
    assert hist_after_one[0]["id"] == s2["id"]

    clear_all = client.delete("/api/sessions")
    assert clear_all.status_code == 200
    assert clear_all.json()["deleted_sessions"] == 1
    assert client.get("/api/sessions/history").json() == []


def test_ui_theme_sync_and_camera_latest_jpeg(client: TestClient) -> None:
    resp = client.put("/api/profile", json={"ui_theme": "winter"})
    assert resp.status_code == 200
    assert resp.json()["ui_theme"] == "winter"

    disp = client.get("/api/display/state")
    assert disp.status_code == 200
    assert disp.json()["ui_theme"] == "winter"

    img = np.zeros((120, 160, 3), dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    client.post(
        "/api/v1/camera/frame",
        data={"device_id": "cam-01", "sequence": "1", "timestamp": "1.0"},
        files={"frame": ("frame.jpg", io.BytesIO(buf.tobytes()), "image/jpeg")},
    )
    jpg_resp = client.get("/api/v1/camera/latest.jpg")
    assert jpg_resp.status_code == 200
    assert jpg_resp.headers["content-type"] == "image/jpeg"


def test_input_validation_and_canonical_ports(client: TestClient) -> None:
    from app.core.config import get_settings

    settings = get_settings()
    assert settings.port == 8000
    assert settings.camera_udp_port == 8001
    assert settings.camera_stream_port == 8002
    assert settings.camera_rotate_180 == "esp32"
    assert settings.camera_frame_queue_size == 4
    assert settings.vision_model_cache_dir == ".cache/mediapipe"
    assert settings.vision_auto_download_models is True
    assert settings.attention_gap_tolerance_seconds == 1.0

    # Whitespace-only values rejected with 422
    assert client.put("/api/profile", json={"name": "   "}).status_code == 422
    assert client.post("/api/tasks", json={"title": "   "}).status_code == 422
    assert client.post("/api/alarms", json={"label": "   ", "time_hhmm": "07:00"}).status_code == 422

    # Invalid 24-hour alarm time rejected
    assert client.post("/api/alarms", json={"label": "Bad", "time_hhmm": "25:99"}).status_code == 422

    # Non-positive countdown timer rejected
    assert client.post("/api/v1/desk-timer/timer/start", json={"duration_seconds": 0}).status_code == 422
    assert client.post("/api/v1/desk-timer/timer/start", json={"duration_seconds": -5}).status_code == 422

    # Booleans rejected on /swipe
    assert client.post("/swipe", json={"value": True}).status_code == 400
    assert client.post("/swipe", json={"value": False}).status_code == 400


def test_websocket_admin_and_display_snapshots(client: TestClient) -> None:
    with client.websocket_connect("/ws/admin") as ws_admin:
        first = ws_admin.receive_json()
        assert first["event_type"] == "devices_snapshot"
        assert "devices" in first["payload"]

        ws_admin.send_json({"action": "request_snapshot"})
        second = ws_admin.receive_json()
        assert second["event_type"] == "devices_snapshot"
        assert "devices" in second["payload"]

        ws_admin.send_json({"action": "ping"})
        pong = ws_admin.receive_json()
        assert pong["event_type"] == "pong"

    with client.websocket_connect("/ws/display") as ws_disp:
        snap = ws_disp.receive_json()
        assert snap["event_type"] == "state_snapshot"
        assert "desk_timer" in snap["payload"]


def test_session_engine_recovers_after_interval_rows_deleted(db_session) -> None:
    from app.models.models import PostureEvent, PresenceInterval

    eng = SessionFocusEngine()
    eng.process_vision_observation(
        db=db_session,
        present=True,
        posture_state="correct",
        posture_reason=None,
        posture_quality=0.9,
        attention_state="unknown",
        attention_reason=None,
        inference_ms=5.0,
    )
    assert db_session.query(PresenceInterval).count() == 1
    assert db_session.query(PostureEvent).count() == 1

    # Simulate DELETE /api/sessions clearing normal-mode intervals
    db_session.query(PresenceInterval).delete()
    db_session.query(PostureEvent).delete()
    db_session.commit()

    # Force a flush cycle; engine must recreate deleted interval rows instead of silently returning
    eng._last_db_commit_at = None
    eng.process_vision_observation(
        db=db_session,
        present=True,
        posture_state="correct",
        posture_reason=None,
        posture_quality=0.9,
        attention_state="unknown",
        attention_reason=None,
        inference_ms=5.0,
    )
    assert db_session.query(PresenceInterval).count() == 1
    assert db_session.query(PostureEvent).count() == 1


def test_downstream_stale_vision_and_posture_toggle_sync(db_session) -> None:
    from app.models.models import AttentionEvent, PostureEvent, PresenceInterval

    eng = SessionFocusEngine()
    eng.start_session(db_session, session_type="simple")
    eng.process_vision_observation(
        db=db_session,
        present=True,
        posture_state="correct",
        posture_reason=None,
        posture_quality=0.95,
        attention_state="attentive",
        attention_reason=None,
        inference_ms=10.0,
    )
    assert eng.get_current_state(db_session)["focus_active"] is True

    # Simulate camera going stale (> camera_stale_seconds) -> tick must pause focus & close intervals
    eng.latest_vision_updated_at = datetime.now(timezone.utc) - timedelta(seconds=30)
    changed = eng.tick(db_session)
    assert changed is True
    state = eng.get_current_state(db_session)
    assert state["focus_active"] is False
    assert state["pause_reason"] == "person_absent"
    snap = eng.get_vision_snapshot()
    assert snap["presence"] is False
    assert snap["posture_state"] == "unknown"
    assert snap["attention_state"] == "unknown"

    # Stopping session closes attention/posture/presence intervals and resets attention to disabled
    eng.stop_session(db_session)
    assert eng.get_vision_snapshot()["attention_reason"] == "attention_disabled"
    assert db_session.query(AttentionEvent).filter(AttentionEvent.ended_at.is_(None)).count() == 0
    assert db_session.query(PostureEvent).filter(PostureEvent.ended_at.is_(None)).count() == 0
    assert db_session.query(PresenceInterval).filter(PresenceInterval.ended_at.is_(None)).count() == 0

    # Normal mode bad posture -> disabling via fist gesture immediately clears posture_state
    eng.process_vision_observation(
        db=db_session,
        present=True,
        posture_state="incorrect",
        posture_reason="head_tilt",
        posture_quality=0.3,
        attention_state="unknown",
        attention_reason="attention_disabled",
        inference_ms=8.0,
    )
    assert eng.get_vision_snapshot()["posture_state"] == "incorrect"
    ok, _, enabled = eng.apply_posture_gesture(db_session, enable=False)
    assert ok is True and enabled is False
    assert eng.get_vision_snapshot()["posture_state"] == "unknown"
    assert eng.get_vision_snapshot()["posture_reason"] == "posture_disabled"


def test_health_exposes_queue_and_detector_fields_and_swipe_updates_gesture(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    data = health.json()
    for key in (
        "camera_processed_fps",
        "camera_queue_depth",
        "camera_queue_capacity",
        "camera_frames_dropped_overload",
        "camera_overload_active",
        "vision_backend",
        "detectors_active",
    ):
        assert key in data

    swipe = client.post("/swipe", json={"value": 1})
    assert swipe.status_code == 200
    disp = client.get("/api/display/state").json()
    assert disp["vision"]["last_gesture"] == "swipe_right"
    assert disp["vision"]["last_gesture_status"] == "accepted"
    assert "vision_backend" in disp and "detectors_active" in disp

    # Disabling normal posture via PUT /api/profile immediately clears bad posture state
    from app.services.sessions.engine import session_engine

    session_engine.latest_posture_state = "incorrect"
    session_engine.latest_posture_reason = "slouching_torso"
    prof = client.put("/api/profile", json={"normal_posture_enabled": False})
    assert prof.status_code == 200
    assert session_engine.get_vision_snapshot()["posture_state"] == "unknown"
    assert client.get("/api/display/state").json()["posture_warning_active"] is False
