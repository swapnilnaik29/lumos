"""Shared 4-theme design system for 480x320 LUMOS display (Pastel, Winter, Sunset, Forest)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
import pygame

LOGICAL_W = 480
LOGICAL_H = 320


@dataclass(frozen=True)
class ThemePalette:
    name: str
    bg: tuple[int, int, int]
    navy: tuple[int, int, int]
    muted: tuple[int, int, int]
    white: tuple[int, int, int]
    lavender_soft: tuple[int, int, int]
    coral: tuple[int, int, int]
    coral_soft: tuple[int, int, int]
    sky: tuple[int, int, int]
    sky_soft: tuple[int, int, int]
    mint: tuple[int, int, int]
    mint_soft: tuple[int, int, int]
    peach_soft: tuple[int, int, int]
    yellow_soft: tuple[int, int, int]
    divider: tuple[int, int, int]


THEMES: dict[str, ThemePalette] = {
    "pastel": ThemePalette(
        name="pastel",
        bg=(247, 245, 240),           # #F7F5F0
        navy=(32, 40, 63),             # #20283F
        muted=(108, 118, 140),
        white=(255, 255, 255),
        lavender_soft=(239, 235, 255),
        coral=(255, 156, 145),
        coral_soft=(255, 236, 234),
        sky=(140, 203, 250),
        sky_soft=(231, 244, 254),
        mint=(166, 229, 196),
        mint_soft=(232, 248, 239),
        peach_soft=(255, 243, 234),
        yellow_soft=(255, 248, 227),
        divider=(229, 225, 216),
    ),
    "winter": ThemePalette(
        name="winter",
        bg=(232, 243, 252),           # #E8F3FC Frosty ice sky
        navy=(21, 41, 68),             # #152944 Arctic navy
        muted=(88, 113, 142),
        white=(252, 254, 255),
        lavender_soft=(229, 233, 255), # Periwinkle frost
        coral=(125, 185, 232),
        coral_soft=(220, 236, 252),
        sky=(110, 185, 245),
        sky_soft=(214, 236, 253),      # Glacier blue
        mint=(148, 224, 222),
        mint_soft=(220, 247, 245),     # Ice mint
        peach_soft=(235, 242, 250),    # Snow mist
        yellow_soft=(225, 240, 255),   # Frost glow
        divider=(205, 224, 240),
    ),
    "sunset": ThemePalette(
        name="sunset",
        bg=(253, 242, 236),           # #FDF2EC Warm apricot cream
        navy=(45, 27, 46),             # #2D1B2E Espresso plum
        muted=(132, 96, 114),
        white=(255, 251, 248),
        lavender_soft=(249, 226, 236), # Rose dusk
        coral=(255, 138, 115),
        coral_soft=(255, 223, 214),    # Terracotta blush
        sky=(255, 184, 128),
        sky_soft=(255, 236, 214),      # Golden amber
        mint=(244, 194, 159),
        mint_soft=(255, 240, 222),     # Warm sand
        peach_soft=(255, 229, 217),
        yellow_soft=(255, 241, 204),   # Sunburst
        divider=(240, 218, 208),
    ),
    "forest": ThemePalette(
        name="forest",
        bg=(238, 244, 239),           # #EEF4EF Soft sage linen
        navy=(27, 48, 38),             # #1B3026 Deep forest pine
        muted=(92, 118, 104),
        white=(252, 254, 252),
        lavender_soft=(226, 238, 234), # Misty eucalyptus
        coral=(217, 152, 128),
        coral_soft=(247, 231, 222),    # Warm clay
        sky=(145, 198, 184),
        sky_soft=(222, 242, 235),      # River mist
        mint=(154, 214, 174),
        mint_soft=(219, 243, 226),     # Botanical sage
        peach_soft=(243, 240, 226),    # Oat linen
        yellow_soft=(245, 242, 214),   # Sunlit moss
        divider=(214, 226, 216),
    ),
    "racetrack": ThemePalette(
        name="racetrack",
        bg=(236, 238, 242),           # #ECEEF2 Subtle asphalt mist
        navy=(30, 36, 51),             # #1E2433 Charcoal navy
        muted=(102, 112, 133),
        white=(255, 255, 255),
        lavender_soft=(234, 236, 244), # Cool pit-lane slate
        coral=(235, 130, 130),
        coral_soft=(253, 234, 234),    # Subtle kerb coral
        sky=(138, 180, 235),
        sky_soft=(230, 240, 250),      # Track sky
        mint=(142, 212, 182),
        mint_soft=(229, 245, 238),     # Flag green
        peach_soft=(245, 240, 235),
        yellow_soft=(255, 245, 224),   # Amber flag
        divider=(216, 220, 228),
    ),
    "hogwarts": ThemePalette(
        name="hogwarts",
        bg=(244, 236, 216),           # #F4ECD8 Warm parchment
        navy=(42, 30, 46),             # #2A1E2E Hogwarts ink
        muted=(110, 93, 102),
        white=(255, 251, 242),
        lavender_soft=(238, 229, 246), # Mystic plum
        coral=(214, 112, 108),
        coral_soft=(251, 228, 226),    # Gryffindor rose
        sky=(130, 168, 218),
        sky_soft=(227, 236, 250),      # Ravenclaw mist
        mint=(136, 188, 156),
        mint_soft=(225, 239, 230),     # Slytherin sage
        peach_soft=(250, 238, 220),
        yellow_soft=(253, 242, 208),   # Hufflepuff gold
        divider=(222, 210, 188),
    ),
}

_active_theme: ThemePalette = THEMES["pastel"]


def set_theme(name: str | None) -> ThemePalette:
    global _active_theme
    key = (name or "pastel").lower()
    _active_theme = THEMES.get(key, THEMES["pastel"])
    return _active_theme


def get_theme() -> ThemePalette:
    return _active_theme


# Legacy module constants for compatibility
BG = THEMES["pastel"].bg
NAVY = THEMES["pastel"].navy
MUTED = THEMES["pastel"].muted
WHITE = THEMES["pastel"].white
LAVENDER_SOFT = THEMES["pastel"].lavender_soft
CORAL = THEMES["pastel"].coral
CORAL_SOFT = THEMES["pastel"].coral_soft
SKY = THEMES["pastel"].sky
SKY_SOFT = THEMES["pastel"].sky_soft
MINT = THEMES["pastel"].mint
MINT_SOFT = THEMES["pastel"].mint_soft
PEACH_SOFT = THEMES["pastel"].peach_soft
YELLOW_SOFT = THEMES["pastel"].yellow_soft
DIVIDER = THEMES["pastel"].divider


def _pick_font(size: int, bold: bool = False) -> pygame.font.Font:
    for name in ("inter", "nunitosans", "segoeui", "dejavusans", "arial"):
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.SysFont(None, size, bold=bold)


class Fonts:
    def __init__(self) -> None:
        pygame.font.init()
        self.clock_xxl = _pick_font(62, bold=True)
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
    color: tuple[int, int, int] | None = None,
    radius: int = 18,
    shadow: bool = True,
    pressed: bool = False,
) -> None:
    t = get_theme()
    fill_col = color if color is not None else t.white
    if shadow and not pressed:
        sh = pygame.Surface((rect.width + 8, rect.height + 8), pygame.SRCALPHA)
        pygame.draw.rect(
            sh,
            (*t.navy, 18),
            pygame.Rect(4, 5, rect.width, rect.height),
            border_radius=radius,
        )
        surface.blit(sh, (rect.x - 4, rect.y - 2))
    draw_rect = rect.move(0, 1) if pressed else rect
    pygame.draw.rect(surface, fill_col, draw_rect, border_radius=radius)


def draw_pill(
    surface: pygame.Surface,
    fonts: Fonts,
    x: int,
    y: int,
    text: str,
    bg_color: tuple[int, int, int],
    fg_color: tuple[int, int, int] | None = None,
    radius: int = 10,
) -> pygame.Rect:
    t = get_theme()
    txt = fonts.caption_bold.render(text, True, fg_color or t.navy)
    pad_x, pad_y = 9, 4
    rect = pygame.Rect(x, y, txt.get_width() + pad_x * 2, txt.get_height() + pad_y * 2)
    pygame.draw.rect(surface, bg_color, rect, border_radius=radius)
    surface.blit(txt, (x + pad_x, y + pad_y))
    return rect


def draw_icon_weather(surface: pygame.Surface, cx: int, cy: int, condition: str = "") -> None:
    t = get_theme()
    cond = condition.lower()
    if "cloud" in cond or "rain" in cond:
        pygame.draw.circle(surface, t.navy, (cx - 4, cy + 2), 6, width=2)
        pygame.draw.circle(surface, t.navy, (cx + 4, cy + 1), 7, width=2)
        pygame.draw.rect(surface, t.sky_soft, pygame.Rect(cx - 8, cy + 2, 16, 7))
        pygame.draw.line(surface, t.navy, (cx - 8, cy + 8), (cx + 9, cy + 8), 2)
        if "rain" in cond:
            pygame.draw.line(surface, t.sky, (cx - 4, cy + 11), (cx - 6, cy + 14), 2)
            pygame.draw.line(surface, t.sky, (cx + 3, cy + 11), (cx + 1, cy + 14), 2)
    else:
        pygame.draw.circle(surface, t.navy, (cx, cy), 6, width=2)
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            x1 = cx + int(math.cos(rad) * 9)
            y1 = cy + int(math.sin(rad) * 9)
            x2 = cx + int(math.cos(rad) * 12)
            y2 = cy + int(math.sin(rad) * 12)
            pygame.draw.line(surface, t.navy, (x1, y1), (x2, y2), 2)


def draw_icon_bell(surface: pygame.Surface, cx: int, cy: int, color=None) -> None:
    c = color or get_theme().navy
    pygame.draw.arc(surface, c, pygame.Rect(cx - 6, cy - 7, 12, 12), 0, math.pi, 2)
    pygame.draw.line(surface, c, (cx - 6, cy - 1), (cx - 8, cy + 4), 2)
    pygame.draw.line(surface, c, (cx + 6, cy - 1), (cx + 8, cy + 4), 2)
    pygame.draw.line(surface, c, (cx - 8, cy + 4), (cx + 8, cy + 4), 2)
    pygame.draw.circle(surface, c, (cx, cy + 6), 2)


def draw_icon_alarm(surface: pygame.Surface, cx: int, cy: int, color=None) -> None:
    c = color or get_theme().navy
    pygame.draw.circle(surface, c, (cx, cy), 7, width=2)
    pygame.draw.line(surface, c, (cx, cy), (cx, cy - 4), 2)
    pygame.draw.line(surface, c, (cx, cy), (cx + 3, cy + 2), 2)
    pygame.draw.line(surface, c, (cx - 7, cy - 6), (cx - 4, cy - 9), 2)
    pygame.draw.line(surface, c, (cx + 7, cy - 6), (cx + 4, cy - 9), 2)


def draw_circular_progress(
    surface: pygame.Surface,
    center: tuple[int, int],
    radius: int,
    thickness: int,
    progress: float,
    fg_color: tuple[int, int, int] | None = None,
    track_color: tuple[int, int, int] | None = None,
) -> None:
    t = get_theme()
    fg = fg_color or t.navy
    tr = track_color or t.white
    pygame.draw.circle(surface, tr, center, radius, width=thickness)
    clamped = max(0.0, min(1.0, progress))
    if clamped > 0.01:
        rect = pygame.Rect(center[0] - radius, center[1] - radius, radius * 2, radius * 2)
        start_angle = math.pi / 2
        end_angle = start_angle - (2 * math.pi * clamped)
        pygame.draw.arc(surface, fg, rect, end_angle, start_angle, width=thickness)
