"""Redesigned 4-page warm pastel UI for LUMOS 480x320 touchscreen."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import pygame

from lumos.components.theme import (
    BG,
    CORAL,
    CORAL_SOFT,
    DIVIDER,
    LAVENDER,
    LAVENDER_SOFT,
    LOGICAL_H,
    LOGICAL_W,
    MINT,
    MINT_SOFT,
    MUTED,
    NAVY,
    PEACH_SOFT,
    SKY,
    SKY_SOFT,
    WHITE,
    YELLOW_SOFT,
    Fonts,
    draw_icon_alarm,
    draw_icon_bell,
    draw_icon_edit,
    draw_icon_plus,
    draw_icon_trash,
    draw_icon_weather,
    draw_pill,
    draw_soft_card,
    utc_iso_to_local_str,
)
from lumos.input.navigation import SCREEN_NAMES


def render_bottom_nav(
    surface: pygame.Surface,
    fonts: Fonts,
    current_index: int,
    connected: bool,
) -> list[tuple[pygame.Rect, int]]:
    """Draw 4 bottom page indicators and return their touch hitboxes."""
    hitboxes: list[tuple[pygame.Rect, int]] = []
    y_center = 305
    total_w = 4 * 26
    x = (LOGICAL_W - total_w) // 2

    for idx in range(len(SCREEN_NAMES)):
        is_cur = idx == current_index
        w = 22 if is_cur else 8
        col = NAVY if is_cur else (200, 196, 188)
        dot_rect = pygame.Rect(x, y_center - 3, w, 6)
        pygame.draw.rect(surface, col, dot_rect, border_radius=4)
        # Generous 28x24 touch target around each dot
        hitboxes.append((pygame.Rect(x - 6, y_center - 12, w + 12, 24), idx))
        x += w + 10

    if not connected:
        draw_pill(surface, fonts, 14, 292, "Reconnecting...", CORAL_SOFT, NAVY)

    return hitboxes


def render_pairing_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    qr_data: dict[str, Any] | None,
    connected: bool,
) -> None:
    surface.fill(BG)
    surface.blit(fonts.h1.render("Pair Your LUMOS", True, NAVY), (22, 18))
    surface.blit(fonts.body.render("Scan this code with the LUMOS mobile app", True, MUTED), (22, 46))

    if not connected:
        draw_pill(surface, fonts, 342, 20, "Connecting...", PEACH_SOFT, NAVY)

    if qr_data and qr_data.get("_pil_image") is not None:
        pil_img = qr_data["_pil_image"].resize((176, 176))
        qr_surf = pygame.image.fromstring(pil_img.tobytes(), pil_img.size, pil_img.mode)
        qr_card = pygame.Rect(22, 78, 196, 196)
        draw_soft_card(surface, qr_card, color=WHITE, radius=20)
        surface.blit(qr_surf, (32, 88))

        info_card = pygame.Rect(234, 78, 224, 196)
        draw_soft_card(surface, info_card, color=LAVENDER_SOFT, radius=20)
        surface.blit(fonts.h2.render("Quick Setup", True, NAVY), (252, 98))
        surface.blit(fonts.body.render("1. Open LUMOS app", True, NAVY), (252, 134))
        surface.blit(fonts.body.render("2. Tap QR icon & scan", True, NAVY), (252, 160))
        surface.blit(fonts.body.render("3. Enter your name", True, NAVY), (252, 186))
        draw_pill(surface, fonts, 252, 224, "Waiting for phone", WHITE, MUTED)
    else:
        wait_card = pygame.Rect(22, 84, 436, 180)
        draw_soft_card(surface, wait_card, color=WHITE, radius=20)
        surface.blit(fonts.body.render("Preparing pairing code...", True, MUTED), (150, 164))


def _greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


# --- PAGE 1: HOME ---

def render_home_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> tuple[list[tuple[pygame.Rect, str, Any]], int]:
    now_local = datetime.now()
    user_name = str((snapshot or {}).get("user_name") or "Friend")
    greeting = f"{_greeting_for_hour(now_local.hour)}, {user_name[:14]}"
    date_str = now_local.strftime("%A, %d %B")

    # Top greeting & date
    surface.blit(fonts.h2.render(greeting, True, NAVY), (18, 14))
    surface.blit(fonts.caption.render(date_str, True, MUTED), (18, 35))

    # Hero Digital Clock Card
    clock_card = pygame.Rect(16, 56, 232, 114)
    draw_soft_card(surface, clock_card, color=WHITE, radius=20)
    time_str = now_local.strftime("%H:%M")
    ampm_str = now_local.strftime("%p")
    t_surf = fonts.clock_xl.render(time_str, True, NAVY)
    surface.blit(t_surf, (32, 74))
    surface.blit(fonts.caption_bold.render(ampm_str, True, MUTED), (34 + t_surf.get_width() + 6, 108))
    surface.blit(fonts.caption.render("Today", True, MUTED), (34, 138))

    # Weather Card (Sky Blue Soft)
    weather_card = pygame.Rect(260, 56, 204, 114)
    draw_soft_card(surface, weather_card, color=SKY_SOFT, radius=20)
    weather = (snapshot or {}).get("weather") if connected else None
    cond = str(weather.get("condition") or "") if weather else ""
    draw_icon_weather(surface, 434, 82, cond)
    if weather:
        temp = f"{float(weather.get('temperature_c', 0)):.0f}°C"
        surface.blit(fonts.h1.render(temp, True, NAVY), (276, 70))
        surface.blit(fonts.body_bold.render(cond[:18] or "Clear", True, NAVY), (276, 102))
        loc = str(weather.get("location_name") or "Local")[:22]
        surface.blit(fonts.caption.render(loc, True, MUTED), (276, 134))
    else:
        surface.blit(fonts.h2.render("--°", True, NAVY), (276, 74))
        surface.blit(fonts.caption.render("Sync weather in app", True, MUTED), (276, 112))

    # Task Progress Card (Mint Soft)
    tasks = (snapshot or {}).get("tasks") or []
    total_tasks = len(tasks)
    done_tasks = sum(1 for t in tasks if t.get("completed"))
    task_card = pygame.Rect(16, 182, 214, 100)
    draw_soft_card(surface, task_card, color=MINT_SOFT, radius=18)
    surface.blit(fonts.caption_bold.render("TASK PROGRESS", True, MUTED), (30, 196))
    surface.blit(fonts.h2.render(f"{done_tasks} of {total_tasks} done", True, NAVY), (30, 218))
    bar_bg = pygame.Rect(30, 252, 184, 10)
    pygame.draw.rect(surface, WHITE, bar_bg, border_radius=5)
    pct = (done_tasks / total_tasks) if total_tasks > 0 else 0.0
    if pct > 0:
        pygame.draw.rect(surface, MINT, pygame.Rect(30, 252, max(10, int(184 * pct)), 10), border_radius=5)

    # Upcoming Reminder Card (Lavender Soft)
    rem_card = pygame.Rect(242, 182, 222, 100)
    draw_soft_card(surface, rem_card, color=LAVENDER_SOFT, radius=18)
    surface.blit(fonts.caption_bold.render("NEXT REMINDER", True, MUTED), (258, 196))
    draw_icon_bell(surface, 442, 202, NAVY)
    upcoming = [r for r in ((snapshot or {}).get("reminders") or []) if not r.get("completed")]
    if upcoming:
        r = upcoming[0]
        surface.blit(fonts.body_bold.render(str(r.get("title") or "")[:20], True, NAVY), (258, 222))
        t_str = utc_iso_to_local_str(r.get("remind_at"), "%a, %H:%M")
        surface.blit(fonts.caption.render(t_str, True, MUTED), (258, 248))
    else:
        surface.blit(fonts.body.render("All caught up!", True, NAVY), (258, 226))
        surface.blit(fonts.caption.render("No upcoming reminders", True, MUTED), (258, 248))

    return [], 0


# --- PAGE 2: REMINDERS ---

def render_reminders_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> tuple[list[tuple[pygame.Rect, str, Any]], int]:
    hitboxes: list[tuple[pygame.Rect, str, Any]] = []
    surface.blit(fonts.h1.render("Reminders", True, NAVY), (18, 14))

    add_rect = pygame.Rect(376, 12, 86, 30)
    draw_soft_card(surface, add_rect, color=LAVENDER_SOFT, radius=14, shadow=False)
    draw_icon_plus(surface, 394, 27, NAVY)
    surface.blit(fonts.caption_bold.render("Add", True, NAVY), (408, 20))
    hitboxes.append((add_rect, "add_reminder", None))

    reminders = (snapshot or {}).get("reminders") or []
    list_area = pygame.Rect(0, 52, LOGICAL_W, 236)
    surface.set_clip(list_area)

    if not reminders:
        empty = pygame.Rect(18, 66, LOGICAL_W - 36, 120)
        draw_soft_card(surface, empty, color=WHITE, radius=18)
        surface.blit(fonts.body_bold.render("No reminders yet", True, NAVY), (176, 108))
        surface.blit(fonts.caption.render("Tap + Add to create a reminder", True, MUTED), (150, 134))
        surface.set_clip(None)
        return hitboxes, 0

    card_h = 62
    gap = 10
    total_h = len(reminders) * (card_h + gap)
    max_scroll = max(0, total_h - list_area.height + 8)
    clamped_scroll = max(0, min(scroll_y, max_scroll))

    pastels = [LAVENDER_SOFT, PEACH_SOFT, SKY_SOFT]
    y = 56 - clamped_scroll
    for idx, r in enumerate(reminders):
        done = bool(r.get("completed", False))
        card = pygame.Rect(18, y, LOGICAL_W - 36, card_h)
        if card.bottom >= list_area.top and card.top <= list_area.bottom:
            bg = WHITE if done else pastels[idx % len(pastels)]
            draw_soft_card(surface, card, color=bg, radius=16)

            # Toggle checkbox
            chk = pygame.Rect(32, y + 19, 24, 24)
            pygame.draw.circle(surface, MINT if done else WHITE, chk.center, 11)
            pygame.draw.circle(surface, NAVY, chk.center, 11, width=2)
            if done:
                pygame.draw.line(surface, NAVY, (chk.centerx - 4, chk.centery), (chk.centerx - 1, chk.centery + 4), 2)
                pygame.draw.line(surface, NAVY, (chk.centerx - 1, chk.centery + 4), (chk.centerx + 5, chk.centery - 4), 2)
            hitboxes.append((chk, "toggle_reminder", r))

            title = str(r.get("title") or "")[:24]
            surface.blit(fonts.body_bold.render(title, True, MUTED if done else NAVY), (68, y + 12))
            t_str = utc_iso_to_local_str(r.get("remind_at"), "%d %b • %H:%M")
            status_lbl = "Done" if done else "Upcoming"
            surface.blit(fonts.caption.render(f"{t_str}  •  {status_lbl}", True, MUTED), (68, y + 34))

            # Edit & Delete buttons
            edit_r = pygame.Rect(368, y + 15, 32, 32)
            del_r = pygame.Rect(408, y + 15, 32, 32)
            draw_soft_card(surface, edit_r, color=WHITE, radius=10, shadow=False)
            draw_soft_card(surface, del_r, color=CORAL_SOFT, radius=10, shadow=False)
            draw_icon_edit(surface, edit_r.centerx, edit_r.centery, NAVY)
            draw_icon_trash(surface, del_r.centerx, del_r.centery, NAVY)
            hitboxes.append((edit_r, "edit_reminder", r))
            hitboxes.append((del_r, "delete_reminder", r))
        y += card_h + gap

    surface.set_clip(None)
    return hitboxes, max_scroll


# --- PAGE 3: TO-DO LIST ---

def render_todo_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> tuple[list[tuple[pygame.Rect, str, Any]], int]:
    hitboxes: list[tuple[pygame.Rect, str, Any]] = []
    tasks = (snapshot or {}).get("tasks") or []
    done_count = sum(1 for t in tasks if t.get("completed"))

    surface.blit(fonts.h1.render("To-Do List", True, NAVY), (18, 14))
    add_rect = pygame.Rect(376, 12, 86, 30)
    draw_soft_card(surface, add_rect, color=MINT_SOFT, radius=14, shadow=False)
    draw_icon_plus(surface, 394, 27, NAVY)
    surface.blit(fonts.caption_bold.render("Add", True, NAVY), (408, 20))
    hitboxes.append((add_rect, "add_task", None))

    # Minimal progress bar
    bar_bg = pygame.Rect(18, 48, 340, 8)
    pygame.draw.rect(surface, DIVIDER, bar_bg, border_radius=4)
    pct = (done_count / len(tasks)) if tasks else 0.0
    if pct > 0:
        pygame.draw.rect(surface, MINT, pygame.Rect(18, 48, max(8, int(340 * pct)), 8), border_radius=4)
    surface.blit(fonts.caption_bold.render(f"{done_count}/{len(tasks)}", True, MUTED), (368, 44))

    list_area = pygame.Rect(0, 66, LOGICAL_W, 222)
    surface.set_clip(list_area)

    if not tasks:
        empty = pygame.Rect(18, 76, LOGICAL_W - 36, 120)
        draw_soft_card(surface, empty, color=WHITE, radius=18)
        surface.blit(fonts.body_bold.render("No tasks for today", True, NAVY), (170, 118))
        surface.blit(fonts.caption.render("Tap + Add to create your first task", True, MUTED), (144, 144))
        surface.set_clip(None)
        return hitboxes, 0

    card_h = 56
    gap = 10
    total_h = len(tasks) * (card_h + gap)
    max_scroll = max(0, total_h - list_area.height + 8)
    clamped_scroll = max(0, min(scroll_y, max_scroll))

    y = 70 - clamped_scroll
    for t in tasks:
        done = bool(t.get("completed", False))
        card = pygame.Rect(18, y, LOGICAL_W - 36, card_h)
        if card.bottom >= list_area.top and card.top <= list_area.bottom:
            draw_soft_card(surface, card, color=WHITE if not done else (240, 239, 234), radius=16)

            chk = pygame.Rect(30, y + 16, 24, 24)
            pygame.draw.rect(surface, MINT if done else WHITE, chk, border_radius=8)
            pygame.draw.rect(surface, NAVY, chk, width=2, border_radius=8)
            if done:
                pygame.draw.line(surface, NAVY, (chk.centerx - 4, chk.centery), (chk.centerx - 1, chk.centery + 4), 2)
                pygame.draw.line(surface, NAVY, (chk.centerx - 1, chk.centery + 4), (chk.centerx + 5, chk.centery - 4), 2)
            hitboxes.append((chk, "toggle_task", t))

            title = str(t.get("title") or "")[:22]
            t_col = MUTED if done else NAVY
            t_surf = fonts.body_bold.render(title, True, t_col)
            surface.blit(t_surf, (66, y + 10))
            if done:
                pygame.draw.line(surface, MUTED, (66, y + 18), (66 + t_surf.get_width(), y + 18), 1)

            prio = str(t.get("priority") or "medium").lower()
            p_bg = CORAL_SOFT if prio == "high" else (YELLOW_SOFT if prio == "medium" else MINT_SOFT)
            draw_pill(surface, fonts, 66, y + 30, prio.title(), p_bg, NAVY, radius=8)

            edit_r = pygame.Rect(368, y + 12, 32, 32)
            del_r = pygame.Rect(408, y + 12, 32, 32)
            draw_soft_card(surface, edit_r, color=SKY_SOFT, radius=10, shadow=False)
            draw_soft_card(surface, del_r, color=CORAL_SOFT, radius=10, shadow=False)
            draw_icon_edit(surface, edit_r.centerx, edit_r.centery, NAVY)
            draw_icon_trash(surface, del_r.centerx, del_r.centery, NAVY)
            hitboxes.append((edit_r, "edit_task", t))
            hitboxes.append((del_r, "delete_task", t))
        y += card_h + gap

    surface.set_clip(None)
    return hitboxes, max_scroll


# --- PAGE 4: ALARMS ---

def render_alarms_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> tuple[list[tuple[pygame.Rect, str, Any]], int]:
    hitboxes: list[tuple[pygame.Rect, str, Any]] = []
    surface.blit(fonts.h1.render("Alarms", True, NAVY), (18, 14))

    add_rect = pygame.Rect(376, 12, 86, 30)
    draw_soft_card(surface, add_rect, color=YELLOW_SOFT, radius=14, shadow=False)
    draw_icon_plus(surface, 394, 27, NAVY)
    surface.blit(fonts.caption_bold.render("Add", True, NAVY), (408, 20))
    hitboxes.append((add_rect, "add_alarm", None))

    alarms = (snapshot or {}).get("alarms") or []
    list_area = pygame.Rect(0, 52, LOGICAL_W, 236)
    surface.set_clip(list_area)

    if not alarms:
        empty = pygame.Rect(18, 66, LOGICAL_W - 36, 120)
        draw_soft_card(surface, empty, color=WHITE, radius=18)
        surface.blit(fonts.body_bold.render("No alarms set", True, NAVY), (186, 108))
        surface.blit(fonts.caption.render("Tap + Add to schedule an alarm", True, MUTED), (150, 134))
        surface.set_clip(None)
        return hitboxes, 0

    enabled_alarms = [a for a in alarms if a.get("enabled")]
    next_alarm = enabled_alarms[0] if enabled_alarms else alarms[0]
    others = [a for a in alarms if a.get("id") != next_alarm.get("id")]

    # Highlight card for next alarm
    hero_h = 84
    gap = 10
    card_h = 56
    total_h = hero_h + gap + len(others) * (card_h + gap)
    max_scroll = max(0, total_h - list_area.height + 8)
    clamped_scroll = max(0, min(scroll_y, max_scroll))

    y = 56 - clamped_scroll
    hero = pygame.Rect(18, y, LOGICAL_W - 36, hero_h)
    if hero.bottom >= list_area.top and hero.top <= list_area.bottom:
        draw_soft_card(surface, hero, color=YELLOW_SOFT, radius=20)
        draw_icon_alarm(surface, 40, y + 26, NAVY)
        surface.blit(fonts.caption_bold.render("NEXT ALARM", True, MUTED), (56, y + 18))
        surface.blit(fonts.h1.render(str(next_alarm.get("time_hhmm") or "--:--"), True, NAVY), (34, y + 40))
        surface.blit(fonts.body_bold.render(str(next_alarm.get("label") or "")[:18], True, NAVY), (120, y + 44))

        en = bool(next_alarm.get("enabled", False))
        tog_r = draw_pill(surface, fonts, 312, y + 26, "ON" if en else "OFF", MINT_SOFT if en else WHITE, NAVY)
        edit_r = pygame.Rect(368, y + 26, 32, 32)
        del_r = pygame.Rect(408, y + 26, 32, 32)
        draw_soft_card(surface, edit_r, color=WHITE, radius=10, shadow=False)
        draw_soft_card(surface, del_r, color=CORAL_SOFT, radius=10, shadow=False)
        draw_icon_edit(surface, edit_r.centerx, edit_r.centery, NAVY)
        draw_icon_trash(surface, del_r.centerx, del_r.centery, NAVY)
        hitboxes.append((tog_r, "toggle_alarm", next_alarm))
        hitboxes.append((edit_r, "edit_alarm", next_alarm))
        hitboxes.append((del_r, "delete_alarm", next_alarm))

    y += hero_h + gap
    for a in others:
        en = bool(a.get("enabled", False))
        card = pygame.Rect(18, y, LOGICAL_W - 36, card_h)
        if card.bottom >= list_area.top and card.top <= list_area.bottom:
            draw_soft_card(surface, card, color=WHITE, radius=16)
            surface.blit(fonts.h2.render(str(a.get("time_hhmm") or "--:--"), True, NAVY if en else MUTED), (34, y + 17))
            surface.blit(fonts.body.render(str(a.get("label") or "")[:18], True, NAVY if en else MUTED), (104, y + 19))

            tog_r = draw_pill(surface, fonts, 312, y + 15, "ON" if en else "OFF", MINT_SOFT if en else BG, NAVY)
            edit_r = pygame.Rect(368, y + 12, 32, 32)
            del_r = pygame.Rect(408, y + 12, 32, 32)
            draw_soft_card(surface, edit_r, color=SKY_SOFT, radius=10, shadow=False)
            draw_soft_card(surface, del_r, color=CORAL_SOFT, radius=10, shadow=False)
            draw_icon_edit(surface, edit_r.centerx, edit_r.centery, NAVY)
            draw_icon_trash(surface, del_r.centerx, del_r.centery, NAVY)
            hitboxes.append((tog_r, "toggle_alarm", a))
            hitboxes.append((edit_r, "edit_alarm", a))
            hitboxes.append((del_r, "delete_alarm", a))
        y += card_h + gap

    surface.set_clip(None)
    return hitboxes, max_scroll
