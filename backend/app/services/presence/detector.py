"""Presence detection with hysteresis and absence timeout."""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class PresenceResult:
    present: bool
    confidence: float
    last_seen_monotonic: float | None


class PresenceDetector:
    """Smooths person presence observations using hysteresis and timeout."""

    def __init__(self, timeout_seconds: float = 4.0, hysteresis_frames: int = 3) -> None:
        self.timeout_seconds = max(0.0, float(timeout_seconds))
        self.hysteresis_frames = max(1, int(hysteresis_frames))
        self._present: bool = False
        self._consecutive_detected: int = 0
        self._last_seen_mono: float | None = None

    def reset(self) -> PresenceResult:
        """Reset presence state (e.g. on prolonged camera disconnect)."""
        self._present = False
        self._consecutive_detected = 0
        self._last_seen_mono = None
        return PresenceResult(present=False, confidence=0.0, last_seen_monotonic=None)

    def update(self, person_detected: bool, now_mono: float | None = None) -> PresenceResult:
        now = now_mono if now_mono is not None else time.monotonic()

        if person_detected:
            self._last_seen_mono = now
            self._consecutive_detected += 1
            if self._consecutive_detected >= self.hysteresis_frames:
                self._present = True
            confidence = min(1.0, self._consecutive_detected / self.hysteresis_frames)
        else:
            self._consecutive_detected = 0
            if self._last_seen_mono is None:
                self._present = False
            else:
                elapsed = max(0.0, now - self._last_seen_mono)
                if elapsed >= self.timeout_seconds:
                    self._present = False
            confidence = 0.0 if not self._present else 0.5

        return PresenceResult(
            present=self._present,
            confidence=round(confidence, 2),
            last_seen_monotonic=self._last_seen_mono,
        )
