"""Builds the authoritative full state snapshot for display, app, and reconnect sync."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.database.repositories.repositories import (
    get_latest_weather,
    get_or_create_default_device,
    get_or_create_profile,
    list_alarms,
    list_reminders,
    list_tasks,
)
from app.schemas.schemas import (
    AlarmOut,
    CurrentSessionStateOut,
    DisplayStateSnapshot,
    ReminderOut,
    StudySessionOut,
    TaskOut,
    VisionObservationOut,
    WeatherOut,
)
from app.services.analytics.service import compute_analytics_summary
from app.services.camera.ingestion import camera_ingestion
from app.services.desk_timer import desk_timer_service
from app.services.sessions.engine import session_engine
from app.services.synchronization.ws_manager import ws_manager


def build_display_state_snapshot(db: Session) -> dict:
    """Assemble the complete authoritative snapshot as a JSON-serializable dict."""
    profile = get_or_create_profile(db)
    device = get_or_create_default_device(db)
    sess_state = session_engine.get_current_state(db)
    mode = sess_state["mode"]
    eff_posture = sess_state["effective_posture_enabled"]
    cam_stats = camera_ingestion.get_stats()
    camera_connected = bool(cam_stats.get("connected", False))
    vision_snap = session_engine.get_vision_snapshot()
    posture_warning = (
        camera_connected
        and eff_posture
        and (vision_snap["posture_state"] == "incorrect")
    )

    active_sess = sess_state["active_session"]
    active_sess_out = (
        StudySessionOut.model_validate(active_sess) if active_sess is not None else None
    )

    session_out = CurrentSessionStateOut(
        mode=mode,
        active_session=active_sess_out,
        current_phase=sess_state["current_phase"],
        phase_elapsed_seconds=sess_state["phase_elapsed_seconds"],
        phase_remaining_seconds=sess_state["phase_remaining_seconds"],
        focus_active=sess_state["focus_active"],
        pause_reason=sess_state["pause_reason"],
        effective_posture_enabled=eff_posture,
        attention_enabled=sess_state["attention_enabled"],
    )

    vision_out = VisionObservationOut(
        presence=vision_snap["presence"],
        posture_state=vision_snap["posture_state"],
        posture_reason=vision_snap["posture_reason"],
        posture_quality=vision_snap["posture_quality"],
        attention_state=vision_snap["attention_state"],
        attention_reason=vision_snap["attention_reason"],
        last_gesture=vision_snap["last_gesture"],
        last_gesture_status=vision_snap["last_gesture_status"],
        inference_latency_ms=vision_snap["inference_latency_ms"],
        updated_at=vision_snap["updated_at"],
    )

    weather = get_latest_weather(db)
    analytics = compute_analytics_summary(db)

    snapshot = DisplayStateSnapshot(
        state_version=ws_manager.state_version,
        timestamp=datetime.now(timezone.utc),
        registered=bool(device.registered),
        user_name=profile.name,
        ui_theme=getattr(profile, "ui_theme", "pastel") or "pastel",
        mode=mode,
        normal_posture_enabled=bool(profile.normal_posture_enabled),
        effective_posture_enabled=eff_posture,
        attention_enabled=sess_state["attention_enabled"],
        posture_warning_active=posture_warning,
        vision=vision_out,
        session=session_out,
        weather=WeatherOut.model_validate(weather) if weather else None,
        tasks=[TaskOut.model_validate(t) for t in list_tasks(db, limit=25) if not t.completed],
        alarms=[AlarmOut.model_validate(a) for a in list_alarms(db, limit=25)],
        reminders=[ReminderOut.model_validate(r) for r in list_reminders(db, limit=25)],
        analytics_today={
            "today_focused_seconds": analytics["today_focused_seconds"],
            "today_sessions": analytics["today_sessions"],
            "posture_percent": analytics["posture_percent"],
            "attention_percent": analytics["attention_percent"],
        },
        camera_connected=camera_connected,
        camera_fps=float(cam_stats.get("received_fps", cam_stats.get("fps", 0.0))),
        vision_backend=str(cam_stats.get("vision_backend", "unknown")),
        detectors_active=bool(cam_stats.get("detectors_active", False)),
        desk_timer=desk_timer_service.to_dict(),
    )
    return snapshot.model_dump(mode="json")
