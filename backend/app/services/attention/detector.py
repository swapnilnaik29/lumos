"""Attention detection using observable head/face orientation heuristics.

Does not claim to measure actual cognition; only checks whether the user's
head/face is oriented toward the desk/camera region.
Active only in Study mode; 'unknown' never counts as attentive.
"""

from __future__ import annotations

import math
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
    ) -> None:
        self.yaw_max_deg = yaw_max_deg
        self.pitch_max_deg = pitch_max_deg
        self.hysteresis_frames = max(1, hysteresis_frames)
        self._history: deque[tuple[AttentionState, str | None]] = deque(
            maxlen=self.hysteresis_frames
        )
        self._stable_state: AttentionState = "unknown"
        self._stable_reason: str | None = "no_face"

    @staticmethod
    def _visible(lm, min_vis: float = 0.45) -> bool:
        return lm is not None and getattr(lm, "visibility", 1.0) >= min_vis

    def reset_off(self) -> AttentionResult:
        """Return unknown when attention detection is inactive (Normal/Break)."""
        self._history.clear()
        self._stable_state = "unknown"
        self._stable_reason = "attention_disabled"
        return AttentionResult(state="unknown", reason="attention_disabled")

    def evaluate_landmarks(self, landmarks) -> AttentionResult:
        if not landmarks or len(landmarks) <= self.RIGHT_EAR:
            self._history.clear()
            self._stable_state = "unknown"
            self._stable_reason = "face_not_visible"
            return AttentionResult(state="unknown", reason="face_not_visible")

        nose = landmarks[self.NOSE]
        l_eye = landmarks[self.LEFT_EYE]
        r_eye = landmarks[self.RIGHT_EYE]
        l_ear = landmarks[self.LEFT_EAR]
        r_ear = landmarks[self.RIGHT_EAR]

        if not self._visible(nose):
            self._history.clear()
            self._stable_state = "unknown"
            self._stable_reason = "nose_not_visible"
            return AttentionResult(state="unknown", reason="nose_not_visible")

        # Horizontal yaw proxy using nose position between ears or eyes
        yaw_deg = 0.0
        if self._visible(l_ear, 0.3) and self._visible(r_ear, 0.3):
            ear_mid_x = (l_ear.x + r_ear.x) / 2.0
            half_span = max(1e-4, abs(r_ear.x - l_ear.x) / 2.0)
            ratio = max(-1.0, min(1.0, (nose.x - ear_mid_x) / half_span))
            yaw_deg = abs(math.degrees(math.asin(ratio * 0.85)))
        elif self._visible(l_eye) and self._visible(r_eye):
            eye_mid_x = (l_eye.x + r_eye.x) / 2.0
            half_span = max(1e-4, abs(r_eye.x - l_eye.x))
            ratio = max(-1.0, min(1.0, (nose.x - eye_mid_x) / half_span))
            yaw_deg = abs(math.degrees(math.asin(ratio * 0.85)))
        else:
            self._history.clear()
            self._stable_state = "unknown"
            self._stable_reason = "insufficient_face_landmarks"
            return AttentionResult(state="unknown", reason="insufficient_face_landmarks")

        # Vertical pitch proxy using nose relative to eye line
        pitch_deg = 0.0
        if self._visible(l_eye) and self._visible(r_eye):
            eye_mid_y = (l_eye.y + r_eye.y) / 2.0
            eye_span = max(1e-4, abs(r_eye.x - l_eye.x))
            dy_ratio = (nose.y - eye_mid_y) / eye_span
            # Normal desk gaze puts nose ~0.25..0.75 eye-spans below eyes
            if dy_ratio < 0.05 or dy_ratio > 1.15:
                pitch_deg = self.pitch_max_deg + 5.0

        reasons: list[str] = []
        if yaw_deg > self.yaw_max_deg:
            reasons.append("looking_away_sideways")
        if pitch_deg > self.pitch_max_deg:
            reasons.append("head_pitched_away")

        raw_state: AttentionState = "inattentive" if reasons else "attentive"
        raw_reason = ", ".join(reasons) if reasons else None
        self._history.append((raw_state, raw_reason))

        if len(self._history) >= self.hysteresis_frames:
            states = [item[0] for item in self._history]
            if all(s == states[0] for s in states):
                self._stable_state = states[0]
                self._stable_reason = raw_reason
        elif self._stable_state == "unknown":
            self._stable_state = raw_state
            self._stable_reason = raw_reason

        return AttentionResult(state=self._stable_state, reason=self._stable_reason)
