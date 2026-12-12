"""Hardware-independent camera frame ingestion and live stream endpoints.

Both the temporary laptop webcam publisher and future ESP32-CAM firmware
post JPEG frames to POST /api/v1/camera/frame using this same contract.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import time
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse

from app.schemas.schemas import CameraFrameAck
from app.services.camera.ingestion import camera_ingestion

router = APIRouter(prefix="/api/v1/camera", tags=["camera"])


@router.post("/frame", response_model=CameraFrameAck)
async def ingest_camera_frame(
    request: Request,
    device_id: str = Form("cam-01"),
    sequence: int = Form(0),
    timestamp: float = Form(0.0),
    frame: UploadFile | None = File(None),
) -> CameraFrameAck:
    """Accept multipart JPEG frame (or raw image/jpeg body) and return immediately."""
    t0 = time.perf_counter()
    if frame is not None:
        jpeg_bytes = await frame.read()
    else:
        jpeg_bytes = await request.body()
        device_id = request.headers.get("x-device-id", device_id)
        try:
            sequence = int(request.headers.get("x-sequence", sequence))
        except ValueError:
            pass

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
def get_latest_frame_jpeg() -> Response:
    jpeg = camera_ingestion.get_latest_jpeg()
    if not jpeg:
        raise HTTPException(status_code=404, detail="No camera frame available yet")
    return Response(content=jpeg, media_type="image/jpeg")


@router.get("/stream")
async def stream_mjpeg():
    """Live MJPEG stream of incoming camera frames for the Admin portal."""
    async def _gen():
        last_bytes: bytes | None = None
        while True:
            jpeg = camera_ingestion.get_latest_jpeg()
            if jpeg is not None and jpeg is not last_bytes:
                last_bytes = jpeg
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                    + jpeg
                    + b"\r\n"
                )
            await asyncio.sleep(0.05)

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
def camera_stats() -> dict:
    return camera_ingestion.get_stats()
