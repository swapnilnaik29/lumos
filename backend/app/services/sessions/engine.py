"""Authoritative mode state machine, Pomodoro scheduler, and focus-time gate."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.repositories.repositories import get_or_create_profile
from app.database.session import SessionLocal
from app.models.models import (
    AttentionEvent,
    FocusInterval,
    PostureEvent,
    PresenceInterval,
    SessionSegment,
    StudySession,
)

logger = logging.getLogger(__name__)

ModeType = Literal["normal", "study", "break"]


class SessionFocusEngine:
    """Owns the authoritative mode, active study/break session, and focus gating."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mode: ModeType = "normal"
        self._active_session_id: int | None = None
        self._current_segment_id: int | None = None
        self._current_phase: str | None = None  # "study" | "short_break" | "long_break"
        self._current_cycle: int = 0
        self._phase_started_at: datetime | None = None
        self._phase_planned_seconds: float | None = None
        self._last_tick_at: datetime | None = None

        # Focus gate state
        self._focus_active: bool = False
        self._pause_reason: str | None = None
        self._open_focus_interval_id: int | None = None
        self._manual_paused: bool = False
        self._paused_at: datetime | None = None

        # Open observation interval IDs for analytics persistence
        self._open_posture_event_id: int | None = None
        self._last_posture_key: tuple[str, str, str | None] | None = None

        self._open_presence_interval_id: int | None = None
        self._last_presence_key: tuple[str, bool] | None = None

        self._open_attention_event_id: int | None = None
        self._last_attention_key: tuple[str, str | None] | None = None
        self._last_db_commit_at: datetime | None = None

        # Latest vision snapshot (in-memory for fast state reads)
        self.latest_presence: bool = False
        self.latest_posture_state: Literal["correct", "incorrect", "unknown"] = "unknown"
        self.latest_posture_reason: str | None = "no_camera_frames"
        self.latest_posture_quality: float = 0.0
        self.latest_attention_state: Literal["attentive", "inattentive", "unknown"] = "unknown"
        self.latest_attention_reason: str | None = "attention_disabled"
        self.latest_gesture: str | None = None
        self.latest_gesture_status: str | None = None
        self.latest_inference_ms: float = 0.0
        self.latest_vision_updated_at: datetime | None = None

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _as_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    def get_mode(self) -> ModeType:
        with self._lock:
            return self._mode

    def get_effective_posture_enabled(self, db: Session) -> bool:
        with self._lock:
            if self._mode == "study":
                return True
            if self._mode == "break":
                return False
            profile = get_or_create_profile(db)
            return bool(profile.normal_posture_enabled)

    def is_attention_enabled(self) -> bool:
        with self._lock:
            return self._mode == "study"

    def record_gesture(self, gesture: str, status: str) -> None:
        """Thread-safely record latest recognized gesture and status."""
        with self._lock:
            self.latest_gesture = gesture
            self.latest_gesture_status = status

    def get_vision_snapshot(self) -> dict:
        """Return a thread-safe, consistent snapshot of latest vision fields."""
        with self._lock:
            return {
                "presence": self.latest_presence,
                "posture_state": self.latest_posture_state,
                "posture_reason": self.latest_posture_reason,
                "posture_quality": self.latest_posture_quality,
                "attention_state": self.latest_attention_state,
                "attention_reason": self.latest_attention_reason,
                "last_gesture": self.latest_gesture,
                "last_gesture_status": self.latest_gesture_status,
                "inference_latency_ms": self.latest_inference_ms,
                "updated_at": self.latest_vision_updated_at,
            }

    def sync_posture_setting(self, db: Session) -> None:
        """Immediately reflect posture enable/disable changes without waiting for next frame."""
        with self._lock:
            eff_posture = self.get_effective_posture_enabled(db)
            if not eff_posture:
                now = self._utcnow()
                self._close_open_posture_event(db, now)
                self.latest_posture_state = "unknown"
                self.latest_posture_reason = "posture_disabled"
                self.latest_posture_quality = 0.0
                db.commit()

    def start_session(
        self,
        db: Session,
        session_type: Literal["simple", "pomodoro"],
        study_minutes: int | None = None,
        short_break_minutes: int | None = None,
        long_break_minutes: int | None = None,
        cycles_before_long_break: int | None = None,
    ) -> StudySession:
        """Start a new Study session (called only via Flutter API)."""
        settings = get_settings()
        with self._lock:
            if self._active_session_id is not None:
                self.stop_session(db)

            now = self._utcnow()
            s_min = study_minutes or settings.pomodoro_study_minutes
            sb_min = short_break_minutes or settings.pomodoro_short_break_minutes
            lb_min = long_break_minutes or settings.pomodoro_long_break_minutes
            cycles = cycles_before_long_break or settings.pomodoro_cycles_before_long_break

            session = StudySession(
                session_type=session_type,
                status="active",
                pomodoro_study_minutes=s_min if session_type == "pomodoro" else None,
                pomodoro_short_break_minutes=sb_min if session_type == "pomodoro" else None,
                pomodoro_long_break_minutes=lb_min if session_type == "pomodoro" else None,
                pomodoro_cycles_before_long_break=cycles if session_type == "pomodoro" else None,
                completed_cycles=0,
                started_at=now,
                elapsed_seconds=0.0,
                focused_seconds=0.0,
                break_seconds=0.0,
            )
            db.add(session)
            db.flush()

            planned = float(s_min * 60) if session_type == "pomodoro" else None
            segment = SessionSegment(
                session_id=session.id,
                phase="study",
                cycle_index=1,
                started_at=now,
                planned_duration_seconds=planned,
            )
            db.add(segment)
            db.flush()

            self._mode = "study"
            self._active_session_id = session.id
            self._current_segment_id = segment.id
            self._current_phase = "study"
            self._current_cycle = 1
            self._phase_started_at = now
            self._phase_planned_seconds = planned
            self._last_tick_at = now
            self._focus_active = False
            self._pause_reason = "awaiting_focus_conditions"
            self._open_focus_interval_id = None
            self._manual_paused = False
            self._paused_at = None

            self._open_focus_interval(db, session.id, is_valid=False, pause_reason=self._pause_reason, now=now)
            db.commit()
            self._last_db_commit_at = now
            db.refresh(session)
            logger.info("Started %s study session id=%s", session_type, session.id)
            return session

    def stop_session(self, db: Session) -> StudySession | None:
        """Stop the active Study/Break session and return to Normal mode."""
        with self._lock:
            if self._active_session_id is None:
                return None

            now = self._utcnow()
            self._tick_locked(db, now)

            session = db.get(StudySession, self._active_session_id)
            if session is not None:
                session.status = "stopped"
                session.ended_at = now

            if self._current_segment_id is not None:
                seg = db.get(SessionSegment, self._current_segment_id)
                if seg is not None and seg.ended_at is None:
                    seg.ended_at = now

            self._close_open_focus_interval(db, now)
            self._close_open_attention_event(db, now)
            self._close_open_posture_event(db, now)
            self._close_open_presence_interval(db, now)

            self._mode = "normal"
            self._active_session_id = None
            self._current_segment_id = None
            self._current_phase = None
            self._current_cycle = 0
            self._phase_started_at = None
            self._phase_planned_seconds = None
            self._last_tick_at = None
            self._focus_active = False
            self._pause_reason = None
            self._manual_paused = False
            self._paused_at = None
            self.latest_attention_state = "unknown"
            self.latest_attention_reason = "attention_disabled"

            if not self.get_effective_posture_enabled(db):
                self.latest_posture_state = "unknown"
                self.latest_posture_reason = "posture_disabled"
                self.latest_posture_quality = 0.0

            db.commit()
            self._last_db_commit_at = now
            if session is not None:
                db.refresh(session)
                logger.info(
                    "Stopped session id=%s elapsed=%.1fs focused=%.1fs break=%.1fs",
                    session.id,
                    session.elapsed_seconds,
                    session.focused_seconds,
                    session.break_seconds,
                )
            return session

    def pause_session(self, db: Session) -> StudySession | None:
        """Pause the active Study/Pomodoro session without ending it."""
        with self._lock:
            if self._active_session_id is None or self._manual_paused:
                return db.get(StudySession, self._active_session_id) if self._active_session_id else None
            now = self._utcnow()
            self._tick_locked(db, now)
            self._manual_paused = True
            self._paused_at = now
            self._focus_active = False
            self._pause_reason = "user_paused"
            self._close_open_focus_interval(db, now)
            db.commit()
            session = db.get(StudySession, self._active_session_id)
            logger.info("Paused session id=%s", self._active_session_id)
            return session

    def resume_session(self, db: Session) -> StudySession | None:
        """Resume a manually paused Study/Pomodoro session."""
        with self._lock:
            if self._active_session_id is None:
                return None
            if not self._manual_paused:
                return db.get(StudySession, self._active_session_id)
            now = self._utcnow()
            if self._paused_at is not None and self._phase_started_at is not None:
                paused_duration = now - self._as_utc(self._paused_at)
                self._phase_started_at = self._as_utc(self._phase_started_at) + paused_duration
            self._last_tick_at = now
            self._manual_paused = False
            self._paused_at = None
            self._pause_reason = "awaiting_focus_conditions" if self._mode == "study" else "break_mode"
            self._evaluate_focus_gate_locked(db, now)
            db.commit()
            session = db.get(StudySession, self._active_session_id)
            logger.info("Resumed session id=%s", self._active_session_id)
            return session

    def process_vision_observation(
        self,
        db: Session,
        present: bool,
        posture_state: Literal["correct", "incorrect", "unknown"],
        posture_reason: str | None,
        posture_quality: float,
        attention_state: Literal["attentive", "inattentive", "unknown"],
        attention_reason: str | None,
        inference_ms: float,
    ) -> dict[str, bool]:
        """Update vision observations, analytics intervals, and focus gating.

        Returns flags indicating whether posture_warning or mode changed.
        """
        with self._lock:
            now = self._utcnow()
            eff_posture = self.get_effective_posture_enabled(db)
            eff_attention = self._mode == "study"

            self.latest_presence = present
            self.latest_posture_state = posture_state if eff_posture else "unknown"
            self.latest_posture_reason = posture_reason if eff_posture else "posture_disabled"
            self.latest_posture_quality = posture_quality if eff_posture else 0.0
            self.latest_attention_state = attention_state if eff_attention else "unknown"
            self.latest_attention_reason = attention_reason if eff_attention else "attention_disabled"
            self.latest_inference_ms = round(inference_ms, 2)
            self.latest_vision_updated_at = now

            due_periodic_flush = (
                self._last_db_commit_at is None
                or (now - self._last_db_commit_at).total_seconds() >= 1.0
            )
            phase_due = (
                self._active_session_id is not None
                and not self._manual_paused
                and self._phase_started_at is not None
                and self._phase_planned_seconds is not None
                and (now - self._as_utc(self._phase_started_at)).total_seconds()
                >= self._phase_planned_seconds
            )

            # Determine whether any observation key changed before committing
            presence_changed = (self._mode, present) != self._last_presence_key or self._open_presence_interval_id is None
            posture_changed = (
                ((self._mode, posture_state, posture_reason) != self._last_posture_key or self._open_posture_event_id is None)
                if eff_posture
                else (self._open_posture_event_id is not None)
            )
            attention_changed = (
                ((attention_state, attention_reason) != self._last_attention_key or self._open_attention_event_id is None)
                if eff_attention
                else (self._open_attention_event_id is not None)
            )
            focus_would_change = self._would_focus_gate_change_locked()

            should_persist = (
                due_periodic_flush
                or phase_due
                or presence_changed
                or posture_changed
                or attention_changed
                or focus_would_change
            )

            if not should_persist:
                return {"mode_changed": False, "focus_changed": False}

            mode_changed = self._tick_locked(db, now)

            # Recompute effective flags in case Pomodoro phase transitioned
            if mode_changed:
                eff_posture = self.get_effective_posture_enabled(db)
                eff_attention = self._mode == "study"
                self.latest_posture_state = posture_state if eff_posture else "unknown"
                self.latest_posture_reason = posture_reason if eff_posture else "posture_disabled"
                self.latest_posture_quality = posture_quality if eff_posture else 0.0
                self.latest_attention_state = attention_state if eff_attention else "unknown"
                self.latest_attention_reason = attention_reason if eff_attention else "attention_disabled"

            # Persist presence interval transitions (Normal presence tracked separately!)
            self._update_presence_interval(db, present, now)

            # Persist posture event transitions when posture monitoring is effective
            if eff_posture:
                self._update_posture_event(db, posture_state, posture_reason, posture_quality, now)
            else:
                self._close_open_posture_event(db, now)

            # Persist attention event transitions only in Study mode
            if eff_attention:
                self._update_attention_event(db, attention_state, attention_reason, now)
            else:
                self._close_open_attention_event(db, now)

            # Evaluate focus gate if in Study mode
            focus_changed = self._evaluate_focus_gate_locked(db, now)

            db.commit()
            self._last_db_commit_at = now
            return {"mode_changed": mode_changed, "focus_changed": focus_changed}

    def tick(self, db: Session) -> bool:
        """Advance timers, expire stale camera observations, and evaluate Pomodoro transitions.

        Returns True if mode, focus, or stale-vision state changed.
        """
        settings = get_settings()
        with self._lock:
            now = self._utcnow()
            changed = self._tick_locked(db, now)

            # Expire stale vision observations when camera stops sending frames
            stale_changed = False
            if self.latest_vision_updated_at is not None:
                age = (now - self._as_utc(self.latest_vision_updated_at)).total_seconds()
                if age > settings.camera_stale_seconds and (
                    self.latest_presence
                    or self.latest_posture_state != "unknown"
                    or self.latest_attention_state != "unknown"
                ):
                    self.latest_presence = False
                    self.latest_posture_state = "unknown"
                    self.latest_posture_reason = "camera_inactive"
                    self.latest_posture_quality = 0.0
                    self.latest_attention_state = "unknown"
                    self.latest_attention_reason = "camera_inactive"
                    self._close_open_presence_interval(db, now)
                    self._close_open_posture_event(db, now)
                    self._close_open_attention_event(db, now)
                    stale_changed = True

            focus_changed = self._evaluate_focus_gate_locked(db, now)
            db.commit()
            self._last_db_commit_at = now
            return changed or stale_changed or focus_changed

    def _tick_locked(self, db: Session, now: datetime) -> bool:
        if self._active_session_id is None or self._last_tick_at is None or self._manual_paused:
            return False

        dt = max(0.0, (now - self._as_utc(self._last_tick_at)).total_seconds())
        self._last_tick_at = now

        session = db.get(StudySession, self._active_session_id)
        if session is None:
            # Active session row disappeared (e.g., DB reset) — cleanly reset in-memory state
            self._mode = "normal"
            self._active_session_id = None
            self._current_segment_id = None
            self._current_phase = None
            self._current_cycle = 0
            self._phase_started_at = None
            self._phase_planned_seconds = None
            self._last_tick_at = None
            self._focus_active = False
            self._pause_reason = None
            self._open_focus_interval_id = None
            self._manual_paused = False
            self._paused_at = None
            return True

        if self._mode == "study":
            session.elapsed_seconds += dt
            if self._focus_active:
                session.focused_seconds += dt
        elif self._mode == "break":
            session.break_seconds += dt

        # Check Pomodoro phase completion
        if (
            session.session_type == "pomodoro"
            and self._phase_started_at is not None
            and self._phase_planned_seconds is not None
        ):
            phase_elapsed = (now - self._as_utc(self._phase_started_at)).total_seconds()
            if phase_elapsed >= self._phase_planned_seconds:
                self._transition_pomodoro_phase_locked(db, session, now)
                return True

        return False

    def _transition_pomodoro_phase_locked(
        self, db: Session, session: StudySession, now: datetime
    ) -> None:
        if self._current_segment_id is not None:
            seg = db.get(SessionSegment, self._current_segment_id)
            if seg is not None and seg.ended_at is None:
                seg.ended_at = now

        if self._mode == "study":
            # Study phase ended -> Break mode
            session.completed_cycles += 1
            cycles_target = session.pomodoro_cycles_before_long_break or 4
            is_long = (session.completed_cycles % cycles_target) == 0
            next_phase = "long_break" if is_long else "short_break"
            break_min = (
                session.pomodoro_long_break_minutes
                if is_long
                else session.pomodoro_short_break_minutes
            ) or 5
            planned = float(break_min * 60)

            self._close_open_focus_interval(db, now)
            self._close_open_posture_event(db, now)
            self._close_open_attention_event(db, now)
            self._focus_active = False
            self._pause_reason = "break_mode"
            self._mode = "break"
            self._current_phase = next_phase
            self._phase_started_at = now
            self._phase_planned_seconds = planned
            self.latest_posture_state = "unknown"
            self.latest_posture_reason = "posture_disabled"
            self.latest_posture_quality = 0.0
            self.latest_attention_state = "unknown"
            self.latest_attention_reason = "attention_disabled"

            new_seg = SessionSegment(
                session_id=session.id,
                phase=next_phase,
                cycle_index=self._current_cycle,
                started_at=now,
                planned_duration_seconds=planned,
            )
            db.add(new_seg)
            db.flush()
            self._current_segment_id = new_seg.id
            logger.info("Pomodoro session=%s transitioned to %s", session.id, next_phase)

        elif self._mode == "break":
            # Break ended -> Return to Study mode
            self._current_cycle += 1
            study_min = session.pomodoro_study_minutes or 25
            planned = float(study_min * 60)

            self._mode = "study"
            self._current_phase = "study"
            self._phase_started_at = now
            self._phase_planned_seconds = planned
            self._pause_reason = "awaiting_focus_conditions"

            new_seg = SessionSegment(
                session_id=session.id,
                phase="study",
                cycle_index=self._current_cycle,
                started_at=now,
                planned_duration_seconds=planned,
            )
            db.add(new_seg)
            db.flush()
            self._current_segment_id = new_seg.id
            logger.info("Pomodoro session=%s returned to study cycle=%s", session.id, self._current_cycle)

    def _compute_focus_reason_locked(self) -> str | None:
        if not self.latest_presence:
            return "person_absent"
        if self.latest_attention_state != "attentive":
            return (
                f"inattentive:{self.latest_attention_reason}"
                if self.latest_attention_state == "inattentive" and self.latest_attention_reason
                else f"attention_{self.latest_attention_state}"
            )
        if self.latest_posture_state != "correct":
            return (
                f"posture_{self.latest_posture_state}:{self.latest_posture_reason}"
                if self.latest_posture_reason
                else f"posture_{self.latest_posture_state}"
            )
        return None

    def _would_focus_gate_change_locked(self) -> bool:
        if self._active_session_id is None or self._mode != "study" or self._manual_paused:
            return self._focus_active
        reason = self._compute_focus_reason_locked()
        new_focus = reason is None
        return new_focus != self._focus_active or (not new_focus and reason != self._pause_reason)

    def _evaluate_focus_gate_locked(self, db: Session, now: datetime) -> bool:
        if self._active_session_id is None or self._mode != "study" or self._manual_paused:
            if self._focus_active:
                self._focus_active = False
                self._close_open_focus_interval(db, now)
                return True
            if self._manual_paused and self._active_session_id is not None:
                self._pause_reason = "user_paused"
            return False

        # Four mandatory conditions:
        # Study phase active AND person present AND attentive AND posture correct
        reason = self._compute_focus_reason_locked()

        new_focus = reason is None
        if new_focus != self._focus_active or (not new_focus and reason != self._pause_reason):
            self._close_open_focus_interval(db, now)
            self._focus_active = new_focus
            self._pause_reason = reason
            self._open_focus_interval(
                db,
                self._active_session_id,
                is_valid=new_focus,
                pause_reason=reason,
                now=now,
            )
            return True
        return False

    def _open_focus_interval(
        self,
        db: Session,
        session_id: int,
        is_valid: bool,
        pause_reason: str | None,
        now: datetime,
    ) -> None:
        interval = FocusInterval(
            session_id=session_id,
            is_valid_focus=is_valid,
            pause_reason=pause_reason,
            started_at=now,
        )
        db.add(interval)
        db.flush()
        self._open_focus_interval_id = interval.id

    def _close_open_focus_interval(self, db: Session, now: datetime) -> None:
        if self._open_focus_interval_id is not None:
            interval = db.get(FocusInterval, self._open_focus_interval_id)
            if interval is not None and interval.ended_at is None:
                interval.ended_at = now
                interval.duration_seconds = max(
                    0.0, (now - self._as_utc(interval.started_at)).total_seconds()
                )
            self._open_focus_interval_id = None

    def _update_presence_interval(self, db: Session, present: bool, now: datetime) -> None:
        key = (self._mode, present)
        if key == self._last_presence_key and self._open_presence_interval_id is not None:
            interval = db.get(PresenceInterval, self._open_presence_interval_id)
            if interval is not None:
                interval.duration_seconds = max(
                    0.0, (now - self._as_utc(interval.started_at)).total_seconds()
                )
                return
            self._open_presence_interval_id = None

        if self._open_presence_interval_id is not None:
            prev = db.get(PresenceInterval, self._open_presence_interval_id)
            if prev is not None and prev.ended_at is None:
                prev.ended_at = now
                prev.duration_seconds = max(
                    0.0, (now - self._as_utc(prev.started_at)).total_seconds()
                )

        new_int = PresenceInterval(
            session_id=self._active_session_id,
            mode=self._mode,
            present=present,
            started_at=now,
            duration_seconds=0.0,
        )
        db.add(new_int)
        db.flush()
        self._open_presence_interval_id = new_int.id
        self._last_presence_key = key

    def _close_open_presence_interval(self, db: Session, now: datetime) -> None:
        if self._open_presence_interval_id is not None:
            prev = db.get(PresenceInterval, self._open_presence_interval_id)
            if prev is not None and prev.ended_at is None:
                prev.ended_at = now
                prev.duration_seconds = max(
                    0.0, (now - self._as_utc(prev.started_at)).total_seconds()
                )
            self._open_presence_interval_id = None
            self._last_presence_key = None

    def _update_posture_event(
        self,
        db: Session,
        state: str,
        reason: str | None,
        quality: float,
        now: datetime,
    ) -> None:
        key = (self._mode, state, reason)
        if key == self._last_posture_key and self._open_posture_event_id is not None:
            ev = db.get(PostureEvent, self._open_posture_event_id)
            if ev is not None:
                ev.duration_seconds = max(
                    0.0, (now - self._as_utc(ev.started_at)).total_seconds()
                )
                return
            self._open_posture_event_id = None

        self._close_open_posture_event(db, now)
        ev = PostureEvent(
            session_id=self._active_session_id,
            mode=self._mode,
            state=state,
            reason=reason,
            quality=quality,
            started_at=now,
            duration_seconds=0.0,
        )
        db.add(ev)
        db.flush()
        self._open_posture_event_id = ev.id
        self._last_posture_key = key

    def _close_open_posture_event(self, db: Session, now: datetime) -> None:
        if self._open_posture_event_id is not None:
            ev = db.get(PostureEvent, self._open_posture_event_id)
            if ev is not None and ev.ended_at is None:
                ev.ended_at = now
                ev.duration_seconds = max(
                    0.0, (now - self._as_utc(ev.started_at)).total_seconds()
                )
            self._open_posture_event_id = None
            self._last_posture_key = None

    def _update_attention_event(
        self, db: Session, state: str, reason: str | None, now: datetime
    ) -> None:
        key = (state, reason)
        if key == self._last_attention_key and self._open_attention_event_id is not None:
            ev = db.get(AttentionEvent, self._open_attention_event_id)
            if ev is not None:
                ev.duration_seconds = max(
                    0.0, (now - self._as_utc(ev.started_at)).total_seconds()
                )
                return
            self._open_attention_event_id = None

        self._close_open_attention_event(db, now)
        ev = AttentionEvent(
            session_id=self._active_session_id,
            state=state,
            reason=reason,
            started_at=now,
            duration_seconds=0.0,
        )
        db.add(ev)
        db.flush()
        self._open_attention_event_id = ev.id
        self._last_attention_key = key

    def _close_open_attention_event(self, db: Session, now: datetime) -> None:
        if self._open_attention_event_id is not None:
            ev = db.get(AttentionEvent, self._open_attention_event_id)
            if ev is not None and ev.ended_at is None:
                ev.ended_at = now
                ev.duration_seconds = max(
                    0.0, (now - self._as_utc(ev.started_at)).total_seconds()
                )
            self._open_attention_event_id = None
            self._last_attention_key = None

    def apply_posture_gesture(self, db: Session, enable: bool | None = None) -> tuple[bool, str, bool]:
        """Validate and apply posture toggle/set gesture. Allowed ONLY in Normal mode.

        If enable is None, toggles Normal-mode posture detection.
        Returns (allowed, status_msg, resulting_enabled_state).
        """
        with self._lock:
            profile = get_or_create_profile(db)
            if self._mode != "normal":
                target = (not profile.normal_posture_enabled) if enable is None else enable
                msg = f"posture_gesture_rejected_in_{self._mode}_mode"
                self.latest_gesture = "posture_toggle" if enable is None else ("posture_on" if target else "posture_off")
                self.latest_gesture_status = msg
                return False, msg, self.get_effective_posture_enabled(db)

            new_val = (not profile.normal_posture_enabled) if enable is None else enable
            profile.normal_posture_enabled = new_val
            if not new_val:
                now = self._utcnow()
                self._close_open_posture_event(db, now)
                self.latest_posture_state = "unknown"
                self.latest_posture_reason = "posture_disabled"
                self.latest_posture_quality = 0.0
            db.commit()
            msg = "posture_enabled" if new_val else "posture_disabled"
            self.latest_gesture = "posture_toggle" if enable is None else ("posture_on" if new_val else "posture_off")
            self.latest_gesture_status = msg
            return True, msg, new_val

    def get_current_state(self, db: Session) -> dict:
        with self._lock:
            now = self._utcnow()
            session = (
                db.get(StudySession, self._active_session_id)
                if self._active_session_id is not None
                else None
            )
            phase_elapsed = 0.0
            phase_remaining: float | None = None
            if self._phase_started_at is not None:
                ref_now = self._as_utc(self._paused_at) if (self._manual_paused and self._paused_at is not None) else now
                phase_elapsed = max(
                    0.0, (ref_now - self._as_utc(self._phase_started_at)).total_seconds()
                )
                if self._phase_planned_seconds is not None:
                    phase_remaining = max(0.0, self._phase_planned_seconds - phase_elapsed)

            return {
                "mode": self._mode,
                "active_session": session,
                "current_phase": self._current_phase,
                "phase_elapsed_seconds": round(phase_elapsed, 1),
                "phase_remaining_seconds": round(phase_remaining, 1)
                if phase_remaining is not None
                else None,
                "focus_active": self._focus_active,
                "pause_reason": self._pause_reason,
                "effective_posture_enabled": self.get_effective_posture_enabled(db),
                "attention_enabled": self._mode == "study",
            }


session_engine = SessionFocusEngine()
