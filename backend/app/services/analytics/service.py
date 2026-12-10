"""Analytics aggregation following LUMOS specification rules.

- Focused time = sum of valid focus intervals.
- Attention % = attentive / (attentive + inattentive). Unknown excluded.
- Posture % = correct / (correct + incorrect). Unknown excluded.
- Normal-mode presence tracked separately from study session metrics.
"""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.models import (
    AttentionEvent,
    PostureEvent,
    PresenceInterval,
    StudySession,
)


def compute_analytics_summary(db: Session) -> dict:
    sessions = db.query(StudySession).all()
    total_sessions = len(sessions)
    total_elapsed = sum(s.elapsed_seconds for s in sessions)
    total_focused = sum(s.focused_seconds for s in sessions)
    total_break = sum(s.break_seconds for s in sessions)

    now_utc = datetime.now(timezone.utc)
    today_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)

    today_sessions_list = [
        s for s in sessions
        if (s.started_at if s.started_at.tzinfo else s.started_at.replace(tzinfo=timezone.utc)) >= today_start
    ]
    today_focused = sum(s.focused_seconds for s in today_sessions_list)

    # Normal-mode presence duration (separate from study)
    normal_presence = (
        db.query(func.coalesce(func.sum(PresenceInterval.duration_seconds), 0.0))
        .filter(PresenceInterval.mode == "normal", PresenceInterval.present.is_(True))
        .scalar()
        or 0.0
    )

    # Attention % (unknown excluded from valid denominator)
    attentive_sec = (
        db.query(func.coalesce(func.sum(AttentionEvent.duration_seconds), 0.0))
        .filter(AttentionEvent.state == "attentive")
        .scalar()
        or 0.0
    )
    inattentive_sec = (
        db.query(func.coalesce(func.sum(AttentionEvent.duration_seconds), 0.0))
        .filter(AttentionEvent.state == "inattentive")
        .scalar()
        or 0.0
    )
    valid_att_total = attentive_sec + inattentive_sec
    attention_pct = round((attentive_sec / valid_att_total) * 100.0, 1) if valid_att_total > 0 else None

    # Posture % (unknown excluded from valid denominator)
    correct_posture_sec = (
        db.query(func.coalesce(func.sum(PostureEvent.duration_seconds), 0.0))
        .filter(PostureEvent.state == "correct")
        .scalar()
        or 0.0
    )
    incorrect_posture_sec = (
        db.query(func.coalesce(func.sum(PostureEvent.duration_seconds), 0.0))
        .filter(PostureEvent.state == "incorrect")
        .scalar()
        or 0.0
    )
    valid_pos_total = correct_posture_sec + incorrect_posture_sec
    posture_pct = round((correct_posture_sec / valid_pos_total) * 100.0, 1) if valid_pos_total > 0 else None

    return {
        "total_sessions": total_sessions,
        "total_elapsed_study_seconds": round(total_elapsed, 1),
        "total_focused_seconds": round(total_focused, 1),
        "total_break_seconds": round(total_break, 1),
        "normal_presence_seconds": round(float(normal_presence), 1),
        "attention_percent": attention_pct,
        "posture_percent": posture_pct,
        "incorrect_posture_seconds": round(float(incorrect_posture_sec), 1),
        "today_focused_seconds": round(today_focused, 1),
        "today_sessions": len(today_sessions_list),
    }
