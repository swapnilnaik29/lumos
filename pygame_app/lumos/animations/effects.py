"""Animations and global overlays for LUMOS display (warm pastel theme)."""

from __future__ import annotations

import math
from pathlib import Path
import random
import time
import pygame
from PIL import Image, ImageSequence

from lumos.components.theme import (
    LOGICAL_H,
    LOGICAL_W,
    Fonts,
    draw_soft_card,
    get_theme,
)


class ThemeBackdrop:
    """Renders animated ambient backdrops behind UI cards for each theme."""

    def __init__(self) -> None:
        rng = random.Random(42)
        self._flakes = [
            [
                rng.uniform(0, LOGICAL_W),
                rng.uniform(0, LOGICAL_H),
                rng.uniform(1.5, 4.0),
                rng.uniform(18.0, 42.0),
                rng.uniform(0.0, math.tau),
            ]
            for _ in range(36)
        ]
        self._last_t = time.monotonic()

    def render(self, surface: pygame.Surface, theme_name: str) -> None:
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - self._last_t))
        self._last_t = now

        if theme_name == "winter":
            for flake in self._flakes:
                flake[1] += flake[3] * dt
                flake[0] += math.sin(now * 1.4 + flake[4]) * 12.0 * dt
                if flake[1] > LOGICAL_H + 6:
                    flake[1] = -6.0
                    flake[0] = (flake[0] + 73) % LOGICAL_W
                pygame.draw.circle(surface, (255, 255, 255), (int(flake[0]), int(flake[1])), int(flake[2]))

        elif theme_name == "sunset":
            sun_y = 46 + int(math.sin(now * 0.7) * 5)
            orb = pygame.Surface((160, 160), pygame.SRCALPHA)
            pygame.draw.circle(orb, (255, 196, 140, 55), (80, 80), 68)
            pygame.draw.circle(orb, (255, 178, 120, 95), (80, 80), 42)
            surface.blit(orb, (320, sun_y - 60))
            clouds = [(14, 26, 1.0), (9, 64, 0.85), (12, 108, 0.75), (8, 150, 0.9), (16, 194, 0.7), (10, 236, 0.8)]
            for idx, (speed, y_pos, scale) in enumerate(clouds):
                cx = int((now * speed + idx * 115) % (LOGICAL_W + 130)) - 65
                self._draw_cloud(surface, cx, y_pos, scale)

        elif theme_name == "forest":
            # Larger darker-shade trees along bottom
            tree_specs = [(30, 138), (92, 112), (166, 126), (314, 118), (386, 144), (450, 116)]
            for tx, th in tree_specs:
                sway = int(math.sin(now * 1.2 + tx * 0.05) * 3)
                pygame.draw.polygon(
                    surface,
                    (164, 198, 176),
                    [(tx + sway, LOGICAL_H - th), (tx - 44, LOGICAL_H), (tx + 44, LOGICAL_H)],
                )
                pygame.draw.polygon(
                    surface,
                    (132, 174, 148),
                    [(tx + sway, LOGICAL_H - th + 24), (tx - 34, LOGICAL_H), (tx + 34, LOGICAL_H)],
                )
            for idx, y_w in enumerate([44, 108, 174, 232]):
                wx = int((now * (48 + idx * 14) + idx * 130) % (LOGICAL_W + 120)) - 80
                pygame.draw.line(surface, (186, 214, 194), (wx, y_w), (wx + 60, y_w), 2)
            # More gliding birds (6)
            birds = [(24, 26), (18, 46), (29, 68), (21, 90), (26, 114), (16, 138)]
            for idx, (spd, by) in enumerate(birds):
                bx = int((now * spd + idx * 95) % (LOGICAL_W + 60)) - 30
                flap = int(math.sin(now * 6.5 + idx * 1.1) * 3)
                pygame.draw.lines(
                    surface,
                    (78, 106, 92),
                    False,
                    [(bx - 7, by + flap), (bx, by), (bx + 7, by + flap)],
                    2,
                )

        elif theme_name == "hogwarts":
            # Floating golden Lumos candlelights & twinkling stars
            for idx in range(10):
                fx = int((idx * 53 + math.sin(now * 0.9 + idx) * 14) % LOGICAL_W)
                fy = int((LOGICAL_H - ((now * (14 + (idx % 3) * 4) + idx * 38) % (LOGICAL_H + 30))))
                glow = pygame.Surface((28, 28), pygame.SRCALPHA)
                pygame.draw.circle(glow, (250, 204, 100, 70), (14, 14), 12)
                pygame.draw.circle(glow, (255, 235, 160, 170), (14, 14), 4)
                surface.blit(glow, (fx - 14, fy - 14))
            # Subtle twinkling 4-point stars
            for idx, (sx, sy) in enumerate([(52, 40), (180, 28), (290, 62), (420, 36), (110, 210), (390, 224)]):
                arm = 3 + int(abs(math.sin(now * 2.2 + idx)) * 3)
                pygame.draw.line(surface, (218, 176, 86), (sx - arm, sy), (sx + arm, sy), 1)
                pygame.draw.line(surface, (218, 176, 86), (sx, sy - arm), (sx, sy + arm), 1)

        elif theme_name == "racetrack":
            track_rect = pygame.Rect(34, 42, LOGICAL_W - 68, LOGICAL_H - 84)
            pygame.draw.ellipse(surface, (218, 222, 230), track_rect, width=18)
            pygame.draw.ellipse(surface, (245, 246, 248), track_rect.inflate(-18, -18), width=2)
            for idx, (speed, col) in enumerate([(0.65, (235, 145, 145)), (0.65, (140, 185, 240))]):
                ang = now * speed + idx * math.pi
                rx = (track_rect.width - 18) * 0.5
                ry = (track_rect.height - 18) * 0.5
                cx = track_rect.centerx + math.cos(ang) * rx
                cy = track_rect.centery + math.sin(ang) * ry
                px = track_rect.centerx + math.cos(ang - 0.14) * rx
                py = track_rect.centery + math.sin(ang - 0.14) * ry
                pygame.draw.circle(surface, (224, 227, 233), (int(px), int(py)), 5)
                car = pygame.Surface((18, 10), pygame.SRCALPHA)
                pygame.draw.rect(car, col, pygame.Rect(0, 0, 18, 10), border_radius=3)
                deg = -math.degrees(ang + math.pi / 2) + 14
                rot = pygame.transform.rotate(car, deg)
                surface.blit(rot, (int(cx) - rot.get_width() // 2, int(cy) - rot.get_height() // 2))

    @staticmethod
    def _draw_cloud(surface: pygame.Surface, cx: int, cy: int, scale: float) -> None:
        c_surf = pygame.Surface((90, 44), pygame.SRCALPHA)
        col = (255, 250, 246, 165)
        pygame.draw.circle(c_surf, col, (28, 24), int(14 * scale))
        pygame.draw.circle(c_surf, col, (46, 18), int(18 * scale))
        pygame.draw.circle(c_surf, col, (64, 24), int(13 * scale))
        pygame.draw.rect(c_surf, col, pygame.Rect(24, 20, int(42 * scale), int(16 * scale)), border_radius=8)
        surface.blit(c_surf, (cx, cy))


class AnimationManager:
    def __init__(self) -> None:
        self._effect_type: str | None = None
        self._effect_start: float = 0.0
        self._effect_duration: float = 1.4
        self._effect_label: str = ""
        self._gifs: dict[str, list[tuple[pygame.Surface, float]]] = {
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
        elif animation == "nice_sign":
            frames = self._gifs.get(animation, [])
            total_gif_time = sum(d for _, d in frames) if frames else 2.2
            self._effect_duration = max(2.2, min(5.0, total_gif_time))
            self._effect_label = "NICE!"
        elif animation == "thumbs_up":
            self._effect_duration = 2.0
            self._effect_label = "THUMBS UP!"
        elif animation == "rejected":
            self._effect_duration = 1.2
            self._effect_label = "Unavailable in this mode"
        else:
            self._effect_duration = 1.6
            clean = (status or animation or "Gesture").replace("_", " ").strip().title()
            self._effect_label = clean or "Gesture"

    def trigger_welcome(self, user_name: str) -> None:
        self._effect_type = "welcome"
        self._effect_start = time.monotonic()
        self._effect_duration = 2.6
        self._effect_label = f"Welcome, {user_name}"

    def trigger_theme_download(self, theme_name: str) -> None:
        self._effect_type = "theme_download"
        self._effect_start = time.monotonic()
        self._effect_duration = 1.15
        self._effect_label = f"Downloading {theme_name.title()} UI..."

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
        study_pause_detail: str | None = None,
    ) -> None:
        t = get_theme()
        # 1a. Study-mode Focus Paused Pop-Up (bad posture or no attention or absent)
        if study_pause_detail and not offline:
            dim = pygame.Surface((LOGICAL_W, LOGICAL_H), pygame.SRCALPHA)
            dim.fill((*t.navy, 75))
            surface.blit(dim, (0, 0))
            pop = pygame.Rect(42, 74, LOGICAL_W - 84, 152)
            draw_soft_card(surface, pop, color=t.coral_soft, radius=22)
            pygame.draw.rect(surface, t.coral, pop, width=2, border_radius=22)
            surface.blit(fonts.h1.render("Focus Paused", True, t.navy), (pop.x + 22, pop.y + 20))
            surface.blit(fonts.body_bold.render(study_pause_detail[:36], True, t.navy), (pop.x + 22, pop.y + 62))
            surface.blit(
                fonts.caption.render("Resumes automatically when conditions are met", True, t.muted),
                (pop.x + 22, pop.y + 106),
            )
        # 1b. Normal-mode posture warning pill
        elif posture_warning_active and not offline:
            banner = pygame.Rect(44, 246, LOGICAL_W - 88, 36)
            draw_soft_card(surface, banner, color=t.coral_soft, radius=18)
            pygame.draw.rect(surface, t.coral, banner, width=2, border_radius=18)
            msg = "Sit upright — check posture"
            if posture_reason and posture_reason != "posture_disabled":
                msg = f"Posture: {posture_reason.replace('_', ' ')}"
            txt = fonts.body_bold.render(msg[:38], True, t.navy)
            surface.blit(txt, (banner.centerx - txt.get_width() // 2, banner.centery - txt.get_height() // 2))

        # 2. Active gesture / welcome / theme download animation
        if self._effect_type is not None:
            elapsed = time.monotonic() - self._effect_start
            if elapsed >= self._effect_duration:
                self._effect_type = None
                return

            progress = elapsed / self._effect_duration
            cx, cy = LOGICAL_W // 2, LOGICAL_H // 2

            if self._effect_type == "theme_download":
                card = pygame.Rect(74, 108, LOGICAL_W - 148, 96)
                draw_soft_card(surface, card, color=t.white, radius=20)
                lbl = fonts.body_bold.render(self._effect_label, True, t.navy)
                surface.blit(lbl, (cx - lbl.get_width() // 2, card.y + 24))
                bar_bg = pygame.Rect(card.x + 24, card.y + 60, card.width - 48, 10)
                pygame.draw.rect(surface, t.bg, bar_bg, border_radius=5)
                pygame.draw.rect(
                    surface,
                    t.navy,
                    pygame.Rect(bar_bg.x, bar_bg.y, max(10, int(bar_bg.width * progress)), 10),
                    border_radius=5,
                )
            elif self._effect_type == "welcome":
                surface.fill(t.bg)
                r = int(40 + progress * 80)
                pygame.draw.circle(surface, t.sky, (cx, cy - 12), r, width=3)
                title = fonts.h1.render(self._effect_label, True, t.navy)
                sub = fonts.body.render("LUMOS is ready", True, t.muted)
                surface.blit(title, (cx - title.get_width() // 2, cy - 12))
                surface.blit(sub, (cx - sub.get_width() // 2, cy + 20))
            elif self._effect_type == "water_ripple":
                card = pygame.Rect(80, 95, LOGICAL_W - 160, 130)
                draw_soft_card(surface, card, color=t.white, radius=22)
                for ring in range(3):
                    p = (progress + ring * 0.22) % 1.0
                    radius = int(12 + p * 44)
                    pygame.draw.circle(surface, t.sky, (cx, cy - 8), radius, width=2)
                lbl = fonts.body_bold.render(self._effect_label, True, t.navy)
                surface.blit(lbl, (cx - lbl.get_width() // 2, card.bottom - 32))
            elif self._effect_type == "activation":
                card = pygame.Rect(80, 95, LOGICAL_W - 160, 130)
                draw_soft_card(surface, card, color=t.white, radius=22)
                radius = int(18 + math.sin(progress * math.pi) * 34)
                pygame.draw.circle(surface, t.mint, (cx, cy - 8), radius, width=4)
                lbl = fonts.body_bold.render(self._effect_label, True, t.navy)
                surface.blit(lbl, (cx - lbl.get_width() // 2, card.bottom - 32))
            elif self._effect_type == "heart":
                bounce = 1.0 + 0.18 * math.sin(progress * math.pi * 2.5)
                y_shift = int(-18 * math.sin(progress * math.pi))
                self._draw_heart(surface, cx, cy + y_shift, int(34 * bounce), (244, 63, 94))
                self._draw_heart(surface, cx - 72, cy - 30 - int(progress * 28), 10, t.coral)
                self._draw_heart(surface, cx + 72, cy - 22 - int(progress * 34), 12, t.coral)
            elif self._effect_type == "hand_phone":
                bounce = 1.0 + 0.12 * math.sin(progress * math.pi * 3.0)
                y_shift = int(-12 * math.sin(progress * math.pi))
                self._draw_cool_sunglasses_emoji(surface, cx - 44, cy + y_shift, int(34 * bounce))
                self._draw_shaka_hand(surface, cx + 46, cy + y_shift, bounce, progress)
            elif self._effect_type == "nice_sign":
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
                    surface.fill(t.bg)
                    surface.blit(
                        chosen,
                        (cx - chosen.get_width() // 2, cy - chosen.get_height() // 2),
                    )
                else:
                    box = pygame.Rect(110, 118, LOGICAL_W - 220, 72)
                    draw_soft_card(surface, box, color=t.mint_soft, radius=20)
                    pygame.draw.rect(surface, t.mint, box, width=2, border_radius=20)
                    lbl = fonts.h1.render(self._effect_label, True, t.navy)
                    surface.blit(lbl, (box.centerx - lbl.get_width() // 2, box.centery - lbl.get_height() // 2))
            elif self._effect_type == "rejected":
                box = pygame.Rect(95, 132, LOGICAL_W - 190, 44)
                draw_soft_card(surface, box, color=t.peach_soft, radius=16)
                lbl = fonts.caption_bold.render(self._effect_label, True, t.navy)
                surface.blit(lbl, (box.centerx - lbl.get_width() // 2, box.centery - lbl.get_height() // 2))
            else:
                box = pygame.Rect(95, 126, LOGICAL_W - 190, 54)
                draw_soft_card(surface, box, color=t.sky_soft, radius=18)
                lbl = fonts.body_bold.render(self._effect_label[:30], True, t.navy)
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
        t = get_theme()
        pygame.draw.circle(surface, (255, 233, 168), (cx, cy), radius)
        pygame.draw.circle(surface, (234, 179, 8), (cx, cy), radius, width=2)
        lw = max(8, int(radius * 0.56))
        lh = max(6, int(radius * 0.36))
        y_eye = cy - int(radius * 0.14)
        left_lens = pygame.Rect(cx - lw - 3, y_eye - lh // 2, lw, lh)
        right_lens = pygame.Rect(cx + 3, y_eye - lh // 2, lw, lh)
        pygame.draw.rect(surface, t.navy, left_lens, border_radius=4)
        pygame.draw.rect(surface, t.navy, right_lens, border_radius=4)
        pygame.draw.line(surface, t.navy, (cx - 4, y_eye - 2), (cx + 4, y_eye - 2), 3)
        pygame.draw.line(surface, t.white, (left_lens.x + 3, left_lens.y + 3), (left_lens.x + 8, left_lens.y + 3), 2)
        pygame.draw.line(surface, t.white, (right_lens.x + 3, right_lens.y + 3), (right_lens.x + 8, right_lens.y + 3), 2)
        smile_rect = pygame.Rect(cx - int(radius * 0.45), cy + int(radius * 0.08), int(radius * 0.9), int(radius * 0.52))
        pygame.draw.arc(surface, t.navy, smile_rect, math.pi * 1.15, math.pi * 1.88, 3)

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
