"""Configuration for the portable LUMOS Pygame display client."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import socket
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _detect_wifi_ip() -> str:
    """Detect the active Wi-Fi IPv4 address of the device running pygame_app."""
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


def _is_lumos_backend(ip: str, port: int = 8000, timeout: float = 0.35) -> bool:
    """Check if a host is running the LUMOS FastAPI backend on port 8000."""
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            pass
        req = urllib.request.Request(f"http://{ip}:{port}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout + 0.25) as resp:
            return resp.status == 200
    except Exception:
        return False


def _discover_backend_ip(port: int = 8000) -> str:
    """Find the LUMOS backend IP on the local device or shared Wi-Fi /24 subnet."""
    local_ip = _detect_wifi_ip()

    # 1. Fast check: backend running on this same device (e.g. laptop)
    if local_ip != "127.0.0.1" and _is_lumos_backend(local_ip, port=port, timeout=0.2):
        return local_ip
    if _is_lumos_backend("127.0.0.1", port=port, timeout=0.15):
        return "127.0.0.1"

    # 2. Scan the shared Wi-Fi /24 subnet (e.g. Raspberry Pi finding laptop backend)
    parts = local_ip.split(".")
    if len(parts) == 4 and local_ip != "127.0.0.1":
        prefix = f"{parts[0]}.{parts[1]}.{parts[2]}"
        candidates = [f"{prefix}.{i}" for i in range(1, 255) if f"{prefix}.{i}" != local_ip]
        with ThreadPoolExecutor(max_workers=64) as pool:
            futures = {pool.submit(_is_lumos_backend, ip, port, 0.3): ip for ip in candidates}
            for fut in as_completed(futures):
                try:
                    if fut.result():
                        return futures[fut]
                except Exception:
                    pass

    return local_ip


_DEFAULT_BACKEND_IP = (
    _discover_backend_ip()
    if not (os.getenv("LUMOS_BACKEND_URL") and os.getenv("LUMOS_WS_URL"))
    else "127.0.0.1"
)


@dataclass
class DisplayConfig:
    backend_url: str = os.getenv("LUMOS_BACKEND_URL", f"http://{_DEFAULT_BACKEND_IP}:8000").rstrip("/")
    ws_url: str = os.getenv("LUMOS_WS_URL", f"ws://{_DEFAULT_BACKEND_IP}:8000/ws/display")
    device_id: str = os.getenv("LUMOS_DEVICE_ID", "lumos-display-01")
    device_name: str = os.getenv("LUMOS_DEVICE_NAME", "LUMOS Desk Display")
    width: int = int(os.getenv("LUMOS_DISPLAY_WIDTH", "480"))
    height: int = int(os.getenv("LUMOS_DISPLAY_HEIGHT", "320"))
    scale: float = float(os.getenv("LUMOS_DISPLAY_SCALE", "1.0"))
    orientation: int = int(os.getenv("LUMOS_DISPLAY_ROTATION", "0"))  # 0 | 90 | 180 | 270
    fullscreen: bool = os.getenv("LUMOS_DISPLAY_FULLSCREEN", "true").lower() == "true"
    target_fps: int = int(os.getenv("LUMOS_DISPLAY_FPS", "30"))
    heartbeat_interval_seconds: float = float(os.getenv("LUMOS_HEARTBEAT_INTERVAL", "5.0"))
