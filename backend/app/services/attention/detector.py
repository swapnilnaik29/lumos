"""Attention detection using observable head/face orientation heuristics.

Does not claim to measure actual cognition; only checks whether the user's
head/face is oriented toward the desk/camera region.
Active only in Study mode; 'unknown' never counts as attentive.
Compatible with both legacy `mp.solutions` landmarks and `mp.tasks` NormalizedLandmark.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Literal

AttentionState = Literal["attentive", "inattentive", "unknown"]


@dataclass
class AttentionResult:
    state: AttentionState
    reason: str | None


class AttentionDetector:
    """Estimates observable desk/camera orientation from facial/pose landmarks."""

    NOSE = 0
    LEFT_EYE = 2
    RIGHT_EYE = 5
    LEFT_EAR = 7
    RIGHT_EAR = 8

    def __init__(
        self,
        yaw_max_deg: float = 28.0,
        pitch_max_deg: float = 22.0,
        hysteresis_frames: int = 3,
        gap_tolerance_seconds: float = 1.0,
    ) -> None:
        self.yaw_max_deg = yaw_max_deg
        self.pitch_max_deg = pitch_max_deg
        self.hysteresis_frames = max(1, int(hysteresis_frames))
        self.gap_tolerance_seconds = max(0.0, float(gap_tolerance_seconds))
        self._history: deque[tuple[AttentionState, str | None]] = deque(
            maxlen=self.hysteresis_frames
        )
        self._stable_state: AttentionState = "unknown"
        self._stable_reason: str | None = "no_face"
        self._last_valid_mono: float | None = None

    @staticmethod
    def _visible(lm, min_vis: float = 0.45) -> bool:
        if lm is None:
            return False
        x = getattr(lm, "x", None)
        y = getattr(lm, "y", None)
        if x is None or y is None or not (math.isfinite(x) and math.isfinite(y)):
            return False
        vis = getattr(lm, "visibility", None)
        if vis is None:
            vis = getattr(lm, "presence", None)
        if vis is None:
            vis = 1.0
        return math.isfinite(vis) and float(vis) >= min_vis

    def reset_off(self) -> AttentionResult:
        """Return unknown when attention detection is inactive (Normal/Break)."""
        self._history.clear()
        self._stable_state = "unknown"
        self._stable_reason = "attention_disabled"
        self._last_valid_mono = None
        return AttentionResult(state="unknown", reason="attention_disabled")

    def _apply_gap_or_unknown(self, reason: str, now_mono: float) -> AttentionResult:
        if (
            self._last_valid_mono is not None
            and self.gap_tolerance_seconds > 0.0
            and max(0.0, now_mono - self._last_valid_mono) <= self.gap_tolerance_seconds
            and self._stable_state != "unknown"
        ):
            return AttentionResult(state=self._stable_state, reason=self._stable_reason)

        self._history.clear()
        self._stable_state = "unknown"
        self._stable_reason = reason
        return AttentionResult(state="unknown", reason=reason)

    def evaluate_landmarks(
        self, landmarks, now_mono: float | None = None
    ) -> AttentionResult:
        now = now_mono if now_mono is not None else time.monotonic()

        if not landmarks or len(landmarks) <= self.RIGHT_EAR:
            return self._apply_gap_or_unknown("face_not_visible", now)

        nose = landmarks[self.NOSE]
        l_eye = landmarks[self.LEFT_EYE]
        r_eye = landmarks[self.RIGHT_EYE]
        l_ear = landmarks[self.LEFT_EAR]
        r_ear = landmarks[self.RIGHT_EAR]

        if not self._visible(nose):
            return self._apply_gap_or_unknown("nose_not_visible", now)

        has_ears = self._visible(l_ear, 0.3) and self._visible(r_ear, 0.3)
        has_eyes = self._visible(l_eye) and self._visible(r_eye)
        ear_span = abs(r_ear.x - l_ear.x) if has_ears else 0.0

        # Horizontal yaw proxy using nose position between ears or eyes
        yaw_deg = 0.0
        if has_ears:
            ear_mid_x = (l_ear.x + r_ear.x) * 0.5
            half_span = max(1e-4, ear_span * 0.5)
            ratio = max(-1.0, min(1.0, (nose.x - ear_mid_x) / half_span))
            yaw_deg = abs(math.degrees(math.asin(ratio * 0.85)))
        elif has_eyes:
            eye_mid_x = (l_eye.x + r_eye.x) * 0.5
            half_span = max(1e-4, abs(r_eye.x - l_eye.x))
            ratio = max(-1.0, min(1.0, (nose.x - eye_mid_x) / half_span))
            yaw_deg = abs(math.degrees(math.asin(ratio * 0.85)))
        else:
            return self._apply_gap_or_unknown("insufficient_face_landmarks", now)

        # Vertical pitch proxy using nose relative to eye line (scale-stabilized by ear span)
        pitch_deg = 0.0
        if has_eyes:
            eye_mid_y = (l_eye.y + r_eye.y) * 0.5
            eye_span = abs(r_eye.x - l_eye.x)
            ref_span = max(1e-4, eye_span, ear_span * 0.45)
            dy_ratio = (nose.y - eye_mid_y) / ref_span
            # Normal desk gaze puts nose ~0.15..0.95 eye-spans below eyes
            if dy_ratio < 0.05 or dy_ratio > 1.15:
                pitch_deg = self.pitch_max_deg + 5.0

        reasons: list[str] = []
        if yaw_deg > self.yaw_max_deg:
            reasons.append("looking_away_sideways")
        if pitch_deg > self.pitch_max_deg:
            reasons.append("head_pitched_away")

        raw_state: AttentionState = "inattentive" if reasons else "attentive"
        raw_reason = ", ".join(reasons) if reasons else None
        self._last_valid_mono = now
        self._history.append((raw_state, raw_reason))

        if len(self._history) >= self.hysteresis_frames:
            states = [item[0] for item in self._history]
            if all(s == states[0] for s in states):
                self._stable_state = states[0]
                self._stable_reason = raw_reason
            elif self._stable_state == raw_state:
                self._stable_reason = raw_reason
        elif self._stable_state == "unknown":
            self._stable_state = raw_state
            self._stable_reason = raw_reason

        return AttentionResult(state=self._stable_state, reason=self._stable_reason)
