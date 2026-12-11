"""Lightweight animated Bumblebee voice orb overlay for Raspberry Pi Pygame."""

from __future__ import annotations

import math
import time
import pygame

from lumos.components.theme import LOGICAL_H, LOGICAL_W, get_theme


class BumblebeeOrbOverlay:
    """Renders the layered Bumblebee assistant orb over the active LUMOS screen."""

    STATES = {
        "IDLE",
        "WAKE",
        "LISTENING",
        "THINKING",
        "TOOL_EXECUTION",
        "SPEAKING",
        "IDLE_AFTER_RESPONSE",
    }

    def __init__(self) -> None:
        self.state: str = "IDLE"
        self._state_started_at: float = time.monotonic()
        self._fade_duration: float = 0.45
        self._amplitude: float = 0.35
        self._envelope: list[float] = []
        self._tool_name: str = ""
        # Pre-allocate reusable overlay surface (no per-frame allocation on Pi 3A+)
        self._overlay = pygame.Surface((LOGICAL_W, LOGICAL_H), pygame.SRCALPHA)
        self._particles = [
            (i * (2 * math.pi / 10), 0.7 + (i % 3) * 0.25) for i in range(10)
        ]

    def set_state(
        self,
        orb_state: str,
        amplitude: float = 0.35,
        envelope: list[float] | None = None,
        tool: str = "",
    ) -> None:
        norm = orb_state.upper().strip()
        if norm not in self.STATES:
            norm = "IDLE"
        if norm != self.state:
            self.state = norm
            self._state_started_at = time.monotonic()
        self._amplitude = max(0.05, min(1.0, float(amplitude)))
        if envelope is not None:
            self._envelope = list(envelope)
        if tool:
            self._tool_name = tool

    def is_visible(self) -> bool:
        if self.state == "IDLE":
            return False
        if self.state == "IDLE_AFTER_RESPONSE":
            if time.monotonic() - self._state_started_at >= self._fade_duration:
                self.state = "IDLE"
                return False
        return True

    def _current_speaking_level(self, elapsed: float) -> float:
        if self._envelope:
            idx = int(elapsed * 8) % len(self._envelope)
            return max(0.15, min(1.0, self._envelope[idx]))
        return max(0.15, min(1.0, self._amplitude * (0.65 + 0.35 * math.sin(elapsed * 12.0))))

    def render(self, surface: pygame.Surface, fonts) -> None:
        if not self.is_visible():
            return

        now = time.monotonic()
        elapsed = max(0.0, now - self._state_started_at)
        t = get_theme()

        alpha_scale = 1.0
        if self.state == "IDLE_AFTER_RESPONSE":
            alpha_scale = max(0.0, 1.0 - (elapsed / self._fade_duration))
        elif self.state == "WAKE":
            alpha_scale = min(1.0, elapsed / 0.25)

        self._overlay.fill((0, 0, 0, 0))
        # Subtle translucent scrim so underlying UI remains faintly visible
        scrim_alpha = int(125 * alpha_scale)
        pygame.draw.rect(self._overlay, (18, 22, 36, scrim_alpha), (0, 0, LOGICAL_W, LOGICAL_H))

        cx, cy = LOGICAL_W // 2, LOGICAL_H // 2 - 12
        base_r = 42.0

        # Colors from LUMOS theme
        primary_col = t.lavender_soft
        accent_col = t.sky
        glow_col = t.mint
        label = "Bumblebee"

        if self.state == "WAKE":
            pulse = math.sin(min(1.0, elapsed * 3.0) * math.pi)
            radius = base_r * (0.75 + 0.38 * pulse)
            ring_r = int(base_r + elapsed * 90)
            pygame.draw.circle(
                self._overlay, (*t.yellow_soft, int(110 * alpha_scale)), (cx, cy), min(120, ring_r), 3
            )
            label = "Listening..."
        elif self.state == "LISTENING":
            breath = math.sin(elapsed * 3.4)
            radius = base_r + 7.0 * breath
            # Sound-wave inspired outer rings
            for i in range(2):
                wr = int(radius + 12 + i * 11 + 4 * math.sin(elapsed * 4.5 + i))
                pygame.draw.circle(
                    self._overlay, (*accent_col, int((95 - i * 35) * alpha_scale)), (cx, cy), wr, 2
                )
            # Gentle orbiting energy particles
            for angle, speed in self._particles:
                a = angle + elapsed * speed
                px = int(cx + math.cos(a) * (radius + 20))
                py = int(cy + math.sin(a) * (radius + 20))
                pygame.draw.circle(
                    self._overlay, (*t.yellow_soft, int(185 * alpha_scale)), (px, py), 3
                )
            label = "Listening..."
        elif self.state == "THINKING":
            radius = base_r * (0.82 + 0.06 * math.sin(elapsed * 5.0))
            primary_col = t.sky
            accent_col = t.lavender_soft
            # Swirling arcs
            for i in range(3):
                ang = elapsed * (2.6 + i * 0.7) + i * 2.1
                arc_r = radius + 14 + i * 7
                rect = pygame.Rect(int(cx - arc_r), int(cy - arc_r), int(arc_r * 2), int(arc_r * 2))
                pygame.draw.arc(
                    self._overlay,
                    (*t.yellow_soft, int(200 * alpha_scale)),
                    rect,
                    ang,
                    ang + 1.4,
                    3,
                )
            label = "Thinking..."
        elif self.state == "TOOL_EXECUTION":
            radius = base_r * 0.88
            primary_col = t.mint
            accent_col = t.yellow_soft
            for i in range(6):
                a = elapsed * 4.0 + i * (math.pi / 3)
                px = int(cx + math.cos(a) * (radius + 18))
                py = int(cy + math.sin(a) * (radius + 18))
                pygame.draw.circle(
                    self._overlay, (*t.mint, int(215 * alpha_scale)), (px, py), 4
                )
            label = "On it..."
        elif self.state == "SPEAKING":
            level = self._current_speaking_level(elapsed)
            radius = base_r * (0.95 + 0.42 * level)
            primary_col = t.yellow_soft
            accent_col = t.coral
            glow_r = int(radius + 18 * level)
            pygame.draw.circle(
                self._overlay, (*t.yellow_soft, int(75 * alpha_scale)), (cx, cy), glow_r
            )
            pygame.draw.circle(
                self._overlay, (*t.lavender_soft, int(115 * alpha_scale)), (cx, cy), int(radius + 9), 2
            )
            label = "Bumblebee"
        else:  # IDLE_AFTER_RESPONSE
            radius = base_r * (1.0 - 0.35 * (1.0 - alpha_scale))
            label = ""

        # Core layered orb glow
        pygame.draw.circle(
            self._overlay, (*glow_col, int(60 * alpha_scale)), (cx, cy), int(radius + 12)
        )
        pygame.draw.circle(
            self._overlay, (*accent_col, int(150 * alpha_scale)), (cx, cy), int(radius + 4)
        )
        pygame.draw.circle(
            self._overlay, (*primary_col, int(235 * alpha_scale)), (cx, cy), int(radius)
        )
        # Inner specular highlight
        pygame.draw.circle(
            self._overlay,
            (255, 255, 255, int(130 * alpha_scale)),
            (int(cx - radius * 0.28), int(cy - radius * 0.28)),
            max(4, int(radius * 0.28)),
        )

        if label:
            txt_surf = fonts.body_bold.render(label, True, (248, 249, 252))
            txt_surf.set_alpha(int(240 * alpha_scale))
            self._overlay.blit(txt_surf, txt_surf.get_rect(center=(cx, cy + int(base_r) + 42)))

        surface.blit(self._overlay, (0, 0))
