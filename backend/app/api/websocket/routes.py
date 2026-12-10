"""WebSocket endpoints for Pi display, Flutter app, and Admin dashboard."""

from __future__ import annotations

import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.database.repositories.repositories import get_or_create_default_device
from app.database.session import SessionLocal
from app.models.models import Device
from app.services.devices.service import compute_device_status
from app.services.display_state import build_display_state_snapshot
from app.services.synchronization.ws_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


async def _handle_ws_channel(channel: str, websocket: WebSocket) -> None:
    await ws_manager.connect(channel, websocket)
    try:
        # Send immediate full snapshot on connect / reconnect
        with SessionLocal() as db:
            if channel == "admin":
                get_or_create_default_device(db)
                devices = db.query(Device).all()
                await ws_manager.send_personal(
                    websocket,
                    "devices_snapshot",
                    {"devices": [compute_device_status(d) for d in devices]},
                )
            else:
                snap = build_display_state_snapshot(db)
                await ws_manager.send_personal(websocket, "state_snapshot", snap)

        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            action = msg.get("action")
            if action == "request_snapshot":
                with SessionLocal() as db:
                    snap = build_display_state_snapshot(db)
                    await ws_manager.send_personal(websocket, "state_snapshot", snap)
            elif action == "ping":
                await ws_manager.send_personal(websocket, "pong", {})

    except WebSocketDisconnect:
        await ws_manager.disconnect(channel, websocket)
    except Exception as exc:
        logger.debug("WebSocket error on channel=%s: %s", channel, exc)
        await ws_manager.disconnect(channel, websocket)


@router.websocket("/ws/display")
async def ws_display(websocket: WebSocket) -> None:
    await _handle_ws_channel("display", websocket)


@router.websocket("/ws/app")
async def ws_app(websocket: WebSocket) -> None:
    await _handle_ws_channel("app", websocket)


@router.websocket("/ws/admin")
async def ws_admin(websocket: WebSocket) -> None:
    await _handle_ws_channel("admin", websocket)
