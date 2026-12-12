"""Non-blocking backend REST + WebSocket client for Pygame display."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import platform
import threading
import time
from collections import deque
from typing import Any

import requests
import websockets
from PIL import Image

from lumos.config.settings import DisplayConfig, derive_ws_url, discover_backend_ip

logger = logging.getLogger("lumos.display.net")

# All backend WebSocket event types whose payload is a full DisplayStateSnapshot
SNAPSHOT_EVENT_TYPES = frozenset({
    "state_snapshot",
    "desk_timer_updated",
    "alarms_updated",
    "reminders_updated",
    "tasks_updated",
    "session_started",
    "session_stopped",
    "session_paused",
    "session_resumed",
})


class BackendClient:
    """Runs WebSocket sync, REST snapshot recovery, and heartbeats off the render thread."""

    def __init__(self, config: DisplayConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._ws_thread: threading.Thread | None = None
        self._hb_thread: threading.Thread | None = None

        self._connected: bool = False
        self._snapshot: dict[str, Any] | None = None
        self._qr_data: dict[str, Any] | None = None
        self._events: deque[dict[str, Any]] = deque(maxlen=32)

    def _run_async_rest(self, fn) -> None:
        threading.Thread(target=fn, daemon=True).start()

    def create_task(self, title: str, priority: str = "medium") -> None:
        def _job():
            try:
                requests.post(
                    f"{self.config.backend_url}/api/tasks",
                    json={"title": title, "priority": priority},
                    timeout=3.0,
                )
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def update_task(self, task_id: int, **fields) -> None:
        def _job():
            try:
                requests.put(
                    f"{self.config.backend_url}/api/tasks/{task_id}",
                    json=fields,
                    timeout=3.0,
                )
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def delete_task(self, task_id: int) -> None:
        def _job():
            try:
                requests.delete(f"{self.config.backend_url}/api/tasks/{task_id}", timeout=3.0)
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def create_reminder(self, title: str, remind_at_iso: str) -> None:
        def _job():
            try:
                requests.post(
                    f"{self.config.backend_url}/api/reminders",
                    json={"title": title, "remind_at": remind_at_iso},
                    timeout=3.0,
                )
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def update_reminder(self, reminder_id: int, **fields) -> None:
        def _job():
            try:
                requests.put(
                    f"{self.config.backend_url}/api/reminders/{reminder_id}",
                    json=fields,
                    timeout=3.0,
                )
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def delete_reminder(self, reminder_id: int) -> None:
        def _job():
            try:
                requests.delete(f"{self.config.backend_url}/api/reminders/{reminder_id}", timeout=3.0)
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def create_alarm(self, label: str, time_hhmm: str, enabled: bool = True) -> None:
        def _job():
            try:
                requests.post(
                    f"{self.config.backend_url}/api/alarms",
                    json={"label": label, "time_hhmm": time_hhmm, "enabled": enabled},
                    timeout=3.0,
                )
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def update_alarm(self, alarm_id: int, **fields) -> None:
        def _job():
            try:
                requests.put(
                    f"{self.config.backend_url}/api/alarms/{alarm_id}",
                    json=fields,
                    timeout=3.0,
                )
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def delete_alarm(self, alarm_id: int) -> None:
        def _job():
            try:
                requests.delete(f"{self.config.backend_url}/api/alarms/{alarm_id}", timeout=3.0)
            except requests.RequestException:
                pass
        self._run_async_rest(_job)

    def start(self) -> None:
        self._stop_event.clear()
        self._ws_thread = threading.Thread(target=self._run_ws_loop, name="display-ws", daemon=True)
        self._hb_thread = threading.Thread(target=self._run_heartbeat_loop, name="display-hb", daemon=True)
        self._ws_thread.start()
        self._hb_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._ws_thread:
            self._ws_thread.join(timeout=2.0)
        if self._hb_thread:
            self._hb_thread.join(timeout=2.0)

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def get_snapshot(self) -> dict[str, Any] | None:
        with self._lock:
            return self._snapshot

    def get_qr_data(self) -> dict[str, Any] | None:
        with self._lock:
            return self._qr_data

    def pop_events(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._events)
            self._events.clear()
            return items

    def _store_snapshot(self, data: dict[str, Any]) -> None:
        snap = dict(data)
        snap["_received_mono"] = time.monotonic()
        with self._lock:
            self._snapshot = snap

    def _fetch_initial_snapshot(self) -> None:
        try:
            resp = requests.get(f"{self.config.backend_url}/api/display/state", timeout=3.0)
            if resp.status_code == 200:
                data = resp.json()
                self._store_snapshot(data)
                if not data.get("registered", False):
                    self._fetch_pairing_qr()
        except requests.RequestException as exc:
            logger.debug("Initial snapshot fetch failed: %s", exc)

    def _fetch_pairing_qr(self) -> None:
        try:
            resp = requests.get(
                f"{self.config.backend_url}/api/device/pairing/qr",
                params={"device_id": self.config.device_id},
                timeout=3.0,
            )
            if resp.status_code == 200:
                qr_json = resp.json()
                raw_png = base64.b64decode(qr_json["qr_image_base64"])
                pil_img = Image.open(io.BytesIO(raw_png)).convert("RGB").resize((176, 176))
                qr_json["_pil_image"] = pil_img
                with self._lock:
                    self._qr_data = qr_json
        except Exception as exc:
            logger.debug("Failed to fetch pairing QR: %s", exc)

    def _run_heartbeat_loop(self) -> None:
        session = requests.Session()
        hw_info = f"{platform.system()} {platform.machine()} Python {platform.python_version()}"
        while not self._stop_event.is_set():
            try:
                session.post(
                    f"{self.config.backend_url}/api/device/heartbeat",
                    json={
                        "device_id": self.config.device_id,
                        "name": self.config.device_name,
                        "device_type": "display",
                        "firmware_or_app_version": "1.0.0",
                        "hardware_info": hw_info,
                    },
                    timeout=2.5,
                )
            except requests.RequestException:
                pass
            self._stop_event.wait(self.config.heartbeat_interval_seconds)

    def _run_ws_loop(self) -> None:
        asyncio.run(self._ws_async_loop())

    async def _ws_async_loop(self) -> None:
        await asyncio.to_thread(self._fetch_initial_snapshot)
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(self.config.ws_url, ping_interval=10, ping_timeout=5) as ws:
                    with self._lock:
                        self._connected = True
                    logger.info("Connected to backend WebSocket: %s", self.config.ws_url)
                    # Request fresh full snapshot on reconnect
                    await ws.send(json.dumps({"action": "request_snapshot"}))

                    while not self._stop_event.is_set():
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue

                        try:
                            msg = json.loads(raw)
                        except json.JSONDecodeError:
                            continue

                        ev_type = msg.get("event_type")
                        payload = msg.get("payload")
                        if not isinstance(payload, dict):
                            payload = {}

                        if ev_type in SNAPSHOT_EVENT_TYPES:
                            self._store_snapshot(payload)
                            if not payload.get("registered", False):
                                await asyncio.to_thread(self._fetch_pairing_qr)
                        else:
                            with self._lock:
                                self._events.append(msg)
                            if ev_type == "pairing_reset":
                                await asyncio.to_thread(self._fetch_pairing_qr)

            except Exception as exc:
                with self._lock:
                    self._connected = False
                logger.warning("WebSocket disconnected from %s (%s); retrying...", self.config.ws_url, exc)
                if self.config.auto_discover and not self._stop_event.is_set():
                    found_ip = await asyncio.to_thread(discover_backend_ip)
                    if found_ip:
                        new_http = f"http://{found_ip}:8000"
                        new_ws = derive_ws_url(new_http, "/ws/display")
                        if new_http != self.config.backend_url:
                            self.config.backend_url = new_http
                            self.config.ws_url = new_ws
                            logger.info("Discovered LUMOS backend at %s", new_http)
                            await asyncio.to_thread(self._fetch_initial_snapshot)
                await asyncio.sleep(2.0)
