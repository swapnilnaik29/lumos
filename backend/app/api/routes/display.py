"""Display state snapshot endpoint for initial load and reconnect recovery."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.display_state import build_display_state_snapshot

router = APIRouter(prefix="/api/display", tags=["display"])


@router.get("/state")
def get_display_state(db: Session = Depends(get_db)) -> dict:
    return build_display_state_snapshot(db)
