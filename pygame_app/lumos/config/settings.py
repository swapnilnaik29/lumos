"""Configuration for the portable LUMOS Pygame display client."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


def _normalize_http_url(url: str, default: str = "http://127.0.0.1:8000") -> str:
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        return default
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"http://{cleaned}"
    return cleaned


def derive_ws_url(backend_url: str, path: str = "/ws/display") -> str:
    """Derive WebSocket URL from an HTTP/HTTPS backend base URL."""
    base = _normalize_http_url(backend_url)
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + path
    return "ws://" + base[len("http://"):] + path


def discover_backend_ip(port: int = 8000) -> str | None:
    """Probe localhost (and current host LAN IP) for a running LUMOS backend."""
    candidates: list[str] = ["127.0.0.1"]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            lan_ip = s.getsockname()[0]
            if lan_ip and lan_ip not in candidates and not lan_ip.startswith("127."):
                candidates.append(lan_ip)
    except OSError:
        pass

    for host in candidates:
        try:
            with socket.create_connection((host, port), timeout=0.4):
                return host
        except OSError:
            continue
    return None


@dataclass
class DisplayConfig:
    backend_url: str = field(
        default_factory=lambda: _normalize_http_url(
            os.getenv("LUMOS_BACKEND_URL", "http://127.0.0.1:8000")
        )
    )
    ws_url: str = field(default_factory=lambda: os.getenv("LUMOS_WS_URL", "").strip())
    auto_discover: bool = os.getenv("LUMOS_AUTO_DISCOVER", "false").lower() == "true"
    device_id: str = os.getenv("LUMOS_DEVICE_ID", "lumos-display-01")
    device_name: str = os.getenv("LUMOS_DEVICE_NAME", "LUMOS Desk Display")
    width: int = int(os.getenv("LUMOS_DISPLAY_WIDTH", "480"))
    height: int = int(os.getenv("LUMOS_DISPLAY_HEIGHT", "320"))
    scale: float = float(os.getenv("LUMOS_DISPLAY_SCALE", "1.0"))
    orientation: int = int(os.getenv("LUMOS_DISPLAY_ROTATION", "0"))  # 0 | 90 | 180 | 270
    fullscreen: bool = os.getenv("LUMOS_DISPLAY_FULLSCREEN", "true").lower() == "true"
    target_fps: int = int(os.getenv("LUMOS_DISPLAY_FPS", "30"))
    heartbeat_interval_seconds: float = float(os.getenv("LUMOS_HEARTBEAT_INTERVAL", "5.0"))

    def __post_init__(self) -> None:
        self.backend_url = _normalize_http_url(self.backend_url)
        if not self.ws_url:
            self.ws_url = derive_ws_url(self.backend_url, "/ws/display")
