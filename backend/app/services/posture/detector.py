"""Posture detection using MediaPipe Pose landmarks with smoothing and hysteresis.

Evaluates:
- Head/neck alignment (ear-to-shoulder offset / head tilt)
- Shoulder alignment (left vs right shoulder level)
- Torso inclination (shoulder-to-hip lateral lean AND nose-to-shoulder forward slouch/head-drop)

States: 'correct', 'incorrect', or 'unknown' with reason, quality, and timestamp.
Compatible with both legacy `mp.solutions` landmarks and `mp.tasks` NormalizedLandmark.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal


PostureState = Literal["correct", "incorrect", "unknown"]


@dataclass
class PostureResult:
    state: PostureState
    reason: str | None
    quality: float
    timestamp: datetime


class PostureDetector:
    """Evaluates desk posture from pose landmarks with hysteresis and gap tolerance."""

    # MediaPipe Pose landmark indices (33 landmarks in both solutions & tasks API)
    NOSE = 0
    LEFT_EAR = 7
    RIGHT_EAR = 8
    LEFT_SHOULDER = 11
    RIGHT_SHOULDER = 12
    LEFT_HIP = 23
    RIGHT_HIP = 24

    def __init__(
        self,
        head_tilt_max_deg: float = 18.0,
        shoulder_tilt_max_deg: float = 10.0,
        torso_incline_max_deg: float = 16.0,
        hysteresis_frames: int = 4,
        gap_tolerance_seconds: float = 2.0,
    ) -> None:
        self.head_tilt_max_deg = head_tilt_max_deg
        self.shoulder_tilt_max_deg = shoulder_tilt_max_deg
        self.torso_incline_max_deg = torso_incline_max_deg
        self.hysteresis_frames = max(1, int(hysteresis_frames))
        self.gap_tolerance_seconds = max(0.0, float(gap_tolerance_seconds))

        self._history: deque[tuple[PostureState, str | None, float]] = deque(
            maxlen=self.hysteresis_frames
        )
        self._stable_state: PostureState = "unknown"
        self._stable_reason: str | None = "no_pose"
        self._last_valid_quality: float = 0.0
        self._last_valid_mono: float | None = None

    def reset(self, reason: str = "no_pose") -> None:
        self._history.clear()
        self._stable_state = "unknown"
        self._stable_reason = reason
        self._last_valid_quality = 0.0
        self._last_valid_mono = None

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

    def evaluate_landmarks(
        self, landmarks, now_mono: float | None = None
    ) -> PostureResult:
        """Compute posture state from MediaPipe Pose landmarks."""
        now = now_mono if now_mono is not None else time.monotonic()
        now_utc = datetime.now(timezone.utc)

        if not landmarks or len(landmarks) <= self.RIGHT_HIP:
            return self._apply_gap_or_unknown("no_pose_landmarks", now, now_utc)

        l_sh = landmarks[self.LEFT_SHOULDER]
        r_sh = landmarks[self.RIGHT_SHOULDER]
        nose = landmarks[self.NOSE]
        l_ear = landmarks[self.LEFT_EAR]
        r_ear = landmarks[self.RIGHT_EAR]
        l_hip = landmarks[self.LEFT_HIP]
        r_hip = landmarks[self.RIGHT_HIP]

        if not (self._visible(l_sh) and self._visible(r_sh)):
            return self._apply_gap_or_unknown("shoulders_not_visible", now, now_utc)

        sh_mid_x = (l_sh.x + r_sh.x) * 0.5
        sh_mid_y = (l_sh.y + r_sh.y) * 0.5
        sh_width = max(1e-4, math.hypot(r_sh.x - l_sh.x, r_sh.y - l_sh.y))

        # 1. Shoulder alignment (angle from horizontal)
        dx_sh = r_sh.x - l_sh.x
        dy_sh = r_sh.y - l_sh.y
        shoulder_angle = abs(math.degrees(math.atan2(dy_sh, abs(dx_sh) + 1e-6)))

        # 2. Head/neck alignment (ear-to-ear roll + nose-over-shoulders lateral offset)
        head_angle = 0.0
        if self._visible(l_ear) and self._visible(r_ear):
            dx_ear = r_ear.x - l_ear.x
            dy_ear = r_ear.y - l_ear.y
            head_angle = abs(math.degrees(math.atan2(dy_ear, abs(dx_ear) + 1e-6)))
        elif self._visible(nose):
            dx_n = nose.x - sh_mid_x
            dy_n = max(1e-4, sh_mid_y - nose.y)
            head_angle = abs(math.degrees(math.atan2(dx_n, dy_n)))

        # 3. Torso inclination:
        #    (a) Lateral torso lean from shoulder-to-hip vector when hips are visible
        #    (b) Forward slouch / head-drop proxy from nose-to-shoulder vertical drop (ALWAYS checked when nose visible)
        torso_angle = 0.0
        if self._visible(l_hip, 0.35) and self._visible(r_hip, 0.35):
            hip_mid_x = (l_hip.x + r_hip.x) * 0.5
            hip_mid_y = (l_hip.y + r_hip.y) * 0.5
            dx_t = sh_mid_x - hip_mid_x
            dy_t = max(1e-4, hip_mid_y - sh_mid_y)
            torso_angle = abs(math.degrees(math.atan2(dx_t, dy_t)))

        if self._visible(nose):
            # Upright desk posture keeps nose comfortably above shoulder line (~0.30..0.65 shoulder widths).
            # Hunching forward or dropping the head drops neck_drop_ratio below 0.22 (or <= 0 if nose drops below shoulders).
            neck_drop_ratio = (sh_mid_y - nose.y) / sh_width
            if neck_drop_ratio < 0.22:
                severity = min(20.0, max(4.0, (0.22 - neck_drop_ratio) * 60.0 + 4.0))
                torso_angle = max(torso_angle, self.torso_incline_max_deg + severity)

        reasons: list[str] = []
        if shoulder_angle > self.shoulder_tilt_max_deg:
            reasons.append("uneven_shoulders")
        if head_angle > self.head_tilt_max_deg:
            reasons.append("head_tilt")
        if torso_angle > self.torso_incline_max_deg:
            reasons.append("slouching_torso")

        raw_state: PostureState = "incorrect" if reasons else "correct"
        raw_reason = ", ".join(reasons) if reasons else None

        # Quality score 0..1
        penalty = (
            min(1.0, shoulder_angle / max(1e-3, self.shoulder_tilt_max_deg * 2.0)) * 0.35
            + min(1.0, head_angle / max(1e-3, self.head_tilt_max_deg * 2.0)) * 0.35
            + min(1.0, torso_angle / max(1e-3, self.torso_incline_max_deg * 2.0)) * 0.30
        )
        quality = round(max(0.0, min(1.0, 1.0 - penalty)), 2)

        self._last_valid_mono = now
        self._last_valid_quality = quality
        self._history.append((raw_state, raw_reason, quality))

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

        return PostureResult(
            state=self._stable_state,
            reason=self._stable_reason,
            quality=quality,
            timestamp=now_utc,
        )

    def _apply_gap_or_unknown(
        self,
        reason: str,
        now_mono: float,
        now_utc: datetime,
    ) -> PostureResult:
        if (
            self._last_valid_mono is not None
            and max(0.0, now_mono - self._last_valid_mono) <= self.gap_tolerance_seconds
            and self._stable_state != "unknown"
        ):
            return PostureResult(
                state=self._stable_state,
                reason=self._stable_reason,
                quality=self._last_valid_quality,
                timestamp=now_utc,
            )

        self._history.clear()
        self._stable_state = "unknown"
        self._stable_reason = reason
        self._last_valid_quality = 0.0
        return PostureResult(
            state="unknown",
            reason=reason,
            quality=0.0,
            timestamp=now_utc,
        )
