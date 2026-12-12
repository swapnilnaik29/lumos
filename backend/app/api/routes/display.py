"""Display state snapshot endpoint for initial load and reconnect recovery."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.display_state import build_display_state_snapshot
from app.services.sessions.engine import session_engine
from app.services.synchronization.ws_manager import ws_manager

router = APIRouter(prefix="/api/display", tags=["display"])
swipe_router = APIRouter(tags=["display"])


@router.get("/state")
def get_display_state(db: Session = Depends(get_db)) -> dict:
    return build_display_state_snapshot(db)


@swipe_router.post("/swipe")
async def swipe_display(
    request: Request,
    direction: int | None = Query(default=None),
    value: int | None = Query(default=None),
) -> dict[str, Any]:
    """Trigger Raspberry Pi UI horizontal swipe via LAN POST /swipe (0=left, 1=right)."""
    code: int | None = direction if direction is not None else value
    if code is None:
        raw = (await request.body()).decode("utf-8", errors="ignore").strip()
        if raw in {"0", "1"}:
            code = int(raw)
        elif raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, int) and not isinstance(parsed, bool):
                    code = parsed
                elif isinstance(parsed, dict):
                    for key in ("direction", "value", "swipe", "code"):
                        if key in parsed and not isinstance(parsed[key], bool):
                            code = int(parsed[key])
                            break
            except Exception:
                pass

    if code not in (0, 1):
        raise HTTPException(status_code=400, detail="Expected 0 (left) or 1 (right).")

    swipe_dir = "left" if code == 0 else "right"
    session_engine.record_gesture(f"swipe_{swipe_dir}", "accepted")
    await ws_manager.broadcast(
        "gesture_navigation",
        {"direction": swipe_dir, "gesture": f"swipe_{swipe_dir}", "source": "api_swipe"},
        channels=["display", "app"],
    )
    return {"status": "ok", "code": code, "direction": swipe_dir}
