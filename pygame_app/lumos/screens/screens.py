"""Theme-aware 5-page non-touch UI + Study/Pomodoro override for 480x320 LUMOS display."""

from __future__ import annotations

from datetime import datetime
import time
from typing import Any
import pygame

from lumos.components.theme import (
    LOGICAL_W,
    Fonts,
    draw_circular_progress,
    draw_icon_alarm,
    draw_icon_bell,
    draw_icon_weather,
    draw_pill,
    draw_soft_card,
    format_seconds,
    get_theme,
    utc_iso_to_local_str,
)
from lumos.input.navigation import SCREEN_NAMES


def render_bottom_nav(
    surface: pygame.Surface,
    fonts: Fonts,
    current_index: int,
    connected: bool,
) -> None:
    t = get_theme()
    y_center = 305
    total_w = len(SCREEN_NAMES) * 24
    x = (LOGICAL_W - total_w) // 2

    for idx in range(len(SCREEN_NAMES)):
        is_cur = idx == current_index
        w = 22 if is_cur else 8
        col = t.navy if is_cur else t.divider
        pygame.draw.rect(surface, col, pygame.Rect(x, y_center - 3, w, 6), border_radius=4)
        x += w + 10

    if not connected:
        draw_pill(surface, fonts, 14, 292, "Reconnecting...", t.coral_soft, t.navy)


def render_posture_dot(
    surface: pygame.Surface,
    snapshot: dict[str, Any] | None,
    connected: bool,
) -> None:
    eff_on = bool((snapshot or {}).get("effective_posture_enabled", False)) and connected
    cx, cy = 456, 305
    if eff_on:
        pygame.draw.circle(surface, (209, 250, 229), (cx, cy), 9)
        pygame.draw.circle(surface, (34, 197, 94), (cx, cy), 5)
    else:
        pygame.draw.circle(surface, (226, 224, 218), (cx, cy), 8)
        pygame.draw.circle(surface, (165, 170, 182), (cx, cy), 4)


def render_pairing_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    qr_data: dict[str, Any] | None,
    connected: bool,
) -> None:
    t = get_theme()
    surface.blit(fonts.h1.render("Pair Your LUMOS", True, t.navy), (22, 18))
    surface.blit(fonts.body.render("Scan this code with the LUMOS mobile app", True, t.muted), (22, 46))

    if not connected:
        draw_pill(surface, fonts, 342, 20, "Connecting...", t.peach_soft, t.navy)

    if qr_data and qr_data.get("_pil_image") is not None:
        qr_surf = qr_data.get("_pygame_surface")
        if qr_surf is None:
            pil_img = qr_data["_pil_image"]
            if pil_img.size != (176, 176):
                pil_img = pil_img.resize((176, 176))
            qr_surf = pygame.image.fromstring(pil_img.tobytes(), pil_img.size, pil_img.mode)
            qr_data["_pygame_surface"] = qr_surf
        qr_card = pygame.Rect(22, 78, 196, 196)
        draw_soft_card(surface, qr_card, color=t.white, radius=20)
        surface.blit(qr_surf, (32, 88))

        info_card = pygame.Rect(234, 78, 224, 196)
        draw_soft_card(surface, info_card, color=t.lavender_soft, radius=20)
        surface.blit(fonts.h2.render("Quick Setup", True, t.navy), (252, 98))
        surface.blit(fonts.body.render("1. Open LUMOS app", True, t.navy), (252, 134))
        surface.blit(fonts.body.render("2. Tap QR icon & scan", True, t.navy), (252, 160))
        surface.blit(fonts.body.render("3. Enter your name", True, t.navy), (252, 186))
        draw_pill(surface, fonts, 252, 224, "Waiting for phone", t.white, t.muted)
    else:
        wait_card = pygame.Rect(22, 84, 436, 180)
        draw_soft_card(surface, wait_card, color=t.white, radius=20)
        surface.blit(fonts.body.render("Preparing pairing code...", True, t.muted), (150, 164))


def _greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


# --- STUDY / POMODORO OVERRIDE SCREEN ---

