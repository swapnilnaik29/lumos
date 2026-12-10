"""Analytics summary endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.schemas import AnalyticsSummaryOut
from app.services.analytics.service import compute_analytics_summary

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummaryOut)
def get_analytics_summary(db: Session = Depends(get_db)) -> AnalyticsSummaryOut:
    return AnalyticsSummaryOut(**compute_analytics_summary(db))
