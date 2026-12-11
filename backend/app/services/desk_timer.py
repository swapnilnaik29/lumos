"""Authoritative Desk Stopwatch & Countdown Timer state for Clock page & Voice."""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from typing import Any


class DeskTimerService:
    """Thread-safe in-memory Stopwatch and Countdown Timer synchronized via WebSocket."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # Stopwatch state
        self._sw_state: str = "idle"  # idle | running | paused
        self._sw_accumulated: float = 0.0
        self._sw_started_at: datetime | None = None

        # Countdown timer state
        self._tm_state: str = "idle"  # idle | running | paused | finished
        self._tm_label: str = "Timer"
        self._tm_duration: float = 0.0
        self._tm_remaining_at_pause: float = 0.0
        self._tm_started_at: datetime | None = None
        self._tm_finished_at: datetime | None = None

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(timezone.utc)

    def _sw_elapsed_locked(self, now: datetime) -> float:
        if self._sw_state == "running" and self._sw_started_at is not None:
            return self._sw_accumulated + max(0.0, (now - self._sw_started_at).total_seconds())
        return self._sw_accumulated

    def _tm_remaining_locked(self, now: datetime) -> float:
        if self._tm_state == "running" and self._tm_started_at is not None:
            elapsed = max(0.0, (now - self._tm_started_at).total_seconds())
            rem = max(0.0, self._tm_remaining_at_pause - elapsed)
            if rem <= 0.0:
                self._tm_state = "finished"
                self._tm_remaining_at_pause = 0.0
                self._tm_started_at = None
                self._tm_finished_at = now
            return rem
        if self._tm_state == "finished" and self._tm_finished_at is not None:
            if (now - self._tm_finished_at).total_seconds() >= 3.2:
                self._tm_state = "idle"
                self._tm_label = "Timer"
                self._tm_duration = 0.0
                self._tm_finished_at = None
            return 0.0
        if self._tm_state == "paused":
            return max(0.0, self._tm_remaining_at_pause)
        return 0.0

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            now = self._utcnow()
            sw_elapsed = round(self._sw_elapsed_locked(now), 1)
            tm_rem = round(self._tm_remaining_locked(now), 1)
            return {
                "stopwatch": {
                    "state": self._sw_state,
                    "elapsed_seconds": sw_elapsed,
                },
                "timer": {
                    "state": self._tm_state,
                    "label": self._tm_label,
                    "duration_seconds": round(self._tm_duration, 1),
                    "remaining_seconds": tm_rem,
                },
            }

    # --- Stopwatch controls ---

    def start_stopwatch(self) -> dict[str, Any]:
        with self._lock:
            now = self._utcnow()
            if self._sw_state != "running":
                if self._sw_state == "idle":
                    self._sw_accumulated = 0.0
                self._sw_started_at = now
                self._sw_state = "running"
            return self.to_dict()

    def pause_stopwatch(self) -> dict[str, Any]:
        with self._lock:
            now = self._utcnow()
            if self._sw_state == "running":
                self._sw_accumulated = self._sw_elapsed_locked(now)
                self._sw_started_at = None
                self._sw_state = "paused"
            return self.to_dict()

    def resume_stopwatch(self) -> dict[str, Any]:
        return self.start_stopwatch()

    def reset_stopwatch(self) -> dict[str, Any]:
        with self._lock:
            self._sw_state = "idle"
            self._sw_accumulated = 0.0
            self._sw_started_at = None
            return self.to_dict()

    def stop_stopwatch(self) -> dict[str, Any]:
        return self.reset_stopwatch()

    # --- Countdown Timer controls ---

    def start_timer(self, duration_seconds: int, label: str = "Timer") -> dict[str, Any]:
        with self._lock:
            dur = max(1.0, float(duration_seconds))
            self._tm_duration = dur
            self._tm_remaining_at_pause = dur
            self._tm_label = (label or "Timer").strip()
            self._tm_started_at = self._utcnow()
            self._tm_finished_at = None
            self._tm_state = "running"
            return self.to_dict()

    def pause_timer(self) -> dict[str, Any]:
        with self._lock:
            now = self._utcnow()
            if self._tm_state == "running":
                rem = self._tm_remaining_locked(now)
                if self._tm_state == "running":
                    self._tm_remaining_at_pause = rem
                    self._tm_started_at = None
                    self._tm_state = "paused"
            return self.to_dict()

    def resume_timer(self) -> dict[str, Any]:
        with self._lock:
            if self._tm_state == "paused" and self._tm_remaining_at_pause > 0:
                self._tm_started_at = self._utcnow()
                self._tm_state = "running"
            return self.to_dict()

    def cancel_timer(self) -> dict[str, Any]:
        with self._lock:
            self._tm_state = "idle"
            self._tm_label = "Timer"
            self._tm_duration = 0.0
            self._tm_remaining_at_pause = 0.0
            self._tm_started_at = None
            self._tm_finished_at = None
            return self.to_dict()


desk_timer_service = DeskTimerService()
