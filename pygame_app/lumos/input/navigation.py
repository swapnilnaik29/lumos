"""4-page horizontal navigation with smooth slide transitions."""

from __future__ import annotations

import time

SCREEN_NAMES = [
    "home",
    "reminders",
    "todo",
    "alarms",
    "analytics",
]


class ScreenNavigator:
    def __init__(self) -> None:
        self.index: int = 0
        self._prev_index: int = 0
        self._anim_start: float = 0.0
        self._anim_duration: float = 0.24
        self._anim_dir: int = 1  # +1 sliding in from right, -1 from left

    @property
    def current(self) -> str:
        return SCREEN_NAMES[self.index]

    @property
    def previous(self) -> str:
        return SCREEN_NAMES[self._prev_index]

    def go_to(self, target_index: int) -> None:
        target = target_index % len(SCREEN_NAMES)
        if target == self.index:
            return
        self._prev_index = self.index
        self._anim_dir = 1 if target > self.index else -1
        self.index = target
        self._anim_start = time.monotonic()

    def handle_swipe(self, direction: str) -> None:
        if direction in ("right", "down"):
            self._prev_index = self.index
            self._anim_dir = 1
            self.index = (self.index + 1) % len(SCREEN_NAMES)
            self._anim_start = time.monotonic()
        elif direction in ("left", "up"):
            self._prev_index = self.index
            self._anim_dir = -1
            self.index = (self.index - 1) % len(SCREEN_NAMES)
            self._anim_start = time.monotonic()

    def transition_progress(self) -> tuple[bool, float, int]:
        """Return (is_animating, eased_progress 0..1, direction)."""
        elapsed = time.monotonic() - self._anim_start
        if self._anim_start <= 0 or elapsed >= self._anim_duration:
            return False, 1.0, self._anim_dir
        t = max(0.0, min(1.0, elapsed / self._anim_duration))
        # Cubic ease-out
        eased = 1.0 - (1.0 - t) ** 3
        return True, eased, self._anim_dir
