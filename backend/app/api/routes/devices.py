"""Device status, QR pairing, heartbeat, and admin control routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.repositories.repositories import get_or_create_default_device
from app.database.session import get_db
from app.models.models import Device
from app.schemas.schemas import (
    DeviceAdminUpdateIn,
    DeviceHeartbeatIn,
    DeviceStatusOut,
    PairingQRResponse,
    PairingSubmitIn,
    PairingSubmitOut,
)
from app.services.devices.service import (
    compute_device_status,
    generate_pairing_qr,
    record_heartbeat,
    reset_pairing,
    submit_pairing,
)
from app.services.display_state import build_display_state_snapshot
from app.services.synchronization.ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["devices"])


@router.get("/device/status", response_model=DeviceStatusOut)
def get_default_device_status(
    device_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DeviceStatusOut:
    if device_id:
        device = db.query(Device).filter(Device.device_id == device_id).first()
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
    else:
        device = get_or_create_default_device(db)
    return DeviceStatusOut(**compute_device_status(device))


@router.get("/devices", response_model=list[DeviceStatusOut])
def list_devices(db: Session = Depends(get_db)) -> list[DeviceStatusOut]:
    get_or_create_default_device(db)
    devices = db.query(Device).order_by(Device.id.asc()).all()
    return [DeviceStatusOut(**compute_device_status(d)) for d in devices]


@router.get("/device/pairing/qr", response_model=PairingQRResponse)
def get_pairing_qr(
    device_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PairingQRResponse:
    return PairingQRResponse(**generate_pairing_qr(db, device_id=device_id))


@router.post("/device/pair", response_model=PairingSubmitOut)
async def pair_device(
    body: PairingSubmitIn,
    db: Session = Depends(get_db),
) -> PairingSubmitOut:
    ok, reason, _ = submit_pairing(
        db=db,
        device_id=body.device_id,
        pairing_token=body.pairing_token,
        user_name=body.user_name,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=reason)

    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast(
        "pairing_completed",
        {"device_id": body.device_id, "user_name": body.user_name.strip()},
        channels=["display", "app", "admin"],
    )
    await ws_manager.broadcast("state_snapshot", snap, channels=["display", "app"])
    return PairingSubmitOut(
        success=True,
        device_id=body.device_id,
        user_name=body.user_name.strip(),
        registered=True,
    )


@router.post("/device/reset", response_model=DeviceStatusOut)
async def reset_device_pairing(
    device_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DeviceStatusOut:
    device = reset_pairing(db, device_id=device_id)
    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast("pairing_reset", {"device_id": device.device_id}, channels=["display", "app", "admin"])
    await ws_manager.broadcast("state_snapshot", snap, channels=["display", "app"])
    return DeviceStatusOut(**compute_device_status(device))


@router.post("/device/heartbeat", response_model=DeviceStatusOut)
async def device_heartbeat(
    body: DeviceHeartbeatIn,
    db: Session = Depends(get_db),
) -> DeviceStatusOut:
    device = record_heartbeat(
        db=db,
        device_id=body.device_id,
        name=body.name,
        device_type=body.device_type,
        firmware_or_app_version=body.firmware_or_app_version,
        hardware_info=body.hardware_info,
    )
    status = compute_device_status(device)
    await ws_manager.broadcast("device_status", status, channels=["admin"], bump=False)
    return DeviceStatusOut(**status)


@router.patch("/device/{device_id}/admin", response_model=DeviceStatusOut)
async def update_device_admin_state(
    device_id: str,
    body: DeviceAdminUpdateIn,
    db: Session = Depends(get_db),
) -> DeviceStatusOut:
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    if body.admin_enabled is not None:
        device.admin_enabled = body.admin_enabled
    if body.name is not None:
        device.name = body.name.strip()
    db.commit()
    db.refresh(device)
    status = compute_device_status(device)
    await ws_manager.broadcast("device_status", status, channels=["admin", "display"])
    return DeviceStatusOut(**status)
