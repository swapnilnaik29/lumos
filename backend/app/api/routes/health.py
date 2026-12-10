"""Health check endpoint."""

from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.schemas import HealthResponse
from app.services.camera.ingestion import camera_ingestion

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(request: Request, db: Session = Depends(get_db)) -> HealthResponse:
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    bench = getattr(request.app.state, "benchmark_result", None)
    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        database=db_status,
        inference_device=bench.selected_device if bench else "cpu",
        inference_reason=bench.reason if bench else "uninitialized",
        cpu_benchmark_ms=bench.cpu_ms if bench else 0.0,
        cuda_benchmark_ms=bench.cuda_ms if bench else None,
        camera_connected=camera_ingestion.is_connected(),
        camera_fps=camera_ingestion.get_fps(),
        timestamp=datetime.now(timezone.utc),
    )
