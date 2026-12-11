"""SQLAlchemy ORM models for all LUMOS persistent entities.

All timestamps are stored in UTC.
"""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


def utcnow() -> datetime:
    """Return current UTC datetime (timezone-aware)."""
    return datetime.now(timezone.utc)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, default="Student")
    normal_posture_enabled = Column(Boolean, nullable=False, default=True)
    ui_theme = Column(String(32), nullable=False, default="pastel")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False, default="LUMOS Desk Display")
    device_type = Column(String(40), nullable=False, default="display")
    registered = Column(Boolean, nullable=False, default=False)
    admin_enabled = Column(Boolean, nullable=False, default=True)
    pairing_token = Column(String(128), nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    firmware_or_app_version = Column(String(64), nullable=True)
    hardware_info = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class StudySession(Base):
    __tablename__ = "study_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_type = Column(String(32), nullable=False)  # "simple" | "pomodoro"
    status = Column(String(32), nullable=False, default="active")  # "active" | "completed" | "stopped" | "interrupted_by_restart"
    pomodoro_study_minutes = Column(Integer, nullable=True)
    pomodoro_short_break_minutes = Column(Integer, nullable=True)
    pomodoro_long_break_minutes = Column(Integer, nullable=True)
    pomodoro_cycles_before_long_break = Column(Integer, nullable=True)
    completed_cycles = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    elapsed_seconds = Column(Float, nullable=False, default=0.0)
    focused_seconds = Column(Float, nullable=False, default=0.0)
    break_seconds = Column(Float, nullable=False, default=0.0)

    segments = relationship("SessionSegment", back_populates="session", cascade="all, delete-orphan")
    focus_intervals = relationship("FocusInterval", back_populates="session", cascade="all, delete-orphan")


class SessionSegment(Base):
    __tablename__ = "session_segments"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    phase = Column(String(32), nullable=False)  # "study" | "short_break" | "long_break"
    cycle_index = Column(Integer, nullable=False, default=1)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    planned_duration_seconds = Column(Float, nullable=True)

    session = relationship("StudySession", back_populates="segments")


class FocusInterval(Base):
    __tablename__ = "focus_intervals"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    is_valid_focus = Column(Boolean, nullable=False)
    pause_reason = Column(String(120), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Float, nullable=False, default=0.0)

    session = relationship("StudySession", back_populates="focus_intervals")


class PostureEvent(Base):
    __tablename__ = "posture_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    mode = Column(String(32), nullable=False)  # "normal" | "study" | "break"
    state = Column(String(32), nullable=False)  # "correct" | "incorrect" | "unknown"
    reason = Column(String(120), nullable=True)
    quality = Column(Float, nullable=False, default=0.0)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Float, nullable=False, default=0.0)


class PresenceInterval(Base):
    __tablename__ = "presence_intervals"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    mode = Column(String(32), nullable=False)  # "normal" | "study" | "break"
    present = Column(Boolean, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Float, nullable=False, default=0.0)


class AttentionEvent(Base):
    __tablename__ = "attention_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    state = Column(String(32), nullable=False)  # "attentive" | "inattentive" | "unknown"
    reason = Column(String(120), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Float, nullable=False, default=0.0)


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    completed = Column(Boolean, nullable=False, default=False)
    priority = Column(String(20), nullable=False, default="medium")  # low | medium | high
    due_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Alarm(Base):
    __tablename__ = "alarms"

    id = Column(Integer, primary_key=True, index=True)
    label = Column(String(120), nullable=False)
    time_hhmm = Column(String(8), nullable=False)  # "07:30"
    repeat_days = Column(String(64), nullable=False, default="")  # comma-separated e.g. "Mon,Tue"
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Reminder(Base):
    __tablename__ = "reminders"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    remind_at = Column(DateTime(timezone=True), nullable=False)
    completed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class WeatherSnapshot(Base):
    __tablename__ = "weather_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    location_name = Column(String(120), nullable=False)
    temperature_c = Column(Float, nullable=False)
    condition = Column(String(80), nullable=False)
    humidity_percent = Column(Integer, nullable=True)
    wind_kph = Column(Float, nullable=True)
    icon_code = Column(String(32), nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
