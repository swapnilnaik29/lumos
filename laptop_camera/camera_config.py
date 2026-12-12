"""Configuration for the laptop webcam publisher."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()


def _env_str(key: str, default: str) -> str:
    return os.getenv(key, default).strip()


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


@dataclass
class CameraPublisherConfig:
    backend_url: str = field(
        default_factory=lambda: _env_str("LUMOS_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    )
    stream_port: int = field(default_factory=lambda: _env_int("LUMOS_CAMERA_STREAM_PORT", 8002))
    transport: str = field(
        default_factory=lambda: _env_str("LUMOS_CAMERA_TRANSPORT", "auto").lower()
    )  # auto | tcp | http
    device_id: str = field(
        default_factory=lambda: _env_str("LUMOS_CAMERA_DEVICE_ID", "laptop-cam-01")
    )
    camera_index: int = field(default_factory=lambda: _env_int("LUMOS_CAMERA_INDEX", 0))
    frame_width: int = field(default_factory=lambda: _env_int("LUMOS_CAMERA_WIDTH", 320))
    frame_height: int = field(default_factory=lambda: _env_int("LUMOS_CAMERA_HEIGHT", 240))
    target_fps: float = field(default_factory=lambda: _env_float("LUMOS_CAMERA_FPS", 20.0))
    jpeg_quality: int = field(default_factory=lambda: _env_int("LUMOS_CAMERA_JPEG_QUALITY", 72))
    request_timeout_seconds: float = field(
        default_factory=lambda: _env_float("LUMOS_CAMERA_TIMEOUT", 2.5)
    )

    @property
    def backend_host(self) -> str:
        parsed = urlparse(self.backend_url)
        return parsed.hostname or "127.0.0.1"
