"""Configuration for the temporary laptop webcam publisher."""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class CameraPublisherConfig:
    backend_url: str = os.getenv("LUMOS_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    device_id: str = os.getenv("LUMOS_CAMERA_DEVICE_ID", "laptop-cam-01")
    camera_index: int = int(os.getenv("LUMOS_CAMERA_INDEX", "0"))
    frame_width: int = int(os.getenv("LUMOS_CAMERA_WIDTH", "480"))
    frame_height: int = int(os.getenv("LUMOS_CAMERA_HEIGHT", "360"))
    target_fps: float = float(os.getenv("LUMOS_CAMERA_FPS", "10.0"))
    jpeg_quality: int = int(os.getenv("LUMOS_CAMERA_JPEG_QUALITY", "75"))
    request_timeout_seconds: float = float(os.getenv("LUMOS_CAMERA_TIMEOUT", "2.5"))
