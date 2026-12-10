"""Study session routes (started/stopped only through Flutter app)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import StudySession
from app.schemas.schemas import (
    CurrentSessionStateOut,
    SessionStartIn,
    StudySessionOut,
)
from app.services.display_state import build_display_state_snapshot
from app.services.sessions.engine import session_engine
from app.services.synchronization.ws_manager import ws_manager

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post("/start", response_model=StudySessionOut)
async def start_study_session(
    body: SessionStartIn,
    db: Session = Depends(get_db),
) -> StudySessionOut:
    session = session_engine.start_session(
        db=db,
        session_type=body.session_type,
        study_minutes=body.pomodoro_study_minutes,
        short_break_minutes=body.pomodoro_short_break_minutes,
        long_break_minutes=body.pomodoro_long_break_minutes,
        cycles_before_long_break=body.pomodoro_cycles_before_long_break,
    )
    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast("state_snapshot", snap, channels=["display", "app"])
    return StudySessionOut.model_validate(session)


@router.post("/stop", response_model=StudySessionOut | None)
async def stop_study_session(
    db: Session = Depends(get_db),
) -> StudySessionOut | None:
    session = session_engine.stop_session(db)
    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast("state_snapshot", snap, channels=["display", "app"])
    return StudySessionOut.model_validate(session) if session else None


@router.get("/current", response_model=CurrentSessionStateOut)
def get_current_session(db: Session = Depends(get_db)) -> CurrentSessionStateOut:
    state = session_engine.get_current_state(db)
    active = state["active_session"]
    return CurrentSessionStateOut(
        mode=state["mode"],
        active_session=StudySessionOut.model_validate(active) if active else None,
        current_phase=state["current_phase"],
        phase_elapsed_seconds=state["phase_elapsed_seconds"],
        phase_remaining_seconds=state["phase_remaining_seconds"],
        focus_active=state["focus_active"],
        pause_reason=state["pause_reason"],
        effective_posture_enabled=state["effective_posture_enabled"],
        attention_enabled=state["attention_enabled"],
    )


@router.get("/history", response_model=list[StudySessionOut])
def get_session_history(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[StudySessionOut]:
    sessions = (
        db.query(StudySession)
        .order_by(StudySession.started_at.desc())
        .limit(limit)
        .all()
    )
    return [StudySessionOut.model_validate(s) for s in sessions]
