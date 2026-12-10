"""Hand gesture recognition using MediaPipe Hands.

Supported gestures:
1. Open palm (0.5s arming + zone-crossing state machine with blur grace window):
   4-way swipe navigation (swipe_left, swipe_right, swipe_up, swipe_down) in all modes.
2. Fist (0.5s dwell): toggles posture detection (Normal mode only).
3. Two-hand heart (0.25s dwell, 0.5s cooldown): pops up heart animation.
4. Hand phone / shaka (0.5s dwell, 0.5s cooldown): pops up cool 😎🤙 animation.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass


@dataclass
class GestureEvent:
    name: str  # swipe_left | swipe_right | swipe_up | swipe_down | posture_toggle | heart | hand_phone | namaste | nice_sign
    timestamp_monotonic: float


class GestureDetector:
    """Detects zone-crossing open-palm swipes, fist, heart, and hand-phone gestures."""

    WRIST = 0
    THUMB_IP = 3
    THUMB_TIP = 4
    INDEX_MCP = 5
    INDEX_PIP = 6
    INDEX_TIP = 8
    MIDDLE_MCP = 9
    MIDDLE_PIP = 10
    MIDDLE_TIP = 12
    RING_PIP = 14
    RING_TIP = 16
    PINKY_MCP = 17
    PINKY_PIP = 18
    PINKY_TIP = 20

    def __init__(
        self,
        palm_arm_seconds: float = 0.5,
        swipe_min_delta: float = 0.09,
        swipe_cooldown_seconds: float = 1.0,
        posture_dwell_seconds: float = 0.5,
        posture_cooldown_seconds: float = 0.5,
        gesture_dwell_seconds: float = 0.5,
        gesture_cooldown_seconds: float = 0.5,
    ) -> None:
        self.palm_arm_seconds = palm_arm_seconds
        self.swipe_min_delta = swipe_min_delta
        self.swipe_cooldown_seconds = swipe_cooldown_seconds
        self.posture_dwell_seconds = posture_dwell_seconds
        self.posture_cooldown_seconds = posture_cooldown_seconds
        self.gesture_dwell_seconds = gesture_dwell_seconds
        self.gesture_cooldown_seconds = gesture_cooldown_seconds

        # Open-palm zone-crossing state machine
        self._palm_detected_since_mono: float | None = None
        self._palm_last_seen_mono: float | None = None
        self._blur_grace_seconds: float = 0.35
        self._zone_trail: deque[tuple[str, str, float, float, float]] = deque(maxlen=12)
        self._last_swipe_mono: float = 0.0

        # Fist posture toggle state
        self._last_fist_toggle_mono: float = 0.0
        self._fist_started_mono: float | None = None
        self._fist_triggered_for_hold: bool = False

        # Two-hand heart state
        self._heart_started_mono: float | None = None
        self._last_heart_mono: float = 0.0

        # Hand-phone / shaka state
        self._phone_started_mono: float | None = None
        self._phone_triggered_for_hold: bool = False
        self._last_phone_mono: float = 0.0

        # Namaste (two-hand) state
        self._namaste_started_mono: float | None = None
        self._namaste_last_seen_mono: float | None = None
        self._last_namaste_mono: float = 0.0

        # Nice / OK sign 👌 state
        self._nice_started_mono: float | None = None
        self._nice_triggered_for_hold: bool = False
        self._last_nice_mono: float = 0.0

    @staticmethod
    def _dist(a, b) -> float:
        return math.hypot(a.x - b.x, a.y - b.y)

    @staticmethod
    def _zone_xy(x: float, y: float) -> tuple[str, str]:
        zx = "L" if x < 0.35 else ("R" if x > 0.65 else "C")
        zy = "T" if y < 0.35 else ("B" if y > 0.65 else "M")
        return zx, zy

    def _classify_hand_pose(self, lm) -> str | None:
        """Rotation-invariant classification of 'open_palm', 'fist', or 'hand_phone'."""
        wrist = lm[self.WRIST]
        pairs = [
            (self.INDEX_TIP, self.INDEX_PIP),
            (self.MIDDLE_TIP, self.MIDDLE_PIP),
            (self.RING_TIP, self.RING_PIP),
            (self.PINKY_TIP, self.PINKY_PIP),
        ]
        extended = []
        curled = []
        for tip_idx, pip_idx in pairs:
            d_tip = self._dist(lm[tip_idx], wrist)
            d_pip = self._dist(lm[pip_idx], wrist)
            extended.append(d_tip > d_pip * 1.12)
            curled.append(d_tip < d_pip * 1.05)

        ext_count = sum(1 for e in extended if e)
        curl_count = sum(1 for c in curled if c)

        # Thumb extension check (distance from pinky MCP or index MCP)
        thumb_ext = (
            self._dist(lm[self.THUMB_TIP], lm[self.PINKY_MCP])
            > self._dist(lm[self.THUMB_IP], lm[self.PINKY_MCP]) * 1.12
        )

        # Nice / OK sign 👌: thumb tip & index tip touch; middle, ring, pinky extended
        palm_scale = max(1e-4, self._dist(wrist, lm[self.MIDDLE_MCP]))
        thumb_index_dist = self._dist(lm[self.THUMB_TIP], lm[self.INDEX_TIP])
        if thumb_index_dist <= palm_scale * 0.52 and extended[1] and extended[2] and extended[3]:
            return "nice_sign"

        # Hand-phone / shaka: thumb + pinky extended, index + middle + ring curled
        if thumb_ext and extended[3] and curled[0] and curled[1] and curled[2]:
            return "hand_phone"

        if ext_count >= 2 and curl_count <= 1:
            return "open_palm"
        if curl_count >= 3 and ext_count == 0:
            return "fist"
        return None

    def _is_two_hand_heart(self, h1, h2) -> bool:
        """Detect a heart shape formed by two hands (thumbs meet at bottom, index tips at top)."""
        if len(h1) < 21 or len(h2) < 21:
            return False
        th_dist = self._dist(h1[self.THUMB_TIP], h2[self.THUMB_TIP])
        idx_dist = self._dist(h1[self.INDEX_TIP], h2[self.INDEX_TIP])
        wrist_dist = self._dist(h1[self.WRIST], h2[self.WRIST])

        idx_mid_y = (h1[self.INDEX_TIP].y + h2[self.INDEX_TIP].y) * 0.5
        th_mid_y = (h1[self.THUMB_TIP].y + h2[self.THUMB_TIP].y) * 0.5

        return (
            th_dist <= 0.13
            and idx_dist <= 0.13
            and wrist_dist >= 0.08
            and idx_mid_y < th_mid_y - 0.02
        )

    def _is_two_hand_namaste(self, h1, h2) -> bool:
        """Detect Namaste (🙏): two upright palms pressed together."""
        if len(h1) < 21 or len(h2) < 21:
            return False
        wrist_dist = self._dist(h1[self.WRIST], h2[self.WRIST])
        palm_dist = self._dist(h1[self.MIDDLE_MCP], h2[self.MIDDLE_MCP])
        mid_dist = self._dist(h1[self.MIDDLE_TIP], h2[self.MIDDLE_TIP])
        upright_1 = h1[self.MIDDLE_TIP].y < h1[self.WRIST].y - 0.03
        upright_2 = h2[self.MIDDLE_TIP].y < h2[self.WRIST].y - 0.03
        return (
            wrist_dist <= 0.24
            and palm_dist <= 0.22
            and mid_dist <= 0.24
            and upright_1
            and upright_2
        )

    def update_hands(self, hands_list: list | None, now_mono: float | None = None) -> GestureEvent | None:
        """Evaluate 2-hand gestures (namaste, heart) first, then single-hand gestures."""
        now = now_mono if now_mono is not None else time.monotonic()
        if hands_list and len(hands_list) >= 2:
            if self._is_two_hand_namaste(hands_list[0], hands_list[1]):
                self._reset_palm()
                self._fist_started_mono = None
                self._phone_started_mono = None
                self._nice_started_mono = None
                self._heart_started_mono = None
                self._namaste_last_seen_mono = now
                if self._namaste_started_mono is None:
                    self._namaste_started_mono = now
                    return None
                if (
                    (now - self._namaste_started_mono) >= 0.3
                    and (now - self._last_namaste_mono) >= self.gesture_cooldown_seconds
                ):
                    self._last_namaste_mono = now
                    self._namaste_started_mono = None
                    self._namaste_last_seen_mono = None
                    return GestureEvent(name="namaste", timestamp_monotonic=now)
                return None

            if (
                self._namaste_last_seen_mono is not None
                and (now - self._namaste_last_seen_mono) > 0.25
            ):
                self._namaste_started_mono = None
                self._namaste_last_seen_mono = None

            if self._is_two_hand_heart(hands_list[0], hands_list[1]):
                self._reset_palm()
                self._fist_started_mono = None
                self._phone_started_mono = None
                self._nice_started_mono = None
                if self._heart_started_mono is None:
                    self._heart_started_mono = now
                    return None
                if (
                    (now - self._heart_started_mono) >= 0.25
                    and (now - self._last_heart_mono) >= self.gesture_cooldown_seconds
                ):
                    self._last_heart_mono = now
                    self._heart_started_mono = None
                    return GestureEvent(name="heart", timestamp_monotonic=now)
                return None
        else:
            if (
                self._namaste_last_seen_mono is not None
                and (now - self._namaste_last_seen_mono) > 0.25
            ):
                self._namaste_started_mono = None
                self._namaste_last_seen_mono = None

        self._heart_started_mono = None
        first_hand = hands_list[0] if hands_list else None
        return self.update(first_hand, now_mono=now)

    def _reset_palm(self) -> None:
        self._palm_detected_since_mono = None
        self._palm_last_seen_mono = None
        self._zone_trail.clear()

    def update(self, hand_landmarks, now_mono: float | None = None) -> GestureEvent | None:
        now = now_mono if now_mono is not None else time.monotonic()

        if not hand_landmarks or len(hand_landmarks) < 21:
            if (
                self._palm_last_seen_mono is not None
                and (now - self._palm_last_seen_mono) > self._blur_grace_seconds
            ):
                self._reset_palm()
            self._fist_started_mono = None
            self._fist_triggered_for_hold = False
            self._phone_started_mono = None
            self._phone_triggered_for_hold = False
            return None

        pose = self._classify_hand_pose(hand_landmarks)

        # 1. Fist -> Toggle posture detection (0.5s dwell, 0.5s cooldown)
        if pose == "fist":
            self._reset_palm()
            self._phone_started_mono = None
            self._phone_triggered_for_hold = False
            if self._fist_started_mono is None:
                self._fist_started_mono = now
                self._fist_triggered_for_hold = False
                return None
            if (
                not self._fist_triggered_for_hold
                and (now - self._fist_started_mono) >= self.posture_dwell_seconds
                and (now - self._last_fist_toggle_mono) >= self.posture_cooldown_seconds
            ):
                self._fist_triggered_for_hold = True
                self._last_fist_toggle_mono = now
                return GestureEvent(name="posture_toggle", timestamp_monotonic=now)
            return None

        self._fist_started_mono = None
        self._fist_triggered_for_hold = False

        # 2. Hand phone / shaka -> Cool 😎🤙 animation (0.5s dwell, 0.5s cooldown)
        if pose == "hand_phone":
            self._reset_palm()
            if self._phone_started_mono is None:
                self._phone_started_mono = now
                self._phone_triggered_for_hold = False
                return None
            if (
                not self._phone_triggered_for_hold
                and (now - self._phone_started_mono) >= self.gesture_dwell_seconds
                and (now - self._last_phone_mono) >= self.gesture_cooldown_seconds
            ):
                self._phone_triggered_for_hold = True
                self._last_phone_mono = now
                return GestureEvent(name="hand_phone", timestamp_monotonic=now)
            return None

        self._phone_started_mono = None
        self._phone_triggered_for_hold = False

        # 3. Nice / OK sign 👌 -> Play 2.gif (0.5s dwell, 0.5s cooldown)
        if pose == "nice_sign":
            self._reset_palm()
            if self._nice_started_mono is None:
                self._nice_started_mono = now
                self._nice_triggered_for_hold = False
                return None
            if (
                not self._nice_triggered_for_hold
                and (now - self._nice_started_mono) >= self.gesture_dwell_seconds
                and (now - self._last_nice_mono) >= self.gesture_cooldown_seconds
            ):
                self._nice_triggered_for_hold = True
                self._last_nice_mono = now
                return GestureEvent(name="nice_sign", timestamp_monotonic=now)
            return None

        self._nice_started_mono = None
        self._nice_triggered_for_hold = False

        # 4. Open palm -> 0.5s arming + Zone-Crossing State Machine (with blur grace window)
        is_armed = (
            self._palm_detected_since_mono is not None
            and (now - self._palm_detected_since_mono) >= self.palm_arm_seconds
        )
        in_grace = (
            is_armed
            and self._palm_last_seen_mono is not None
            and (now - self._palm_last_seen_mono) <= self._blur_grace_seconds
        )

        if pose == "open_palm":
            self._palm_last_seen_mono = now
            if self._palm_detected_since_mono is None:
                self._palm_detected_since_mono = now
                self._zone_trail.clear()
                return None
        elif not in_grace:
            self._reset_palm()
            return None

        if (now - self._palm_detected_since_mono) < self.palm_arm_seconds:
            return None

        wrist = hand_landmarks[self.WRIST]
        mid_mcp = hand_landmarks[self.MIDDLE_MCP]
        cx = (wrist.x + mid_mcp.x) * 0.5
        cy = (wrist.y + mid_mcp.y) * 0.5
        zx, zy = self._zone_xy(cx, cy)
        self._zone_trail.append((zx, zy, cx, cy, now))

        if (now - self._last_swipe_mono) < self.swipe_cooldown_seconds or len(self._zone_trail) < 2:
            return None

        # Check zone-crossing or significant displacement within 0.9s window
        for z0x, z0y, x0, y0, t0 in list(self._zone_trail)[:-1]:
            dt = now - t0
            if not (0.03 <= dt <= 0.9):
                continue
            dx = cx - x0
            dy = cy - y0

            crossed_x = (z0x != zx) and abs(dx) >= self.swipe_min_delta
            crossed_y = (z0y != zy) and abs(dy) >= self.swipe_min_delta

            if (crossed_x or abs(dx) >= self.swipe_min_delta * 1.35) and abs(dx) > abs(dy) * 1.2:
                self._last_swipe_mono = now
                self._zone_trail.clear()
                return GestureEvent(
                    name="swipe_left" if dx > 0 else "swipe_right",
                    timestamp_monotonic=now,
                )
            if (crossed_y or abs(dy) >= self.swipe_min_delta * 1.35) and abs(dy) > abs(dx) * 1.2:
                self._last_swipe_mono = now
                self._zone_trail.clear()
                return GestureEvent(
                    name="swipe_down" if dy > 0 else "swipe_up",
                    timestamp_monotonic=now,
                )

        return None
