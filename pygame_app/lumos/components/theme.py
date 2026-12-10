"""Warm pastel Apple Home / Material You design system for 480x320 LUMOS display."""

from __future__ import annotations

from datetime import datetime
import math
import pygame

LOGICAL_W = 480
LOGICAL_H = 320

# Core Design System Colors
BG = (247, 245, 240)            # #F7F5F0 Warm off-white
NAVY = (32, 40, 63)             # #20283F Midnight navy
MUTED = (108, 118, 140)         # Secondary slate text
WHITE = (255, 255, 255)
SHADOW_RGBA = (32, 40, 63, 18)

# Accent Pastels
LAVENDER = (185, 172, 255)      # #B9ACFF
LAVENDER_SOFT = (239, 235, 255)
CORAL = (255, 156, 145)         # #FF9C91
CORAL_SOFT = (255, 236, 234)
SKY = (140, 203, 250)           # #8CCBFA
SKY_SOFT = (231, 244, 254)
MINT = (166, 229, 196)          # #A6E5C4
MINT_SOFT = (232, 248, 239)
PEACH = (255, 224, 203)         # #FFE0CB
PEACH_SOFT = (255, 243, 234)
YELLOW = (255, 233, 168)        # #FFE9A8
YELLOW_SOFT = (255, 248, 227)

DIVIDER = (229, 225, 216)


def _pick_font(size: int, bold: bool = False) -> pygame.font.Font:
    for name in ("inter", "nunitosans", "segoeui", "dejavusans", "arial"):
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.SysFont(None, size, bold=bold)


class Fonts:
    def __init__(self) -> None:
        pygame.font.init()
        self.clock_xl = _pick_font(48, bold=True)
        self.h1 = _pick_font(20, bold=True)
        self.h2 = _pick_font(16, bold=True)
        self.body = _pick_font(13, bold=False)
        self.body_bold = _pick_font(13, bold=True)
        self.caption = _pick_font(11, bold=False)
        self.caption_bold = _pick_font(11, bold=True)


def format_seconds(sec: float | int | None) -> str:
    if sec is None:
        return "--:--"
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def utc_iso_to_local_str(iso_str: str | None, fmt: str = "%d %b, %H:%M") -> str:
    if not iso_str:
        return "--"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone().strftime(fmt)
    except Exception:
        return str(iso_str)[:16]


def draw_soft_card(
    surface: pygame.Surface,
    rect: pygame.Rect,
    color: tuple[int, int, int] = WHITE,
    radius: int = 18,
    shadow: bool = True,
    pressed: bool = False,
) -> None:
    if shadow and not pressed:
        sh = pygame.Surface((rect.width + 8, rect.height + 8), pygame.SRCALPHA)
        pygame.draw.rect(
            sh,
            SHADOW_RGBA,
            pygame.Rect(4, 5, rect.width, rect.height),
            border_radius=radius,
        )
        surface.blit(sh, (rect.x - 4, rect.y - 2))
    draw_rect = rect.move(0, 1) if pressed else rect
    pygame.draw.rect(surface, color, draw_rect, border_radius=radius)


def draw_pill(
    surface: pygame.Surface,
    fonts: Fonts,
    x: int,
    y: int,
    text: str,
    bg_color: tuple[int, int, int],
    fg_color: tuple[int, int, int] = NAVY,
    radius: int = 10,
) -> pygame.Rect:
    txt = fonts.caption_bold.render(text, True, fg_color)
    pad_x, pad_y = 9, 4
    rect = pygame.Rect(x, y, txt.get_width() + pad_x * 2, txt.get_height() + pad_y * 2)
    pygame.draw.rect(surface, bg_color, rect, border_radius=radius)
    surface.blit(txt, (x + pad_x, y + pad_y))
    return rect


# --- Modern Minimal Line Icons ---

def draw_icon_weather(surface: pygame.Surface, cx: int, cy: int, condition: str = "") -> None:
    cond = condition.lower()
    if "cloud" in cond or "rain" in cond:
        pygame.draw.circle(surface, NAVY, (cx - 4, cy + 2), 6, width=2)
        pygame.draw.circle(surface, NAVY, (cx + 4, cy + 1), 7, width=2)
        pygame.draw.rect(surface, WHITE, pygame.Rect(cx - 8, cy + 2, 16, 7))
        pygame.draw.line(surface, NAVY, (cx - 8, cy + 8), (cx + 9, cy + 8), 2)
        if "rain" in cond:
            pygame.draw.line(surface, SKY, (cx - 4, cy + 11), (cx - 6, cy + 14), 2)
            pygame.draw.line(surface, SKY, (cx + 3, cy + 11), (cx + 1, cy + 14), 2)
    else:
        pygame.draw.circle(surface, NAVY, (cx, cy), 6, width=2)
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            x1 = cx + int(math.cos(rad) * 9)
            y1 = cy + int(math.sin(rad) * 9)
            x2 = cx + int(math.cos(rad) * 12)
            y2 = cy + int(math.sin(rad) * 12)
            pygame.draw.line(surface, NAVY, (x1, y1), (x2, y2), 2)


def draw_icon_bell(surface: pygame.Surface, cx: int, cy: int, color=NAVY) -> None:
    pygame.draw.arc(surface, color, pygame.Rect(cx - 6, cy - 7, 12, 12), 0, math.pi, 2)
    pygame.draw.line(surface, color, (cx - 6, cy - 1), (cx - 8, cy + 4), 2)
    pygame.draw.line(surface, color, (cx + 6, cy - 1), (cx + 8, cy + 4), 2)
    pygame.draw.line(surface, color, (cx - 8, cy + 4), (cx + 8, cy + 4), 2)
    pygame.draw.circle(surface, color, (cx, cy + 6), 2)


def draw_icon_alarm(surface: pygame.Surface, cx: int, cy: int, color=NAVY) -> None:
    pygame.draw.circle(surface, color, (cx, cy), 7, width=2)
    pygame.draw.line(surface, color, (cx, cy), (cx, cy - 4), 2)
    pygame.draw.line(surface, color, (cx, cy), (cx + 3, cy + 2), 2)
    pygame.draw.line(surface, color, (cx - 7, cy - 6), (cx - 4, cy - 9), 2)
    pygame.draw.line(surface, color, (cx + 7, cy - 6), (cx + 4, cy - 9), 2)


def draw_icon_plus(surface: pygame.Surface, cx: int, cy: int, color=NAVY) -> None:
    pygame.draw.line(surface, color, (cx - 5, cy), (cx + 5, cy), 2)
    pygame.draw.line(surface, color, (cx, cy - 5), (cx, cy + 5), 2)


def draw_icon_trash(surface: pygame.Surface, cx: int, cy: int, color=NAVY) -> None:
    pygame.draw.line(surface, color, (cx - 5, cy - 4), (cx + 5, cy - 4), 2)
    pygame.draw.line(surface, color, (cx - 2, cy - 6), (cx + 2, cy - 6), 2)
    pygame.draw.rect(surface, color, pygame.Rect(cx - 4, cy - 3, 8, 9), width=2, border_radius=2)


def draw_icon_edit(surface: pygame.Surface, cx: int, cy: int, color=NAVY) -> None:
    pygame.draw.line(surface, color, (cx - 4, cy + 4), (cx + 4, cy - 4), 2)
    pygame.draw.line(surface, color, (cx - 5, cy + 5), (cx - 2, cy + 5), 2)
