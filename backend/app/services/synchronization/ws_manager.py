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

    SEND_TIMEOUT_SECONDS = 2.0

    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = {
            "display": set(),
            "app": set(),
            "admin": set(),
        }
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None
        self._state_version: int = 1

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    @property
    def state_version(self) -> int:
        return self._state_version

    def bump_version(self) -> int:
        self._state_version += 1
        return self._state_version

    async def connect(self, channel: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._get_lock():
            self._channels.setdefault(channel, set()).add(websocket)
        logger.info("WebSocket connected on channel=%s", channel)

    async def disconnect(self, channel: str, websocket: WebSocket) -> None:
        async with self._get_lock():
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
        await asyncio.wait_for(websocket.send_json(message), timeout=self.SEND_TIMEOUT_SECONDS)

    async def broadcast(
        self,
        event_type: str,
        payload: dict[str, Any],
        channels: list[str] | None = None,
        bump: bool = True,
    ) -> int:
        lock = self._get_lock()
        async with lock:
            version = self.bump_version() if bump else self._state_version
            target_channels = channels or list(self._channels.keys())
            targets = [
                (ch, ws)
                for ch in target_channels
                for ws in list(self._channels.get(ch, set()))
            ]

        out_payload = payload
        if isinstance(payload, dict) and "state_version" in payload:
            out_payload = {**payload, "state_version": version}

        message = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "state_version": version,
            "payload": out_payload,
        }

        if not targets:
            return version

        async def _send_one(ws: WebSocket) -> None:
            await asyncio.wait_for(ws.send_json(message), timeout=self.SEND_TIMEOUT_SECONDS)

        results = await asyncio.gather(
            *(_send_one(ws) for _, ws in targets),
            return_exceptions=True,
        )
        dead = [
            target
            for target, res in zip(targets, results)
            if isinstance(res, BaseException)
        ]

        if dead:
            async with lock:
                for ch, ws in dead:
                    self._channels.get(ch, set()).discard(ws)

        return version


ws_manager = WebSocketManager()
