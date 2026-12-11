"""Configuration for the portable LUMOS Pygame display client."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _detect_wifi_ip() -> str:
    """Detect the active Wi-Fi IPv4 address of the device running pygame_app."""
    # 1. Linux / Raspberry Pi: prefer wlan0 explicitly
    if sys.platform.startswith("linux"):
        try:
            out = subprocess.check_output(
                ["ip", "-4", "-o", "addr", "show", "wlan0"],
                text=True,
                timeout=2,
            )
            for part in out.split():
                if "/" in part and part.count(".") == 3:
                    return part.split("/")[0]
        except Exception:
            pass

    # 2. Cross-platform active outbound interface (Wi-Fi on laptop / Pi)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.0)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass

    return "127.0.0.1"


_DEFAULT_HOST_IP = _detect_wifi_ip()


@dataclass
class DisplayConfig:
    backend_url: str = os.getenv("LUMOS_BACKEND_URL", f"http://{_DEFAULT_HOST_IP}:8000").rstrip("/")
    ws_url: str = os.getenv("LUMOS_WS_URL", f"ws://{_DEFAULT_HOST_IP}:8000/ws/display")
    device_id: str = os.getenv("LUMOS_DEVICE_ID", "lumos-display-01")
    device_name: str = os.getenv("LUMOS_DEVICE_NAME", "LUMOS Desk Display")
    width: int = int(os.getenv("LUMOS_DISPLAY_WIDTH", "480"))
    height: int = int(os.getenv("LUMOS_DISPLAY_HEIGHT", "320"))
    scale: float = float(os.getenv("LUMOS_DISPLAY_SCALE", "1.0"))
    orientation: int = int(os.getenv("LUMOS_DISPLAY_ROTATION", "0"))  # 0 | 90 | 180 | 270
    fullscreen: bool = os.getenv("LUMOS_DISPLAY_FULLSCREEN", "true").lower() == "true"
    target_fps: int = int(os.getenv("LUMOS_DISPLAY_FPS", "30"))
    heartbeat_interval_seconds: float = float(os.getenv("LUMOS_HEARTBEAT_INTERVAL", "5.0"))
