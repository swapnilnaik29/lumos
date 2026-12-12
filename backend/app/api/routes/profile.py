"""User profile routes (name and Normal-mode posture setting)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.repositories.repositories import get_or_create_profile
from app.database.session import get_db
from app.schemas.schemas import UserProfileOut, UserProfileUpdate
from app.services.display_state import build_display_state_snapshot
from app.services.sessions.engine import session_engine
from app.services.synchronization.ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["profile"])


def _build_profile_out(db: Session, profile) -> UserProfileOut:
    mode = session_engine.get_mode()
    eff = session_engine.get_effective_posture_enabled(db)
    note = None
    if mode == "study":
        note = "Study mode forces posture detection ON."
    elif mode == "break":
        note = "Break mode forces posture detection OFF."
    return UserProfileOut(
        id=profile.id,
        name=profile.name,
        normal_posture_enabled=profile.normal_posture_enabled,
        ui_theme=getattr(profile, "ui_theme", "pastel") or "pastel",
        effective_posture_enabled=eff,
        mode_override_note=note,
        updated_at=profile.updated_at,
    )


@router.get("/profile", response_model=UserProfileOut)
def get_profile(db: Session = Depends(get_db)) -> UserProfileOut:
    profile = get_or_create_profile(db)
    return _build_profile_out(db, profile)


@router.put("/profile", response_model=UserProfileOut)
async def update_profile(
    body: UserProfileUpdate,
    db: Session = Depends(get_db),
) -> UserProfileOut:
    profile = get_or_create_profile(db)
    theme_changed = False
    if body.name is not None:
        profile.name = body.name.strip()
    if body.normal_posture_enabled is not None:
        profile.normal_posture_enabled = body.normal_posture_enabled
    if body.ui_theme is not None and body.ui_theme != getattr(profile, "ui_theme", "pastel"):
        profile.ui_theme = body.ui_theme
        theme_changed = True
    db.commit()
    db.refresh(profile)
    if body.normal_posture_enabled is not None:
        session_engine.sync_posture_setting(db)

    if theme_changed:
        await ws_manager.broadcast(
            "theme_updated",
            {"ui_theme": profile.ui_theme},
            channels=["display", "app"],
        )
    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast("state_snapshot", snap, channels=["display", "app"])
    return _build_profile_out(db, profile)