def render_study_override_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
) -> None:
    t = get_theme()
    sess_info = (snapshot or {}).get("session") or {}
    active = sess_info.get("active_session") or {}
    mode = str(sess_info.get("mode") or "study")
    phase = str(sess_info.get("current_phase") or "study")
    s_type = str(active.get("session_type") or "simple")

    focused_sec = float(active.get("focused_seconds") or 0.0)
    elapsed_sec = float(active.get("elapsed_seconds") or 0.0)
    remaining = sess_info.get("phase_remaining_seconds")
    phase_elapsed = float(sess_info.get("phase_elapsed_seconds") or 0.0)

    phase_title = "Study Session" if mode == "study" else ("Long Break" if phase == "long_break" else "Short Break")
    surface.blit(fonts.h1.render(phase_title, True, t.navy), (18, 14))
    badge_col = t.sky_soft if mode == "study" else t.lavender_soft
    cycle = (active.get("completed_cycles") or 0) + (1 if mode == "study" else 0)
    total_cycles = active.get("pomodoro_cycles_before_long_break") or 4
    badge_txt = f"Pomodoro • Cycle {cycle}/{total_cycles}" if s_type == "pomodoro" else "Simple Study"
    draw_pill(surface, fonts, 290, 14, badge_txt, badge_col, t.navy)

    timer_card = pygame.Rect(16, 52, 232, 186)
    draw_soft_card(surface, timer_card, color=t.white, radius=22)

    if remaining is not None:
        total = max(1.0, phase_elapsed + float(remaining))
        pct = min(1.0, phase_elapsed / total)
        main_timer = format_seconds(float(remaining))
        sub_txt = "Remaining"
    else:
        pct = (focused_sec % 3600.0) / 3600.0
        main_timer = format_seconds(focused_sec)
        sub_txt = "Focused"

    ring_c = (timer_card.centerx, timer_card.centery - 4)
    draw_circular_progress(surface, ring_c, 64, 8, pct, fg_color=t.navy, track_color=t.bg)
    t_surf = fonts.h1.render(main_timer, True, t.navy)
    surface.blit(t_surf, (ring_c[0] - t_surf.get_width() // 2, ring_c[1] - 14))
    s_surf = fonts.caption.render(sub_txt, True, t.muted)
    surface.blit(s_surf, (ring_c[0] - s_surf.get_width() // 2, ring_c[1] + 12))

    next_card = pygame.Rect(260, 52, 204, 88)
    draw_soft_card(surface, next_card, color=t.lavender_soft if mode == "study" else t.sky_soft, radius=18)
    surface.blit(fonts.caption_bold.render("UP NEXT", True, t.muted), (274, 64))
    if s_type == "pomodoro":
        if mode == "study":
            sb = active.get("pomodoro_short_break_minutes") or 5
            lb = active.get("pomodoro_long_break_minutes") or 15
            is_long_next = ((active.get("completed_cycles") or 0) + 1) % total_cycles == 0
            next_lbl = f"Long Break ({lb}m)" if is_long_next else f"Short Break ({sb}m)"
            next_sub = f"In {format_seconds(remaining)}" if remaining is not None else "At phase end"
        else:
            st = active.get("pomodoro_study_minutes") or 25
            next_lbl = f"Study ({st}m)"
            next_sub = f"In {format_seconds(remaining)}" if remaining is not None else "At break end"
    else:
        next_lbl = "Open-ended"
        next_sub = "Stop from phone app"
    surface.blit(fonts.body_bold.render(next_lbl, True, t.navy), (274, 86))
    surface.blit(fonts.caption.render(next_sub, True, t.muted), (274, 110))

    stats_card = pygame.Rect(260, 150, 204, 88)
    draw_soft_card(surface, stats_card, color=t.mint_soft, radius=18)
    surface.blit(fonts.caption_bold.render("SESSION TIME", True, t.muted), (274, 162))
    surface.blit(fonts.body_bold.render(f"Focused: {format_seconds(focused_sec)}", True, t.navy), (274, 184))
    surface.blit(fonts.caption.render(f"Elapsed: {format_seconds(elapsed_sec)}", True, t.muted), (274, 208))

    focus_active = bool(sess_info.get("focus_active", False))
    if mode == "break":
        st_col = t.lavender_soft
        st_msg = "Break Mode — Posture & attention paused"
    elif focus_active:
        st_col = t.mint_soft
        st_msg = "Focus Active — Posture & attention good"
    else:
        st_col = t.yellow_soft
        reason = str(sess_info.get("pause_reason") or "paused").replace("_", " ")
        st_msg = f"Focus Paused — {reason}"

    status_bar = pygame.Rect(16, 248, 448, 36)
    draw_soft_card(surface, status_bar, color=st_col, radius=16)
    st_surf = fonts.body_bold.render(st_msg[:44], True, t.navy)
    surface.blit(st_surf, (status_bar.centerx - st_surf.get_width() // 2, status_bar.centery - st_surf.get_height() // 2))


def render_desk_timer_override_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
) -> None:
    """Full-screen Stopwatch / Countdown Timer UI when active."""
    t = get_theme()
    dt = (snapshot or {}).get("desk_timer") or {}
    sw = dt.get("stopwatch") or {}
    tm = dt.get("timer") or {}
    tm_active = tm.get("state") in ("running", "paused", "finished")
    snap_mono = (snapshot or {}).get("_received_mono")
    age_sec = max(0.0, time.monotonic() - float(snap_mono)) if snap_mono is not None else 0.0

    if tm_active:
        lbl = str(tm.get("label") or "TIMER").upper()[:20]
        base_rem = max(0.0, float(tm.get("remaining_seconds") or 0.0))
        if tm.get("state") == "running":
            rem = max(0.0, base_rem - age_sec)
        else:
            rem = base_rem
        is_finished = tm.get("state") == "finished" or (tm.get("state") == "running" and rem <= 0.0)
        state_str = "TIME'S UP!" if is_finished else str(tm.get("state") or "").upper()
        val_str = "00:00" if is_finished else format_seconds(rem)
        dur = max(1.0, float(tm.get("duration_seconds") or 1.0))
        prog = 0.0 if is_finished else min(1.0, rem / dur)
        card_col = t.coral_soft if is_finished else t.yellow_soft
        badge_col = t.coral if is_finished else t.white
    else:
        lbl = "STOPWATCH"
        state_str = str(sw.get("state") or "").upper()
        base_elapsed = max(0.0, float(sw.get("elapsed_seconds") or 0.0))
        live_elapsed = base_elapsed + age_sec if sw.get("state") == "running" else base_elapsed
        val_str = format_seconds(live_elapsed)
        prog = 0.0
        card_col = t.sky_soft
        badge_col = t.white

    draw_pill(surface, fonts, 16, 14, f"{lbl}  •  {state_str}", badge_col, t.navy, radius=12)
    draw_pill(surface, fonts, 396, 14, datetime.now().strftime("%H:%M"), t.white, t.navy, radius=12)

    main_card = pygame.Rect(16, 56, 448, 224)
    draw_soft_card(surface, main_card, color=card_col, radius=24)

    v_surf = fonts.clock_xxl.render(val_str, True, t.navy)
    surface.blit(v_surf, (main_card.centerx - v_surf.get_width() // 2, main_card.centery - v_surf.get_height() // 2 - 12))

    if tm_active and tm.get("state") != "finished":
        bar_bg = pygame.Rect(40, main_card.bottom - 34, 400, 10)
        pygame.draw.rect(surface, t.white, bar_bg, border_radius=5)
        if prog > 0:
            pygame.draw.rect(surface, t.navy, pygame.Rect(bar_bg.x, bar_bg.y, max(8, int(bar_bg.width * prog)), 10), border_radius=5)
    elif not connected:
        draw_pill(surface, fonts, 170, main_card.bottom - 38, "Reconnecting...", t.coral_soft, t.navy)


# --- PAGE 1: HOME ---

def render_home_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> int:
    t = get_theme()
    now_local = datetime.now()
    user_name = str((snapshot or {}).get("user_name") or "Friend")
    greeting = f"{_greeting_for_hour(now_local.hour)}, {user_name[:18]}"
    date_str = now_local.strftime("%A, %d %B")

    surface.blit(fonts.h2.render(greeting, True, t.navy), (18, 12))
    surface.blit(fonts.caption.render(date_str, True, t.muted), (18, 33))

    clock_card = pygame.Rect(16, 54, 448, 108)
    draw_soft_card(surface, clock_card, color=t.white, radius=22)
    time_str = now_local.strftime("%H:%M")
    ampm_str = now_local.strftime("%p")
    t_surf = fonts.clock_xxl.render(time_str, True, t.navy)
    am_surf = fonts.h2.render(ampm_str, True, t.muted)
    total_clock_w = t_surf.get_width() + 10 + am_surf.get_width()
    cx_start = clock_card.centerx - total_clock_w // 2
    surface.blit(t_surf, (cx_start, clock_card.centery - t_surf.get_height() // 2))
    surface.blit(am_surf, (cx_start + t_surf.get_width() + 10, clock_card.centery + 8))

    card_w, card_h, gap, y_row = 142, 112, 11, 174

    # 1. Weather Card
    x1 = 16
    draw_soft_card(surface, pygame.Rect(x1, y_row, card_w, card_h), color=t.sky_soft, radius=18)
    weather = (snapshot or {}).get("weather") if connected else None
    cond = str(weather.get("condition") or "") if weather else ""
    draw_icon_weather(surface, x1 + card_w - 22, y_row + 22, cond)
    if weather:
        temp = f"{float(weather.get('temperature_c', 0)):.0f}°C"
        surface.blit(fonts.h1.render(temp, True, t.navy), (x1 + 14, y_row + 14))
        surface.blit(fonts.body_bold.render(cond[:13] or "Clear", True, t.navy), (x1 + 14, y_row + 52))
        loc = str(weather.get("location_name") or "Local")[:16]
        surface.blit(fonts.caption.render(loc, True, t.muted), (x1 + 14, y_row + 78))
    else:
        surface.blit(fonts.h1.render("--°", True, t.navy), (x1 + 14, y_row + 16))
        surface.blit(fonts.caption.render("No weather", True, t.muted), (x1 + 14, y_row + 58))

    # 2. Circular Task Progress Card
    x2 = x1 + card_w + gap
    draw_soft_card(surface, pygame.Rect(x2, y_row, card_w, card_h), color=t.mint_soft, radius=18)
    surface.blit(fonts.caption_bold.render("TASKS", True, t.muted), (x2 + 14, y_row + 12))
    tasks = (snapshot or {}).get("tasks") or []
    total_tasks = len(tasks)
    done_tasks = sum(1 for item in tasks if item.get("completed"))
    pct = (done_tasks / total_tasks) if total_tasks > 0 else 0.0
    ring_center = (x2 + card_w // 2, y_row + 66)
    draw_circular_progress(surface, ring_center, 28, 6, pct, fg_color=t.navy, track_color=t.white)
    cnt_surf = fonts.body_bold.render(f"{done_tasks}/{total_tasks}", True, t.navy)
    surface.blit(cnt_surf, (ring_center[0] - cnt_surf.get_width() // 2, ring_center[1] - cnt_surf.get_height() // 2))

    # 3. Next Reminder Card
    x3 = x2 + card_w + gap
    draw_soft_card(surface, pygame.Rect(x3, y_row, card_w, card_h), color=t.lavender_soft, radius=18)
    surface.blit(fonts.caption_bold.render("REMINDER", True, t.muted), (x3 + 14, y_row + 12))
    draw_icon_bell(surface, x3 + card_w - 20, y_row + 18, t.navy)
    upcoming = [r for r in ((snapshot or {}).get("reminders") or []) if not r.get("completed")]
    if upcoming:
        r = upcoming[0]
        surface.blit(fonts.body_bold.render(str(r.get("title") or "")[:14], True, t.navy), (x3 + 14, y_row + 44))
        t_str = utc_iso_to_local_str(r.get("remind_at"), "%d %b %H:%M")
        surface.blit(fonts.caption.render(t_str, True, t.muted), (x3 + 14, y_row + 72))
    else:
        surface.blit(fonts.body_bold.render("All clear", True, t.navy), (x3 + 14, y_row + 46))
        surface.blit(fonts.caption.render("No upcoming", True, t.muted), (x3 + 14, y_row + 72))

    return 0


# --- PAGE 2: REMINDERS ---

def render_reminders_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> int:
    t = get_theme()
    surface.blit(fonts.h1.render("Reminders", True, t.navy), (18, 14))
    reminders = (snapshot or {}).get("reminders") or []
    list_area = pygame.Rect(0, 52, LOGICAL_W, 236)
    surface.set_clip(list_area)

    if not reminders:
        empty = pygame.Rect(18, 66, LOGICAL_W - 36, 120)
        draw_soft_card(surface, empty, color=t.white, radius=18)
        surface.blit(fonts.body_bold.render("No reminders yet", True, t.navy), (176, 108))
        surface.blit(fonts.caption.render("Add reminders from the LUMOS app", True, t.muted), (144, 134))
        surface.set_clip(None)
        return 0

    card_h, gap = 74, 10
    total_h = len(reminders) * (card_h + gap)
    max_scroll = max(0, total_h - list_area.height + 8)
    clamped_scroll = max(0, min(scroll_y, max_scroll))

    pastels = [t.lavender_soft, t.peach_soft, t.sky_soft]
    y = 56 - clamped_scroll
    for idx, r in enumerate(reminders):
        done = bool(r.get("completed", False))
        card = pygame.Rect(18, y, LOGICAL_W - 36, card_h)
        if card.bottom >= list_area.top and card.top <= list_area.bottom:
            bg = t.white if done else pastels[idx % len(pastels)]
            draw_soft_card(surface, card, color=bg, radius=16)

            cx, cy = 42, y + 37
            pygame.draw.circle(surface, t.mint if done else t.white, (cx, cy), 10)
            pygame.draw.circle(surface, t.navy, (cx, cy), 10, width=2)
            if done:
                pygame.draw.line(surface, t.navy, (cx - 4, cy), (cx - 1, cy + 4), 2)
                pygame.draw.line(surface, t.navy, (cx - 1, cy + 4), (cx + 4, cy - 3), 2)

            full_title = str(r.get("title") or "")
            line1 = full_title[:36]
            line2 = full_title[36:72]
            t_col = t.muted if done else t.navy
            surface.blit(fonts.body_bold.render(line1, True, t_col), (64, y + 10))
            if line2:
                surface.blit(fonts.body.render(line2, True, t_col), (64, y + 28))
            t_str = utc_iso_to_local_str(r.get("remind_at"), "%d %b • %H:%M")
            surface.blit(fonts.caption.render(t_str, True, t.muted), (64, y + 48 if line2 else y + 36))
            draw_pill(surface, fonts, 370, y + 25, "Done" if done else "Upcoming", t.white if done else t.bg, t.navy)
        y += card_h + gap

    surface.set_clip(None)
    return max_scroll


# --- PAGE 3: TO-DO LIST ---

def render_todo_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
    strike_anim: tuple[int, str, float] | None = None,
) -> int:
    t = get_theme()
    tasks = [item for item in ((snapshot or {}).get("tasks") or []) if not item.get("completed")]
    if strike_anim is not None and all(item.get("id") != strike_anim[0] for item in tasks):
        tasks = [{"id": strike_anim[0], "title": strike_anim[1], "priority": "medium", "completed": True}, *tasks]
    done_count = sum(1 for item in tasks if item.get("completed"))

    surface.blit(fonts.h1.render("To-Do List", True, t.navy), (18, 14))
    bar_bg = pygame.Rect(18, 48, 390, 8)
    pygame.draw.rect(surface, t.divider, bar_bg, border_radius=4)
    pct = (done_count / len(tasks)) if tasks else 0.0
    if pct > 0:
        pygame.draw.rect(surface, t.mint, pygame.Rect(18, 48, max(8, int(390 * pct)), 8), border_radius=4)
    surface.blit(fonts.caption_bold.render(f"{done_count}/{len(tasks)}", True, t.muted), (418, 44))

    list_area = pygame.Rect(0, 66, LOGICAL_W, 222)
    surface.set_clip(list_area)

    if not tasks:
        empty = pygame.Rect(18, 76, LOGICAL_W - 36, 120)
        draw_soft_card(surface, empty, color=t.white, radius=18)
        surface.blit(fonts.body_bold.render("No tasks for today", True, t.navy), (170, 118))
        surface.blit(fonts.caption.render("Add tasks from the LUMOS app", True, t.muted), (154, 144))
        surface.set_clip(None)
        return 0

    card_h, gap = 56, 10
    total_h = len(tasks) * (card_h + gap)
    max_scroll = max(0, total_h - list_area.height + 8)
    clamped_scroll = max(0, min(scroll_y, max_scroll))

    y = 70 - clamped_scroll
    for item in tasks:
        done = bool(item.get("completed", False))
        card = pygame.Rect(18, y, LOGICAL_W - 36, card_h)
        if card.bottom >= list_area.top and card.top <= list_area.bottom:
            draw_soft_card(surface, card, color=t.white if not done else t.bg, radius=16)

            chk = pygame.Rect(30, y + 16, 24, 24)
            pygame.draw.rect(surface, t.mint if done else t.white, chk, border_radius=8)
            pygame.draw.rect(surface, t.navy, chk, width=2, border_radius=8)
            if done:
                pygame.draw.line(surface, t.navy, (chk.centerx - 4, chk.centery), (chk.centerx - 1, chk.centery + 4), 2)
                pygame.draw.line(surface, t.navy, (chk.centerx - 1, chk.centery + 4), (chk.centerx + 5, chk.centery - 4), 2)

            title = str(item.get("title") or "")[:30]
            due_at = item.get("due_at")
            t_col = t.muted if done else t.navy
            t_surf = fonts.body_bold.render(title, True, t_col)
            title_y = y + 11 if due_at else y + 18
            surface.blit(t_surf, (66, title_y))
            if due_at:
                due_txt = f"Due: {utc_iso_to_local_str(str(due_at))}"
                surface.blit(fonts.caption.render(due_txt, True, t.muted), (66, y + 31))

            if strike_anim is not None and item.get("id") == strike_anim[0]:
                prog = min(1.0, max(0.0, (time.monotonic() - strike_anim[2]) / 0.85))
                end_x = 66 + int((card.right - 90) * prog)
                pygame.draw.line(surface, t.coral, (66, y + card_h // 2), (end_x, y + card_h // 2), 3)
            elif done:
                pygame.draw.line(surface, t.muted, (66, title_y + 8), (66 + t_surf.get_width(), title_y + 8), 1)

            prio = str(item.get("priority") or "medium").lower()
            p_bg = t.coral_soft if prio == "high" else (t.yellow_soft if prio == "medium" else t.mint_soft)
            draw_pill(surface, fonts, 386, y + 16, prio.title(), p_bg, t.navy, radius=8)
        y += card_h + gap

    surface.set_clip(None)
    return max_scroll


# --- PAGE 4: ALARMS ---

def render_alarms_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> int:
    t = get_theme()
    surface.blit(fonts.h1.render("Alarms", True, t.navy), (18, 14))
    alarms = (snapshot or {}).get("alarms") or []
    list_area = pygame.Rect(0, 52, LOGICAL_W, 236)
    surface.set_clip(list_area)

    if not alarms:
        empty = pygame.Rect(18, 66, LOGICAL_W - 36, 120)
        draw_soft_card(surface, empty, color=t.white, radius=18)
        surface.blit(fonts.body_bold.render("No alarms set", True, t.navy), (186, 108))
        surface.blit(fonts.caption.render("Schedule alarms in the LUMOS app", True, t.muted), (146, 134))
        surface.set_clip(None)
        return 0

    enabled_alarms = [a for a in alarms if a.get("enabled")]
    next_alarm = enabled_alarms[0] if enabled_alarms else alarms[0]
    others = [a for a in alarms if a.get("id") != next_alarm.get("id")]

    hero_h, gap, card_h = 84, 10, 56
    total_h = hero_h + gap + len(others) * (card_h + gap)
    max_scroll = max(0, total_h - list_area.height + 8)
    clamped_scroll = max(0, min(scroll_y, max_scroll))

    y = 56 - clamped_scroll
    hero = pygame.Rect(18, y, LOGICAL_W - 36, hero_h)
    if hero.bottom >= list_area.top and hero.top <= list_area.bottom:
        draw_soft_card(surface, hero, color=t.yellow_soft, radius=20)
        draw_icon_alarm(surface, 40, y + 26, t.navy)
        surface.blit(fonts.caption_bold.render("NEXT ALARM", True, t.muted), (56, y + 18))
        surface.blit(fonts.h1.render(str(next_alarm.get("time_hhmm") or "--:--"), True, t.navy), (34, y + 40))
        surface.blit(fonts.body_bold.render(str(next_alarm.get("label") or "")[:24], True, t.navy), (120, y + 44))
        en = bool(next_alarm.get("enabled", False))
        draw_pill(surface, fonts, 400, y + 28, "ON" if en else "OFF", t.mint_soft if en else t.white, t.navy)

    y += hero_h + gap
    for a in others:
        en = bool(a.get("enabled", False))
        card = pygame.Rect(18, y, LOGICAL_W - 36, card_h)
        if card.bottom >= list_area.top and card.top <= list_area.bottom:
            draw_soft_card(surface, card, color=t.white, radius=16)
            surface.blit(fonts.h2.render(str(a.get("time_hhmm") or "--:--"), True, t.navy if en else t.muted), (34, y + 17))
            surface.blit(fonts.body.render(str(a.get("label") or "")[:24], True, t.navy if en else t.muted), (104, y + 19))
            draw_pill(surface, fonts, 400, y + 16, "ON" if en else "OFF", t.mint_soft if en else t.bg, t.navy)
        y += card_h + gap

    surface.set_clip(None)
    return max_scroll


# --- PAGE 5: ANALYTICS ---

def render_analytics_screen(
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int = 0,
) -> int:
    t = get_theme()
    surface.blit(fonts.h1.render("Analytics", True, t.navy), (18, 14))
    today = (snapshot or {}).get("analytics_today") or {}

    focused_sec = today.get("today_focused_seconds", 0)
    sessions_cnt = today.get("today_sessions", 0)
    pos_pct = today.get("posture_percent")
    att_pct = today.get("attention_percent")

    c1 = pygame.Rect(18, 54, 216, 102)
    draw_soft_card(surface, c1, color=t.mint_soft, radius=18)
    surface.blit(fonts.caption_bold.render("FOCUSED TODAY", True, t.muted), (34, 68))
    surface.blit(fonts.h1.render(format_seconds(focused_sec), True, t.navy), (34, 92))
    surface.blit(fonts.caption.render("Active study time", True, t.muted), (34, 126))

    c2 = pygame.Rect(246, 54, 216, 102)
    draw_soft_card(surface, c2, color=t.sky_soft, radius=18)
    surface.blit(fonts.caption_bold.render("SESSIONS TODAY", True, t.muted), (262, 68))
    surface.blit(fonts.h1.render(str(sessions_cnt), True, t.navy), (262, 92))
    mode_lbl = str((snapshot or {}).get("mode") or "normal").title()
    surface.blit(fonts.caption.render(f"Mode: {mode_lbl}", True, t.muted), (262, 126))

    c3 = pygame.Rect(18, 168, 216, 112)
    draw_soft_card(surface, c3, color=t.lavender_soft, radius=18)
    surface.blit(fonts.caption_bold.render("POSTURE SCORE", True, t.muted), (34, 182))
    p_str = f"{pos_pct:.0f}%" if pos_pct is not None else "N/A"
    surface.blit(fonts.h1.render(p_str, True, t.navy), (34, 206))
    pygame.draw.rect(surface, t.white, pygame.Rect(34, 246, 184, 8), border_radius=4)
    if pos_pct is not None and pos_pct > 0:
        pygame.draw.rect(surface, t.navy, pygame.Rect(34, 246, max(8, int(184 * min(1.0, pos_pct / 100.0))), 8), border_radius=4)

    c4 = pygame.Rect(246, 168, 216, 112)
    draw_soft_card(surface, c4, color=t.peach_soft, radius=18)
    surface.blit(fonts.caption_bold.render("ATTENTION SCORE", True, t.muted), (262, 182))
    a_str = f"{att_pct:.0f}%" if att_pct is not None else "N/A"
    surface.blit(fonts.h1.render(a_str, True, t.navy), (262, 206))
    pygame.draw.rect(surface, t.white, pygame.Rect(262, 246, 184, 8), border_radius=4)
    if att_pct is not None and att_pct > 0:
        pygame.draw.rect(surface, t.navy, pygame.Rect(262, 246, max(8, int(184 * min(1.0, att_pct / 100.0))), 8), border_radius=4)

    return 0
