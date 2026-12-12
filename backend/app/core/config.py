"""Application configuration loaded from environment variables."""

from functools import lru_cache
import logging
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("lumos.config")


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
    camera_udp_port: int = 8001
    camera_stream_port: int = 8002
    enable_udp_camera: bool = True
    camera_rotate_180: str = "esp32"  # "esp32" | "all" | "none"
    log_level: str = "INFO"

    database_url: str = "sqlite:///./lumos.db"

    default_device_id: str = "lumos-display-01"
    default_device_name: str = "LUMOS Desk Display"
    heartbeat_timeout_seconds: int = 15
    camera_stale_seconds: int = 5
    camera_frame_queue_size: int = 4
    camera_queue_max_size: int = 16

    # Vision & Inference
    inference_device: str = "auto"  # auto | cpu | cuda
    yolo_pose_model: str = "yolo11n-pose.pt"
    vision_fps_target: int = 10
    enable_gpu_benchmark: bool = True
    vision_model_cache_dir: str = ".cache/mediapipe"
    vision_auto_download_models: bool = True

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
    attention_gap_tolerance_seconds: float = 1.0

    # Presence thresholds
    presence_timeout_seconds: float = 4.0
    presence_hysteresis_frames: int = 3

    # Gesture thresholds
    gesture_palm_arm_seconds: float = 0.5
    gesture_swipe_min_delta: float = 0.09
    gesture_swipe_cooldown_seconds: float = 1.0
    gesture_posture_dwell_seconds: float = 0.25
    gesture_posture_cooldown_seconds: float = 0.5

    # Pomodoro defaults (minutes)
    pomodoro_study_minutes: int = 25
    pomodoro_short_break_minutes: int = 5
    pomodoro_long_break_minutes: int = 15
    pomodoro_cycles_before_long_break: int = 4

    # Sarvam AI & DeepSeek Token Factory
    sarvam_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("SARVAM_API_KEY", "LUMOS_SARVAM_API_KEY"),
    )
    sarvam_base_url: str = Field(
        default="https://api.sarvam.ai/v2",
        validation_alias=AliasChoices("SARVAM_BASE_URL", "LUMOS_SARVAM_BASE_URL"),
    )
    deepseek_model: str = Field(
        default="deepseekv4.1-flash-1017",
        validation_alias=AliasChoices("DEEPSEEK_MODEL", "LUMOS_DEEPSEEK_MODEL"),
    )

    # Sarvam STT (Saaras v4)
    sarvam_stt_model: str = Field(
        default="saaras:v4",
        validation_alias=AliasChoices("SARVAM_STT_MODEL", "LUMOS_SARVAM_STT_MODEL"),
    )
    sarvam_stt_mode: str = Field(
        default="transcribe",
        validation_alias=AliasChoices("SARVAM_STT_MODE", "LUMOS_SARVAM_STT_MODE"),
    )

    # Sarvam TTS (Bulbul v4 Flash)
    sarvam_tts_model: str = Field(
        default="bulbul:v4-flash",
        validation_alias=AliasChoices("SARVAM_TTS_MODEL", "LUMOS_SARVAM_TTS_MODEL"),
    )
    sarvam_tts_speaker: str = Field(
        default="ishita_enhi_companion",
        validation_alias=AliasChoices("SARVAM_TTS_SPEAKER", "LUMOS_SARVAM_TTS_SPEAKER"),
    )

    # Voice Assistant (Bumblebee)
    wake_word: str = Field(
        default="Bumblebee",
        validation_alias=AliasChoices("WAKE_WORD", "LUMOS_WAKE_WORD"),
    )
    vad_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("VAD_ENABLED", "LUMOS_VAD_ENABLED"),
    )
    vad_silence_timeout_ms: int = Field(
        default=1000,
        validation_alias=AliasChoices("VAD_SILENCE_TIMEOUT_MS", "LUMOS_VAD_SILENCE_TIMEOUT_MS"),
    )
    half_duplex: bool = Field(
        default=True,
        validation_alias=AliasChoices("HALF_DUPLEX", "LUMOS_HALF_DUPLEX"),
    )

    # MCP & Conversation
    mcp_server_url: str = Field(
        default="http://127.0.0.1:8000/mcp",
        validation_alias=AliasChoices("MCP_SERVER_URL", "LUMOS_MCP_SERVER_URL"),
    )
    max_response_sentences: int = Field(
        default=3,
        validation_alias=AliasChoices("MAX_RESPONSE_SENTENCES", "LUMOS_MAX_RESPONSE_SENTENCES"),
    )
    conversation_timeout_seconds: int = Field(
        default=60,
        validation_alias=AliasChoices(
            "CONVERSATION_TIMEOUT_SECONDS", "LUMOS_CONVERSATION_TIMEOUT_SECONDS"
        ),
    )

    def validate_voice_config(self) -> list[str]:
        """Validate voice/Sarvam configuration and return any configuration warnings."""
        warnings: list[str] = []
        if not self.sarvam_api_key.strip():
            warnings.append(
                "SARVAM_API_KEY is not set in backend/.env; Bumblebee STT/LLM/TTS calls will fail until configured."
            )
        if not self.deepseek_model.strip():
            warnings.append("DEEPSEEK_MODEL is empty; expected e.g. deepseekv4.1-flash-1017.")
        if not self.sarvam_tts_speaker.strip():
            warnings.append("SARVAM_TTS_SPEAKER is empty; expected e.g. ishita_enhi_companion.")
        for w in warnings:
            logger.warning("Config validation: %s", w)
        return warnings


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
