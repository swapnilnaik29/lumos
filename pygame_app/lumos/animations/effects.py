"""Animations and global overlays for LUMOS display (warm pastel theme)."""

from __future__ import annotations

import math
from pathlib import Path
import time
import pygame
from PIL import Image, ImageSequence

from lumos.components.theme import (
    BG,
    CORAL,
    CORAL_SOFT,
    LOGICAL_H,
    LOGICAL_W,
    MINT,
    NAVY,
    PEACH_SOFT,
    SKY,
    WHITE,
    YELLOW,
    Fonts,
    draw_soft_card,
)


class AnimationManager:
    def __init__(self) -> None:
        self._effect_type: str | None = None
        self._effect_start: float = 0.0
        self._effect_duration: float = 1.4
        self._effect_label: str = ""
        self._gifs: dict[str, list[tuple[pygame.Surface, float]]] = {
            "namaste": self._load_gif_frames("1.gif"),
            "nice_sign": self._load_gif_frames("2.gif"),
        }

    @staticmethod
    def _load_gif_frames(filename: str) -> list[tuple[pygame.Surface, float]]:
        candidates = [
            Path(filename),
            Path(__file__).resolve().parents[3] / filename,
            Path(__file__).resolve().parents[2] / filename,
        ]
        gif_path = next((p for p in candidates if p.is_file()), None)
        if gif_path is None:
            return []

        frames: list[tuple[pygame.Surface, float]] = []
        try:
            with Image.open(gif_path) as img:
                for frame in ImageSequence.Iterator(img):
                    rgba = frame.convert("RGBA")
                    w, h = rgba.size
                    scale = min((LOGICAL_W - 24) / max(1, w), (LOGICAL_H - 24) / max(1, h))
                    new_w = max(1, int(w * scale))
                    new_h = max(1, int(h * scale))
                    resized = rgba.resize((new_w, new_h), Image.Resampling.LANCZOS)
                    surf = pygame.image.fromstring(resized.tobytes(), resized.size, "RGBA")
                    dur_ms = frame.info.get("duration", img.info.get("duration", 80)) or 80
                    frames.append((surf, max(0.03, dur_ms / 1000.0)))
        except Exception:
            return []
        return frames

    def trigger_gesture_feedback(self, animation: str, status: str) -> None:
        self._effect_type = animation
        self._effect_start = time.monotonic()
        if animation == "water_ripple":
            self._effect_duration = 1.4
            self._effect_label = "Posture Monitoring Off"
        elif animation == "activation":
            self._effect_duration = 1.4
            self._effect_label = "Posture Monitoring On"
        elif animation == "heart":
            self._effect_duration = 2.0
            self._effect_label = "<3"
        elif animation == "hand_phone":
            self._effect_duration = 2.2
            self._effect_label = "CHILL VIBES"
        elif animation in ("namaste", "nice_sign"):
            frames = self._gifs.get(animation, [])
            total_gif_time = sum(d for _, d in frames) if frames else 2.2
            self._effect_duration = max(2.2, min(5.0, total_gif_time))
            self._effect_label = "NAMASTE" if animation == "namaste" else "NICE!"
        else:
            self._effect_duration = 1.2
            self._effect_label = "Unavailable in this mode"

    def trigger_welcome(self, user_name: str) -> None:
        self._effect_type = "welcome"
        self._effect_start = time.monotonic()
        self._effect_duration = 2.6
        self._effect_label = f"Welcome, {user_name}"

    def is_welcome_active(self) -> bool:
        return (
            self._effect_type == "welcome"
            and (time.monotonic() - self._effect_start) < self._effect_duration
        )

    def render_overlays(
        self,
        surface: pygame.Surface,
        fonts: Fonts,
        posture_warning_active: bool,
        posture_reason: str | None,
        offline: bool,
    ) -> None:
        # 1. Global posture warning pill (soft coral card)
        if posture_warning_active and not offline:
            banner = pygame.Rect(44, 246, LOGICAL_W - 88, 36)
            draw_soft_card(surface, banner, color=CORAL_SOFT, radius=18)
            pygame.draw.rect(surface, CORAL, banner, width=2, border_radius=18)
            msg = "Sit upright — check posture"
            if posture_reason and posture_reason != "posture_disabled":
                msg = f"Posture: {posture_reason.replace('_', ' ')}"
            txt = fonts.body_bold.render(msg[:38], True, NAVY)
            surface.blit(txt, (banner.centerx - txt.get_width() // 2, banner.centery - txt.get_height() // 2))

        # 2. Active gesture / welcome animation
        if self._effect_type is not None:
            elapsed = time.monotonic() - self._effect_start
            if elapsed >= self._effect_duration:
                self._effect_type = None
                return

            progress = elapsed / self._effect_duration
            cx, cy = LOGICAL_W // 2, LOGICAL_H // 2

            if self._effect_type == "welcome":
                surface.fill(BG)
                r = int(40 + progress * 80)
                pygame.draw.circle(surface, SKY, (cx, cy - 12), r, width=3)
                title = fonts.h1.render(self._effect_label, True, NAVY)
                sub = fonts.body.render("LUMOS is ready", True, (108, 118, 140))
                surface.blit(title, (cx - title.get_width() // 2, cy - 12))
                surface.blit(sub, (cx - sub.get_width() // 2, cy + 20))
            elif self._effect_type == "water_ripple":
                card = pygame.Rect(80, 95, LOGICAL_W - 160, 130)
                draw_soft_card(surface, card, color=WHITE, radius=22)
                for ring in range(3):
                    p = (progress + ring * 0.22) % 1.0
                    radius = int(12 + p * 44)
                    pygame.draw.circle(surface, SKY, (cx, cy - 8), radius, width=2)
                lbl = fonts.body_bold.render(self._effect_label, True, NAVY)
                surface.blit(lbl, (cx - lbl.get_width() // 2, card.bottom - 32))
            elif self._effect_type == "activation":
                card = pygame.Rect(80, 95, LOGICAL_W - 160, 130)
                draw_soft_card(surface, card, color=WHITE, radius=22)
                radius = int(18 + math.sin(progress * math.pi) * 34)
                pygame.draw.circle(surface, MINT, (cx, cy - 8), radius, width=4)
                lbl = fonts.body_bold.render(self._effect_label, True, NAVY)
                surface.blit(lbl, (cx - lbl.get_width() // 2, card.bottom - 32))
            elif self._effect_type == "heart":
                bounce = 1.0 + 0.18 * math.sin(progress * math.pi * 2.5)
                y_shift = int(-18 * math.sin(progress * math.pi))
                self._draw_heart(surface, cx, cy + y_shift, int(34 * bounce), (244, 63, 94))
                self._draw_heart(surface, cx - 72, cy - 30 - int(progress * 28), 10, CORAL)
                self._draw_heart(surface, cx + 72, cy - 22 - int(progress * 34), 12, CORAL)
            elif self._effect_type == "hand_phone":
                bounce = 1.0 + 0.12 * math.sin(progress * math.pi * 3.0)
                y_shift = int(-12 * math.sin(progress * math.pi))
                self._draw_cool_sunglasses_emoji(surface, cx - 44, cy + y_shift, int(34 * bounce))
                self._draw_shaka_hand(surface, cx + 46, cy + y_shift, bounce, progress)
            elif self._effect_type in ("namaste", "nice_sign"):
                frames = self._gifs.get(self._effect_type, [])
                if frames:
                    total_dur = sum(d for _, d in frames)
                    t_mod = elapsed % total_dur if total_dur > 0 else 0.0
                    acc = 0.0
                    chosen = frames[0][0]
                    for f_surf, f_dur in frames:
                        acc += f_dur
                        if t_mod <= acc:
                            chosen = f_surf
                            break
                    surface.fill(BG)
                    surface.blit(
                        chosen,
                        (cx - chosen.get_width() // 2, cy - chosen.get_height() // 2),
                    )
                else:
                    lbl = fonts.h1.render(self._effect_label, True, NAVY)
                    surface.blit(lbl, (cx - lbl.get_width() // 2, cy - lbl.get_height() // 2))
            elif self._effect_type == "rejected":
                box = pygame.Rect(95, 132, LOGICAL_W - 190, 44)
                draw_soft_card(surface, box, color=PEACH_SOFT, radius=16)
                lbl = fonts.caption_bold.render(self._effect_label, True, NAVY)
                surface.blit(lbl, (box.centerx - lbl.get_width() // 2, box.centery - lbl.get_height() // 2))

    @staticmethod
    def _draw_heart(
        surface: pygame.Surface,
        cx: int,
        cy: int,
        size: int,
        color: tuple[int, int, int],
    ) -> None:
        r = max(4, size // 2)
        pygame.draw.circle(surface, color, (cx - r + 1, cy - r // 3), r)
        pygame.draw.circle(surface, color, (cx + r - 1, cy - r // 3), r)
        points = [
            (cx - size + 1, cy - r // 6),
            (cx + size - 1, cy - r // 6),
            (cx, cy + size),
        ]
        pygame.draw.polygon(surface, color, points)

    @staticmethod
    def _draw_cool_sunglasses_emoji(
        surface: pygame.Surface, cx: int, cy: int, radius: int
    ) -> None:
        pygame.draw.circle(surface, YELLOW, (cx, cy), radius)
        pygame.draw.circle(surface, (234, 179, 8), (cx, cy), radius, width=2)
        lw = max(8, int(radius * 0.56))
        lh = max(6, int(radius * 0.36))
        y_eye = cy - int(radius * 0.14)
        left_lens = pygame.Rect(cx - lw - 3, y_eye - lh // 2, lw, lh)
        right_lens = pygame.Rect(cx + 3, y_eye - lh // 2, lw, lh)
        pygame.draw.rect(surface, NAVY, left_lens, border_radius=4)
        pygame.draw.rect(surface, NAVY, right_lens, border_radius=4)
        pygame.draw.line(surface, NAVY, (cx - 4, y_eye - 2), (cx + 4, y_eye - 2), 3)
        pygame.draw.line(surface, WHITE, (left_lens.x + 3, left_lens.y + 3), (left_lens.x + 8, left_lens.y + 3), 2)
        pygame.draw.line(surface, WHITE, (right_lens.x + 3, right_lens.y + 3), (right_lens.x + 8, right_lens.y + 3), 2)
        smile_rect = pygame.Rect(cx - int(radius * 0.45), cy + int(radius * 0.08), int(radius * 0.9), int(radius * 0.52))
        pygame.draw.arc(surface, NAVY, smile_rect, math.pi * 1.15, math.pi * 1.88, 3)

    @staticmethod
    def _draw_shaka_hand(
        surface: pygame.Surface, cx: int, cy: int, scale: float, progress: float
    ) -> None:
        tilt = math.sin(progress * math.pi * 4.0) * 4.0
        palm_col = (253, 186, 116)
        outline_col = (194, 65, 12)
        s = scale
        palm = pygame.Rect(cx - int(16 * s), cy - int(12 * s), int(32 * s), int(30 * s))
        pygame.draw.rect(surface, palm_col, palm, border_radius=10)
        pygame.draw.rect(surface, outline_col, palm, width=2, border_radius=10)
        thumb_end = (cx - int(32 * s), cy - int(26 * s + tilt))
        pygame.draw.line(surface, palm_col, (cx - int(10 * s), cy - int(4 * s)), thumb_end, max(6, int(10 * s)))
        pygame.draw.circle(surface, palm_col, thumb_end, max(3, int(5 * s)))
        pinky_end = (cx + int(30 * s), cy + int(16 * s - tilt))
        pygame.draw.line(surface, palm_col, (cx + int(10 * s), cy + int(6 * s)), pinky_end, max(5, int(8 * s)))
        pygame.draw.circle(surface, palm_col, pinky_end, max(3, int(4 * s)))
        for offset_y in (-6, 2, 10):
            r = pygame.Rect(cx - int(6 * s), cy + int(offset_y * s) - 3, int(18 * s), max(5, int(7 * s)))
            pygame.draw.rect(surface, (251, 146, 60), r, border_radius=3)
