"""Hardware-independent camera frame ingestion and live stream endpoints.

Supports both:
- multipart/form-data (fields: device_id, sequence, timestamp, file: frame)
- raw image/jpeg body (headers: X-Device-Id, X-Sequence, X-Timestamp)
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import time
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from app.schemas.schemas import CameraFrameAck
from app.services.camera.ingestion import camera_ingestion

router = APIRouter(prefix="/api/v1/camera", tags=["camera"])

MJPEG_POLL_INTERVAL_SECONDS = 0.015  # ~66 Hz wake check; yields immediately when new frame arrives
MJPEG_MIN_FRAME_INTERVAL_SECONDS = 1.0 / 30.0  # Cap browser stream at smooth 30 FPS


@router.post("/frame", response_model=CameraFrameAck)
async def ingest_camera_frame(request: Request) -> CameraFrameAck:
    """Accept multipart JPEG frame or raw image/jpeg body and return immediately."""
    t0 = time.perf_counter()
    device_id = request.headers.get("x-device-id", "cam-01")
    sequence = 0
    timestamp = 0.0
    try:
        sequence = int(request.headers.get("x-sequence", "0"))
    except ValueError:
        sequence = 0
    try:
        timestamp = float(request.headers.get("x-timestamp", "0.0"))
    except ValueError:
        timestamp = 0.0

    content_type = (request.headers.get("content-type") or "").lower()
    jpeg_bytes = b""

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        raw_device_id = form.get("device_id")
        if isinstance(raw_device_id, str) and raw_device_id:
            device_id = raw_device_id
        raw_seq = form.get("sequence")
        if isinstance(raw_seq, str):
            try:
                sequence = int(raw_seq)
            except ValueError:
                pass
        raw_ts = form.get("timestamp")
        if isinstance(raw_ts, str):
            try:
                timestamp = float(raw_ts)
            except ValueError:
                pass

        frame_field = form.get("frame")
        if frame_field is not None and hasattr(frame_field, "read"):
            jpeg_bytes = await frame_field.read()
        elif isinstance(frame_field, (bytes, bytearray)):
            jpeg_bytes = bytes(frame_field)
    else:
        jpeg_bytes = await request.body()

    if not jpeg_bytes:
        raise HTTPException(status_code=400, detail="Empty frame payload")

    receive_ms = (time.perf_counter() - t0) * 1000.0
    accepted, dropped_prev = camera_ingestion.ingest_jpeg(
        jpeg_bytes=jpeg_bytes,
        device_id=device_id,
        sequence=sequence,
        client_timestamp=timestamp,
        receive_ms=receive_ms,
    )
    if not accepted:
        raise HTTPException(status_code=400, detail="Invalid JPEG image")

    return CameraFrameAck(
        accepted=True,
        device_id=device_id,
        sequence=sequence,
        received_at=datetime.now(timezone.utc),
        dropped_previous=dropped_prev,
    )


@router.get("/latest.jpg")
async def get_latest_frame_jpeg() -> Response:
    jpeg = camera_ingestion.get_latest_jpeg()
    if not jpeg:
        raise HTTPException(status_code=404, detail="No camera frame available yet")
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@router.get("/stream")
async def stream_mjpeg(request: Request):
    """Live MJPEG stream of incoming camera frames for the Admin portal."""

    async def _gen():
        last_version = -1
        last_sent_mono = 0.0
        while True:
            if await request.is_disconnected():
                break
            jpeg, version = camera_ingestion.get_latest_jpeg_with_version()
            now_mono = time.monotonic()
            if (
                jpeg is not None
                and version != last_version
                and (now_mono - last_sent_mono) >= MJPEG_MIN_FRAME_INTERVAL_SECONDS
            ):
                last_version = version
                last_sent_mono = now_mono
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                    + jpeg
                    + b"\r\n"
                )
                await asyncio.sleep(0.005)
            else:
                await asyncio.sleep(MJPEG_POLL_INTERVAL_SECONDS)

    return StreamingResponse(
        _gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/stats")
async def camera_stats() -> dict:
    return camera_ingestion.get_stats()
