"""Configuration for the portable LUMOS Pygame display client."""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class DisplayConfig:
    backend_url: str = os.getenv("LUMOS_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    ws_url: str = os.getenv("LUMOS_WS_URL", "ws://127.0.0.1:8000/ws/display")
    device_id: str = os.getenv("LUMOS_DEVICE_ID", "lumos-display-01")
    device_name: str = os.getenv("LUMOS_DEVICE_NAME", "LUMOS Desk Display")
    width: int = int(os.getenv("LUMOS_DISPLAY_WIDTH", "480"))
    height: int = int(os.getenv("LUMOS_DISPLAY_HEIGHT", "320"))
    scale: float = float(os.getenv("LUMOS_DISPLAY_SCALE", "1.0"))
    orientation: int = int(os.getenv("LUMOS_DISPLAY_ROTATION", "0"))  # 0 | 90 | 180 | 270
    fullscreen: bool = os.getenv("LUMOS_DISPLAY_FULLSCREEN", "true").lower() == "true"
    target_fps: int = int(os.getenv("LUMOS_DISPLAY_FPS", "30"))
    heartbeat_interval_seconds: float = float(os.getenv("LUMOS_HEARTBEAT_INTERVAL", "5.0"))
