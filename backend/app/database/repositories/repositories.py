"""SQLite repository helpers for LUMOS entities."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.models import (
    Alarm,
    Device,
    FocusInterval,
    Reminder,
    SessionSegment,
    StudySession,
    Task,
    UserProfile,
    WeatherSnapshot,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_or_create_profile(db: Session) -> UserProfile:
    profile = db.query(UserProfile).order_by(UserProfile.id.asc()).first()
    if profile is None:
        profile = UserProfile(name="Student", normal_posture_enabled=True)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def get_or_create_default_device(db: Session) -> Device:
    settings = get_settings()
    device = db.query(Device).filter(Device.device_id == settings.default_device_id).first()
    if device is None:
        device = Device(
            device_id=settings.default_device_id,
            name=settings.default_device_name,
            device_type="display",
            registered=False,
            admin_enabled=True,
        )
        db.add(device)
        db.commit()
        db.refresh(device)
    return device


def recover_interrupted_sessions(db: Session) -> int:
    """Explicit restart recovery policy: never silently resume a timer.

    Any session left 'active' on backend restart is marked 'interrupted_by_restart'
    and open segments/focus intervals are closed at current UTC time.
    """
    now = utcnow()
    active_sessions = db.query(StudySession).filter(StudySession.status == "active").all()
    for sess in active_sessions:
        sess.status = "interrupted_by_restart"
        sess.ended_at = now
        open_segments = (
            db.query(SessionSegment)
            .filter(SessionSegment.session_id == sess.id, SessionSegment.ended_at.is_(None))
            .all()
        )
        for seg in open_segments:
            seg.ended_at = now
        open_intervals = (
            db.query(FocusInterval)
            .filter(FocusInterval.session_id == sess.id, FocusInterval.ended_at.is_(None))
            .all()
        )
        for interval in open_intervals:
            interval.ended_at = now
            if interval.started_at:
                started = interval.started_at
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                interval.duration_seconds = max(0.0, (now - started).total_seconds())
    if active_sessions:
        db.commit()
    return len(active_sessions)


def list_tasks(db: Session, limit: int = 50) -> list[Task]:
    return (
        db.query(Task)
        .order_by(Task.completed.asc(), Task.created_at.desc())
        .limit(limit)
        .all()
    )


def list_alarms(db: Session, limit: int = 50) -> list[Alarm]:
    return db.query(Alarm).order_by(Alarm.time_hhmm.asc()).limit(limit).all()


def list_reminders(db: Session, limit: int = 50) -> list[Reminder]:
    return (
        db.query(Reminder)
        .order_by(Reminder.completed.asc(), Reminder.remind_at.asc())
        .limit(limit)
        .all()
    )


def get_latest_weather(db: Session) -> WeatherSnapshot | None:
    return db.query(WeatherSnapshot).order_by(desc(WeatherSnapshot.recorded_at)).first()
