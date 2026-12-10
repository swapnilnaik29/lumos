"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Authoritative LUMOS backend settings."""

    model_config = SettingsConfigDict(
        env_prefix="LUMOS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"

    database_url: str = "sqlite:///./lumos.db"

    default_device_id: str = "lumos-display-01"
    default_device_name: str = "LUMOS Desk Display"
    heartbeat_timeout_seconds: int = 15
    camera_stale_seconds: int = 5
    camera_queue_max_size: int = 16

    # Vision & Inference
    inference_device: str = "auto"  # auto | cpu | cuda
    vision_fps_target: int = 10
    enable_gpu_benchmark: bool = True

    # Posture thresholds
    posture_head_tilt_max_deg: float = 18.0
    posture_shoulder_tilt_max_deg: float = 10.0
    posture_torso_incline_max_deg: float = 16.0
    posture_hysteresis_frames: int = 4
    posture_gap_tolerance_seconds: float = 2.0

    # Attention thresholds
    attention_yaw_max_deg: float = 28.0
    attention_pitch_max_deg: float = 22.0
    attention_hysteresis_frames: int = 3

    # Presence thresholds
    presence_timeout_seconds: float = 4.0
    presence_hysteresis_frames: int = 3

    # Gesture thresholds
    gesture_palm_arm_seconds: float = 0.5
    gesture_swipe_min_delta: float = 0.09
    gesture_swipe_cooldown_seconds: float = 1.0
    gesture_posture_dwell_seconds: float = 0.5
    gesture_posture_cooldown_seconds: float = 0.5

    # Pomodoro defaults (minutes)
    pomodoro_study_minutes: int = 25
    pomodoro_short_break_minutes: int = 5
    pomodoro_long_break_minutes: int = 15
    pomodoro_cycles_before_long_break: int = 4


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
