"""REST routes for Clock-tab Stopwatch and Countdown Timer."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.desk_timer import desk_timer_service
from app.services.display_state import build_display_state_snapshot
from app.services.synchronization.ws_manager import ws_manager

router = APIRouter(prefix="/api/v1/desk-timer", tags=["desk-timer"])


class StartTimerRequest(BaseModel):
    duration_seconds: int = Field(ge=1, le=86400)
    label: str = "Timer"


async def _broadcast_timer(db: Session) -> dict[str, Any]:
    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast("desk_timer_updated", snap, channels=["display", "app"])
    return snap["desk_timer"]


@router.get("/status")
def get_desk_timer_status() -> dict[str, Any]:
    return desk_timer_service.to_dict()


@router.post("/stopwatch/start")
async def start_stopwatch(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.start_stopwatch()
    return await _broadcast_timer(db)


@router.post("/stopwatch/pause")
async def pause_stopwatch(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.pause_stopwatch()
    return await _broadcast_timer(db)


@router.post("/stopwatch/resume")
async def resume_stopwatch(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.resume_stopwatch()
    return await _broadcast_timer(db)


@router.post("/stopwatch/reset")
async def reset_stopwatch(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.reset_stopwatch()
    return await _broadcast_timer(db)


@router.post("/timer/start")
async def start_timer(req: StartTimerRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.start_timer(duration_seconds=req.duration_seconds, label=req.label)
    return await _broadcast_timer(db)


@router.post("/timer/pause")
async def pause_timer(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.pause_timer()
    return await _broadcast_timer(db)


@router.post("/timer/resume")
async def resume_timer(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.resume_timer()
    return await _broadcast_timer(db)


@router.post("/timer/cancel")
async def cancel_timer(db: Session = Depends(get_db)) -> dict[str, Any]:
    desk_timer_service.cancel_timer()
    return await _broadcast_timer(db)
