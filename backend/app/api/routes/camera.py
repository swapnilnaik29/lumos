"""Hardware-independent camera frame ingestion endpoints.

Both the temporary laptop webcam publisher and future ESP32-CAM firmware
post JPEG frames to POST /api/v1/camera/frame using this same contract.
"""

from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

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
    """Accept multipart JPEG frame (or raw image/jpeg body) from any camera source."""
    if frame is not None:
        jpeg_bytes = await frame.read()
    else:
        jpeg_bytes = await request.body()

    if not jpeg_bytes:
        raise HTTPException(status_code=400, detail="Empty frame payload")

    accepted, dropped_prev = camera_ingestion.ingest_jpeg(
        jpeg_bytes=jpeg_bytes,
        device_id=device_id,
        sequence=sequence,
        client_timestamp=timestamp,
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


@router.get("/stats")
def camera_stats() -> dict:
    return camera_ingestion.get_stats()
