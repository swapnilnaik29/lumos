"""WebSocket connection manager for real-time state synchronization."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Manages WebSocket clients across display, app, and admin channels."""

    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = {
            "display": set(),
            "app": set(),
            "admin": set(),
        }
        self._lock = asyncio.Lock()
        self._state_version: int = 1

    @property
    def state_version(self) -> int:
        return self._state_version

    def bump_version(self) -> int:
        self._state_version += 1
        return self._state_version

    async def connect(self, channel: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._channels.setdefault(channel, set()).add(websocket)
        logger.info("WebSocket connected on channel=%s", channel)

    async def disconnect(self, channel: str, websocket: WebSocket) -> None:
        async with self._lock:
            clients = self._channels.get(channel)
            if clients and websocket in clients:
                clients.remove(websocket)
        logger.info("WebSocket disconnected on channel=%s", channel)

    async def send_personal(
        self, websocket: WebSocket, event_type: str, payload: dict[str, Any]
    ) -> None:
        message = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "state_version": self._state_version,
            "payload": payload,
        }
        await websocket.send_json(message)

    async def broadcast(
        self,
        event_type: str,
        payload: dict[str, Any],
        channels: list[str] | None = None,
        bump: bool = True,
    ) -> int:
        version = self.bump_version() if bump else self._state_version
        message = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "state_version": version,
            "payload": payload,
        }
        target_channels = channels or list(self._channels.keys())
        dead: list[tuple[str, WebSocket]] = []

        async with self._lock:
            targets = [
                (ch, ws)
                for ch in target_channels
                for ws in list(self._channels.get(ch, set()))
            ]

        for ch, ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append((ch, ws))

        if dead:
            async with self._lock:
                for ch, ws in dead:
                    self._channels.get(ch, set()).discard(ws)

        return version


ws_manager = WebSocketManager()
