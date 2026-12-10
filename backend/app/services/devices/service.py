"""Device registration, QR pairing, heartbeat connectivity, and admin controls."""

from __future__ import annotations

import base64
import io
import json
import secrets
from datetime import datetime, timezone

import qrcode
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.repositories.repositories import (
    get_or_create_default_device,
    get_or_create_profile,
)
from app.models.models import Device


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_device_status(device: Device) -> dict:
    """Compute observed connectivity strictly from heartbeat freshness."""
    settings = get_settings()
    now = _utcnow()
    age: float | None = None
    connected = False

    if device.last_heartbeat_at is not None:
        age = max(0.0, (now - _as_utc(device.last_heartbeat_at)).total_seconds())
        connected = age <= settings.heartbeat_timeout_seconds

    return {
        "device_id": device.device_id,
        "name": device.name,
        "device_type": device.device_type,
        "registered": device.registered,
        "admin_enabled": device.admin_enabled,
        "connected": connected,
        "last_heartbeat_at": device.last_heartbeat_at,
        "heartbeat_age_seconds": round(age, 1) if age is not None else None,
        "firmware_or_app_version": device.firmware_or_app_version,
        "hardware_info": device.hardware_info,
    }


def generate_pairing_qr(db: Session, device_id: str | None = None) -> dict:
    """Generate a backend pairing token and QR payload for single-device demo pairing."""
    device = (
        db.query(Device).filter(Device.device_id == device_id).first()
        if device_id
        else get_or_create_default_device(db)
    )
    if device is None:
        device = get_or_create_default_device(db)

    if not device.pairing_token:
        device.pairing_token = secrets.token_urlsafe(16)
        db.commit()
        db.refresh(device)

    payload_dict = {
        "type": "lumos_pair",
        "device_id": device.device_id,
        "pairing_token": device.pairing_token,
    }
    qr_payload = json.dumps(payload_dict, separators=(",", ":"))

    img = qrcode.make(qr_payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    return {
        "device_id": device.device_id,
        "pairing_token": device.pairing_token,
        "qr_payload": qr_payload,
        "qr_image_base64": qr_b64,
        "registered": device.registered,
    }


def submit_pairing(db: Session, device_id: str, pairing_token: str, user_name: str) -> tuple[bool, str, Device | None]:
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if device is None:
        return False, "device_not_found", None
    if not device.pairing_token or device.pairing_token != pairing_token:
        return False, "invalid_pairing_token", device

    profile = get_or_create_profile(db)
    profile.name = user_name.strip()
    device.registered = True
    db.commit()
    db.refresh(device)
    return True, "paired", device


def reset_pairing(db: Session, device_id: str | None = None) -> Device:
    """Developer/admin reset to repeat the QR pairing demo."""
    device = (
        db.query(Device).filter(Device.device_id == device_id).first()
        if device_id
        else get_or_create_default_device(db)
    )
    if device is None:
        device = get_or_create_default_device(db)

    device.registered = False
    device.pairing_token = secrets.token_urlsafe(16)
    db.commit()
    db.refresh(device)
    return device


def record_heartbeat(
    db: Session,
    device_id: str,
    name: str | None = None,
    device_type: str = "display",
    firmware_or_app_version: str | None = None,
    hardware_info: str | None = None,
) -> Device:
    device = db.query(Device).filter(Device.device_id == device_id).first()
    if device is None:
        device = Device(
            device_id=device_id,
            name=name or device_id,
            device_type=device_type,
            registered=False,
            admin_enabled=True,
        )
        db.add(device)

    device.last_heartbeat_at = _utcnow()
    if name:
        device.name = name
    if firmware_or_app_version:
        device.firmware_or_app_version = firmware_or_app_version
    if hardware_info:
        device.hardware_info = hardware_info

    db.commit()
    db.refresh(device)
    return device
