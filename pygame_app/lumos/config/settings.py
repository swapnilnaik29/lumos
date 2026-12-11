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


def _detect_local_lan_ip() -> str:
    """Detect the active LAN/Wi-Fi IPv4 address of the device running pygame_app."""
    if sys.platform.startswith("linux"):
        for iface in ("wlan0", "eth0"):
            try:
                out = subprocess.check_output(
                    ["ip", "-4", "-o", "addr", "show", iface],
                    text=True,
                    timeout=2,
                )
                for part in out.split():
                    if "/" in part and part.count(".") == 3:
                        return part.split("/")[0]
            except Exception:
                pass
        try:
            out = subprocess.check_output(["hostname", "-I"], text=True, timeout=2)
            for token in out.split():
                if token.count(".") == 3 and not token.startswith("127."):
                    return token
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


def _is_lumos_backend(ip: str, port: int = 8000, timeout: float = 0.55) -> bool:
    """Check if a host is running the LUMOS FastAPI backend on port 8000."""
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            pass
        req = urllib.request.Request(f"http://{ip}:{port}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout + 0.4) as resp:
            return resp.status == 200
    except Exception:
        return False


def discover_backend_ip(port: int = 8000) -> str | None:
    """Find the LUMOS backend IP on the local device or shared LAN/Wi-Fi /24 subnet."""
    local_ip = _detect_local_lan_ip()

    # 1. Fast check: backend running on this same device (e.g. laptop)
    if local_ip != "127.0.0.1" and _is_lumos_backend(local_ip, port=port, timeout=0.25):
        return local_ip
    if _is_lumos_backend("127.0.0.1", port=port, timeout=0.2):
        return "127.0.0.1"

    # 2. Scan the shared LAN/Wi-Fi /24 subnet (e.g. Raspberry Pi finding laptop backend)
    parts = local_ip.split(".")
    if len(parts) == 4 and local_ip != "127.0.0.1":
        prefix = f"{parts[0]}.{parts[1]}.{parts[2]}"
        candidates = [f"{prefix}.{i}" for i in range(1, 255) if f"{prefix}.{i}" != local_ip]
        with ThreadPoolExecutor(max_workers=48) as pool:
            futures = {pool.submit(_is_lumos_backend, ip, port, 0.55): ip for ip in candidates}
            for fut in as_completed(futures):
                try:
                    if fut.result():
                        return futures[fut]
                except Exception:
                    pass

    return None


_ENV_BACKEND = os.getenv("LUMOS_BACKEND_URL", "").strip()
_ENV_WS = os.getenv("LUMOS_WS_URL", "").strip()
_INITIAL_IP = (
    (discover_backend_ip() or _detect_local_lan_ip())
    if not (_ENV_BACKEND and _ENV_WS)
    else "127.0.0.1"
)


@dataclass
class DisplayConfig:
    backend_url: str = (_ENV_BACKEND or f"http://{_INITIAL_IP}:8000").rstrip("/")
    ws_url: str = _ENV_WS or f"ws://{_INITIAL_IP}:8000/ws/display"
    auto_discover: bool = not bool(_ENV_BACKEND)
    device_id: str = os.getenv("LUMOS_DEVICE_ID", "lumos-display-01")
    device_name: str = os.getenv("LUMOS_DEVICE_NAME", "LUMOS Desk Display")
    width: int = int(os.getenv("LUMOS_DISPLAY_WIDTH", "480"))
    height: int = int(os.getenv("LUMOS_DISPLAY_HEIGHT", "320"))
    scale: float = float(os.getenv("LUMOS_DISPLAY_SCALE", "1.0"))
    orientation: int = int(os.getenv("LUMOS_DISPLAY_ROTATION", "0"))  # 0 | 90 | 180 | 270
    fullscreen: bool = os.getenv("LUMOS_DISPLAY_FULLSCREEN", "true").lower() == "true"
    target_fps: int = int(os.getenv("LUMOS_DISPLAY_FPS", "30"))
    heartbeat_interval_seconds: float = float(os.getenv("LUMOS_HEARTBEAT_INTERVAL", "5.0"))
