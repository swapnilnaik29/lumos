"""Pydantic schemas for REST APIs and WebSocket payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


def _strip_non_empty(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Value must not be blank or whitespace-only")
    return cleaned


class HealthResponse(BaseModel):
    status: str
    database: str
    inference_device: str
    inference_reason: str
    cpu_benchmark_ms: float
    cuda_benchmark_ms: float | None
    camera_connected: bool
    camera_fps: float
    camera_processed_fps: float = 0.0
    camera_queue_depth: int = 0
    camera_queue_capacity: int = 0
    camera_frames_dropped_overload: int = 0
    camera_overload_active: bool = False
    vision_backend: str = "unknown"
    detectors_active: bool = False
    timestamp: datetime


class UserProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    normal_posture_enabled: bool
    ui_theme: Literal["pastel", "winter", "sunset", "forest", "racetrack", "hogwarts"] = "pastel"
    effective_posture_enabled: bool = True
    mode_override_note: str | None = None
    updated_at: datetime


class UserProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    normal_posture_enabled: bool | None = None
    ui_theme: Literal["pastel", "winter", "sunset", "forest", "racetrack", "hogwarts"] | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str | None) -> str | None:
        return _strip_non_empty(v)


class DeviceStatusOut(BaseModel):
    device_id: str
    name: str
    device_type: str
    registered: bool
    admin_enabled: bool
    connected: bool
    last_heartbeat_at: datetime | None
    heartbeat_age_seconds: float | None
    firmware_or_app_version: str | None
    hardware_info: str | None


class DeviceHeartbeatIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)
    name: str | None = None
    device_type: str = "display"
    firmware_or_app_version: str | None = None
    hardware_info: str | None = None


class DeviceAdminUpdateIn(BaseModel):
    admin_enabled: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str | None) -> str | None:
        return _strip_non_empty(v)


class PairingQRResponse(BaseModel):
    device_id: str
    pairing_token: str
    qr_payload: str
    qr_image_base64: str
    registered: bool


class PairingSubmitIn(BaseModel):
    device_id: str
    pairing_token: str
    user_name: str = Field(min_length=1, max_length=120)

    @field_validator("user_name")
    @classmethod
    def _validate_user_name(cls, v: str) -> str:
        res = _strip_non_empty(v)
        assert res is not None
        return res


class PairingSubmitOut(BaseModel):
    success: bool
    device_id: str
    user_name: str
    registered: bool


class SessionStartIn(BaseModel):
    session_type: Literal["simple", "pomodoro"] = "simple"
    pomodoro_study_minutes: int | None = Field(default=None, ge=1, le=180)
    pomodoro_short_break_minutes: int | None = Field(default=None, ge=1, le=60)
    pomodoro_long_break_minutes: int | None = Field(default=None, ge=1, le=90)
    pomodoro_cycles_before_long_break: int | None = Field(default=None, ge=1, le=12)


class SessionSegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phase: str
    cycle_index: int
    started_at: datetime
    ended_at: datetime | None
    planned_duration_seconds: float | None


class StudySessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_type: str
    status: str
    pomodoro_study_minutes: int | None
    pomodoro_short_break_minutes: int | None
    pomodoro_long_break_minutes: int | None
    pomodoro_cycles_before_long_break: int | None
    completed_cycles: int
    started_at: datetime
    ended_at: datetime | None
    elapsed_seconds: float
    focused_seconds: float
    break_seconds: float


class CurrentSessionStateOut(BaseModel):
    mode: Literal["normal", "study", "break"]
    active_session: StudySessionOut | None
    current_phase: str | None
    phase_elapsed_seconds: float
    phase_remaining_seconds: float | None
    focus_active: bool
    pause_reason: str | None
    effective_posture_enabled: bool
    attention_enabled: bool


class AnalyticsSummaryOut(BaseModel):
    total_sessions: int
    total_elapsed_study_seconds: float
    total_focused_seconds: float
    total_break_seconds: float
    normal_presence_seconds: float
    attention_percent: float | None
    posture_percent: float | None
    incorrect_posture_seconds: float
    today_focused_seconds: float
    today_sessions: int


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    priority: Literal["low", "medium", "high"] = "medium"
    due_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def _validate_title(cls, v: str) -> str:
        res = _strip_non_empty(v)
        assert res is not None
        return res


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    completed: bool | None = None
    priority: Literal["low", "medium", "high"] | None = None
    due_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def _validate_title(cls, v: str | None) -> str | None:
        return _strip_non_empty(v)


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    completed: bool
    priority: str
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AlarmCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    time_hhmm: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    repeat_days: str = ""
    enabled: bool = True

    @field_validator("label")
    @classmethod
    def _validate_label(cls, v: str) -> str:
        res = _strip_non_empty(v)
        assert res is not None
        return res


class AlarmUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    time_hhmm: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    repeat_days: str | None = None
    enabled: bool | None = None

    @field_validator("label")
    @classmethod
    def _validate_label(cls, v: str | None) -> str | None:
        return _strip_non_empty(v)


class AlarmOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    time_hhmm: str
    repeat_days: str
    enabled: bool
    created_at: datetime
    updated_at: datetime


class ReminderCreate(BaseModel):
    title: str = Field(min_length=1, max_length=1000)
    remind_at: datetime

    @field_validator("title")
    @classmethod
    def _validate_title(cls, v: str) -> str:
        res = _strip_non_empty(v)
        assert res is not None
        return res


class ReminderUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=1000)
    remind_at: datetime | None = None
    completed: bool | None = None

    @field_validator("title")
    @classmethod
    def _validate_title(cls, v: str | None) -> str | None:
        return _strip_non_empty(v)


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    remind_at: datetime
    completed: bool
    created_at: datetime
    updated_at: datetime


class WeatherUploadIn(BaseModel):
    location_name: str = Field(min_length=1, max_length=120)
    temperature_c: float
    condition: str = Field(min_length=1, max_length=80)
    humidity_percent: int | None = Field(default=None, ge=0, le=100)
    wind_kph: float | None = Field(default=None, ge=0)
    icon_code: str | None = None

    @field_validator("location_name", "condition")
    @classmethod
    def _validate_non_empty(cls, v: str) -> str:
        res = _strip_non_empty(v)
        assert res is not None
        return res


class WeatherOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    location_name: str
    temperature_c: float
    condition: str
    humidity_percent: int | None
    wind_kph: float | None
    icon_code: str | None
    recorded_at: datetime


class CameraFrameAck(BaseModel):
    accepted: bool
    device_id: str
    sequence: int
    received_at: datetime
    dropped_previous: bool


class VisionObservationOut(BaseModel):
    presence: bool
    posture_state: Literal["correct", "incorrect", "unknown"]
    posture_reason: str | None
    posture_quality: float
    attention_state: Literal["attentive", "inattentive", "unknown"]
    attention_reason: str | None
    last_gesture: str | None
    last_gesture_status: str | None
    inference_latency_ms: float
    updated_at: datetime | None


class DisplayStateSnapshot(BaseModel):
    state_version: int
    timestamp: datetime
    registered: bool
    user_name: str
    ui_theme: str = "pastel"
    mode: Literal["normal", "study", "break"]
    normal_posture_enabled: bool
    effective_posture_enabled: bool
    attention_enabled: bool
    posture_warning_active: bool
    vision: VisionObservationOut
    session: CurrentSessionStateOut
    weather: WeatherOut | None
    tasks: list[TaskOut]
    alarms: list[AlarmOut]
    reminders: list[ReminderOut]
    analytics_today: dict[str, Any]
    camera_connected: bool
    camera_fps: float
    vision_backend: str = "unknown"
    detectors_active: bool = False
    desk_timer: dict[str, Any] | None = None


class WebSocketEvent(BaseModel):
    event_type: str
    timestamp: datetime
    state_version: int
    payload: dict[str, Any]
