"""LUMOS portable Pygame display client (480x320 3:2 non-touch gesture-driven).

Pages:
1. Home  2. Reminders  3. To-Do List  4. Alarms  5. Analytics
- Left/Right hand swipes switch pages.
- Up/Down hand swipes scroll lists vertically.
- Study/Break sessions override the display with the Pomodoro/Study Timer UI
  and show a Focus Paused pop-up if posture or attention drops.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from typing import Any
import pygame

from lumos.animations.effects import AnimationManager, ThemeBackdrop
from lumos.animations.orb_overlay import BumblebeeOrbOverlay
from lumos.components.theme import LOGICAL_H, LOGICAL_W, Fonts, get_theme, set_theme
from lumos.config.settings import DisplayConfig
from lumos.input.navigation import SCREEN_NAMES, ScreenNavigator
from lumos.screens.screens import (
    render_alarms_screen,
    render_analytics_screen,
    render_bottom_nav,
    render_desk_timer_override_screen,
    render_home_screen,
    render_pairing_screen,
    render_posture_dot,
    render_reminders_screen,
    render_study_override_screen,
    render_todo_screen,
)
from lumos.services.backend_client import BackendClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("lumos.display")


def _render_page_by_name(
    name: str,
    surface: pygame.Surface,
    fonts: Fonts,
    snapshot: dict[str, Any] | None,
    connected: bool,
    scroll_y: int,
    strike_anim: tuple[int, str, float] | None = None,
) -> int:
    if name == "home":
        return render_home_screen(surface, fonts, snapshot, connected, scroll_y)
    if name == "reminders":
        return render_reminders_screen(surface, fonts, snapshot, connected, scroll_y)
    if name == "todo":
        return render_todo_screen(surface, fonts, snapshot, connected, scroll_y, strike_anim=strike_anim)
    if name == "alarms":
        return render_alarms_screen(surface, fonts, snapshot, connected, scroll_y)
    if name == "analytics":
        return render_analytics_screen(surface, fonts, snapshot, connected, scroll_y)
    return 0


def _study_pause_message(snapshot: dict[str, Any] | None) -> str | None:
    if not snapshot:
        return None
    sess = snapshot.get("session") or {}
    if sess.get("mode") != "study" or sess.get("focus_active", False):
        return None
    pause_reason = str(sess.get("pause_reason") or "").strip()
    if pause_reason == "user_paused":
        return "Session paused by user"
    if not snapshot.get("camera_connected", True):
        return "Camera disconnected — check feed"
    vision = snapshot.get("vision") or {}
    if not vision.get("presence", False):
        return "Person absent — return to desk"
    if vision.get("posture_state") == "incorrect":
        reason = str(vision.get("posture_reason") or "sit upright").replace("_", " ")
        return f"Bad posture: {reason}"
    if vision.get("attention_state") == "inattentive":
        reason = str(vision.get("attention_reason") or "look toward desk").replace("_", " ")
        return f"Attention lost: {reason}"
    if vision.get("attention_state") != "attentive":
        reason = str(vision.get("attention_reason") or "face not visible").replace("_", " ")
        return f"Attention paused: {reason}"
    if vision.get("posture_state") != "correct":
        reason = str(vision.get("posture_reason") or "align shoulders").replace("_", " ")
        return f"Posture check: {reason}"
    reason = (pause_reason or "check posture & attention").replace("_", " ")
    return reason


def main() -> None:
    parser = argparse.ArgumentParser(description="LUMOS Portable Pygame Display")
    parser.add_argument("--windowed", action="store_true", help="Run in a 480x320 window instead of fullscreen")
    args = parser.parse_args()

    cfg = DisplayConfig()
    if args.windowed:
        cfg.fullscreen = False

    pygame.init()
    flags = pygame.FULLSCREEN if cfg.fullscreen else 0
    win_w = int(cfg.width * cfg.scale)
    win_h = int(cfg.height * cfg.scale)
    window = pygame.display.set_mode((win_w, win_h), flags)
    pygame.display.set_caption("LUMOS")

    canvas = pygame.Surface((LOGICAL_W, LOGICAL_H))
    prev_canvas = pygame.Surface((LOGICAL_W, LOGICAL_H), pygame.SRCALPHA)
    curr_canvas = pygame.Surface((LOGICAL_W, LOGICAL_H), pygame.SRCALPHA)
    fonts = Fonts()
    clock = pygame.time.Clock()
    navigator = ScreenNavigator()
    anims = AnimationManager()
    orb_overlay = BumblebeeOrbOverlay()
    backdrop = ThemeBackdrop()

    client = BackendClient(cfg)
    client.start()

    scroll_offsets: dict[str, int] = {name: 0 for name in SCREEN_NAMES}
    max_scroll_by_screen: dict[str, int] = {name: 0 for name in SCREEN_NAMES}

    was_registered: bool | None = None
    active_todo_strike: tuple[int, str, float] | None = None
    running = True

    def _scroll_current(delta: int) -> None:
        scr = navigator.current
        max_s = max_scroll_by_screen.get(scr, 0)
        scroll_offsets[scr] = max(0, min(max_s, scroll_offsets[scr] + delta))

    try:
        while running:
            try:
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            running = False
                        elif event.key == pygame.K_RIGHT:
                            navigator.handle_swipe("right")
                        elif event.key == pygame.K_LEFT:
                            navigator.handle_swipe("left")
                        elif event.key == pygame.K_UP:
                            _scroll_current(-72)
                        elif event.key == pygame.K_DOWN:
                            _scroll_current(72)
                    elif event.type == pygame.MOUSEWHEEL:
                        _scroll_current(-event.y * 36)

                # Consume WebSocket events
                for msg in client.pop_events():
                    ev_type = msg.get("event_type")
                    payload = msg.get("payload") or {}
                    if ev_type == "gesture_navigation":
                        direction = payload.get("direction", "")
                        if direction in ("left", "right"):
                            navigator.handle_swipe(direction)
                        elif direction == "up":
                            _scroll_current(-72)
                        elif direction == "down":
                            _scroll_current(72)
                    elif ev_type == "gesture_feedback":
                        anims.trigger_gesture_feedback(
                            payload.get("animation", "rejected"),
                            payload.get("status", ""),
                        )
                    elif ev_type == "theme_updated":
                        new_theme = payload.get("ui_theme", "pastel")
                        set_theme(new_theme)
                        anims.trigger_theme_download(new_theme)
                    elif ev_type == "pairing_completed":
                        anims.trigger_welcome(payload.get("user_name") or "Friend")
                    elif ev_type == "orb_state":
                        orb_overlay.set_state(
                            payload.get("orb_state", "IDLE"),
                            amplitude=payload.get("amplitude", 0.35),
                            envelope=payload.get("amplitude_envelope"),
                            tool=payload.get("tool", ""),
                        )
                    elif ev_type == "ui_navigate":
                        nav_page = str(payload.get("page", "home")).lower()
                        page_map = {
                            "home": 0,
                            "reminders": 1,
                            "todos": 2,
                            "alarms": 3,
                            "analytics": 4,
                            "posture": 4,
                            "study_session": 0,
                            "pomodoro": 0,
                        }
                        if nav_page in page_map:
                            navigator.go_to(page_map[nav_page])
                    elif ev_type == "todo_completed_anim":
                        tid = payload.get("todo_id")
                        if tid is not None:
                            active_todo_strike = (
                                int(tid),
                                str(payload.get("title") or "Task"),
                                time.monotonic(),
                            )
                            navigator.go_to(2)

                snapshot = client.get_snapshot()
                connected = client.is_connected()
                registered = bool(snapshot.get("registered", False)) if snapshot else False

                if snapshot and snapshot.get("ui_theme"):
                    snap_theme = str(snapshot["ui_theme"])
                    if snap_theme != get_theme().name:
                        set_theme(snap_theme)
                        anims.trigger_theme_download(snap_theme)

                if was_registered is False and registered and not anims.is_welcome_active():
                    anims.trigger_welcome((snapshot or {}).get("user_name") or "Friend")
                if snapshot is not None:
                    was_registered = registered

                t = get_theme()
                canvas.fill(t.bg)
                backdrop.render(canvas, t.name)

                if anims.is_welcome_active():
                    anims.render_overlays(canvas, fonts, False, None, not connected)
                elif snapshot is not None and not registered:
                    render_pairing_screen(canvas, fonts, client.get_qr_data(), connected)
                else:
                    mode = (snapshot or {}).get("mode", "normal")
                    active_sess = ((snapshot or {}).get("session") or {}).get("active_session")
                    dt = (snapshot or {}).get("desk_timer") or {}
                    sw_state = (dt.get("stopwatch") or {}).get("state", "idle")
                    tm_state = (dt.get("timer") or {}).get("state", "idle")
                    desk_timer_active = sw_state in ("running", "paused") or tm_state in (
                        "running",
                        "paused",
                        "finished",
                    )
                    if mode in ("study", "break") and active_sess is not None:
                        render_study_override_screen(canvas, fonts, snapshot, connected)
                        render_posture_dot(canvas, snapshot, connected)
                        pause_detail = _study_pause_message(snapshot)
                        anims.render_overlays(
                            canvas, fonts, False, None, not connected, study_pause_detail=pause_detail
                        )
                    elif desk_timer_active:
                        render_desk_timer_override_screen(canvas, fonts, snapshot, connected)
                        render_posture_dot(canvas, snapshot, connected)
                        posture_warn = bool((snapshot or {}).get("posture_warning_active", False))
                        posture_reason = ((snapshot or {}).get("vision") or {}).get("posture_reason")
                        anims.render_overlays(canvas, fonts, posture_warn, posture_reason, not connected)
                    else:
                        is_anim, prog, direction = navigator.transition_progress()
                        scr = navigator.current
                        if active_todo_strike is not None and time.monotonic() - active_todo_strike[2] >= 3.0:
                            active_todo_strike = None
                            navigator.go_to(0)
                        if is_anim:
                            prev_scr = navigator.previous
                            prev_canvas.fill((0, 0, 0, 0))
                            curr_canvas.fill((0, 0, 0, 0))
                            _render_page_by_name(
                                prev_scr, prev_canvas, fonts, snapshot, connected, scroll_offsets[prev_scr], active_todo_strike
                            )
                            max_s = _render_page_by_name(
                                scr, curr_canvas, fonts, snapshot, connected, scroll_offsets[scr], active_todo_strike
                            )
                            max_scroll_by_screen[scr] = max_s
                            offset_px = int(LOGICAL_W * (1.0 - prog)) * direction
                            canvas.blit(prev_canvas, (offset_px - LOGICAL_W * direction, 0))
                            canvas.blit(curr_canvas, (offset_px, 0))
                        else:
                            max_s = _render_page_by_name(
                                scr, canvas, fonts, snapshot, connected, scroll_offsets[scr], active_todo_strike
                            )
                            max_scroll_by_screen[scr] = max_s

                        render_bottom_nav(canvas, fonts, navigator.index, connected)
                        render_posture_dot(canvas, snapshot, connected)

                        posture_warn = bool((snapshot or {}).get("posture_warning_active", False))
                        posture_reason = ((snapshot or {}).get("vision") or {}).get("posture_reason")
                        anims.render_overlays(canvas, fonts, posture_warn, posture_reason, not connected)

                orb_overlay.render(canvas, fonts)

                frame_surf = canvas
                if cfg.orientation in (90, 180, 270):
                    frame_surf = pygame.transform.rotate(frame_surf, cfg.orientation)
                if frame_surf.get_size() != (win_w, win_h):
                    frame_surf = pygame.transform.smoothscale(frame_surf, (win_w, win_h))

                window.blit(frame_surf, (0, 0))
                pygame.display.flip()
            except Exception as exc:
                logger.exception("Pygame render loop error (recovered): %s", exc)

            clock.tick(cfg.target_fps)

    finally:
        client.stop()
        pygame.quit()
        sys.exit(0)


if __name__ == "__main__":
    main()
