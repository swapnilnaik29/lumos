"""LUMOS portable Pygame display client (480x320 3:2 touchscreen target).

Warm pastel minimal UI with 4 horizontally swipeable pages:
1. Home  2. Reminders  3. To-Do List  4. Alarms
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Any
import pygame

from lumos.animations.effects import AnimationManager
from lumos.components.theme import BG, LOGICAL_H, LOGICAL_W, Fonts
from lumos.config.settings import DisplayConfig
from lumos.input.navigation import SCREEN_NAMES, ScreenNavigator
from lumos.screens.screens import (
    render_alarms_screen,
    render_bottom_nav,
    render_home_screen,
    render_pairing_screen,
    render_reminders_screen,
    render_todo_screen,
)
from lumos.screens.touch_modal import TouchModal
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
) -> tuple[list[tuple[pygame.Rect, str, Any]], int]:
    if name == "home":
        return render_home_screen(surface, fonts, snapshot, connected, scroll_y)
    if name == "reminders":
        return render_reminders_screen(surface, fonts, snapshot, connected, scroll_y)
    if name == "todo":
        return render_todo_screen(surface, fonts, snapshot, connected, scroll_y)
    if name == "alarms":
        return render_alarms_screen(surface, fonts, snapshot, connected, scroll_y)
    return [], 0


def _to_logical(pos: tuple[int, int], win_w: int, win_h: int) -> tuple[int, int]:
    lx = int(pos[0] * LOGICAL_W / max(1, win_w))
    ly = int(pos[1] * LOGICAL_H / max(1, win_h))
    return lx, ly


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
    prev_canvas = pygame.Surface((LOGICAL_W, LOGICAL_H))
    curr_canvas = pygame.Surface((LOGICAL_W, LOGICAL_H))
    fonts = Fonts()
    clock = pygame.time.Clock()
    navigator = ScreenNavigator()
    anims = AnimationManager()
    modal = TouchModal()

    client = BackendClient(cfg)
    client.start()

    scroll_offsets: dict[str, int] = {name: 0 for name in SCREEN_NAMES}
    max_scroll_by_screen: dict[str, int] = {name: 0 for name in SCREEN_NAMES}
    active_hitboxes: list[tuple[pygame.Rect, str, Any]] = []
    nav_hitboxes: list[tuple[pygame.Rect, int]] = []

    drag_start: tuple[int, int] | None = None
    drag_last: tuple[int, int] | None = None
    drag_moved: bool = False

    was_registered: bool | None = None
    running = True

    try:
        while running:
            try:
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            if modal.active:
                                modal.close()
                            else:
                                running = False
                        elif not modal.active:
                            if event.key == pygame.K_RIGHT:
                                navigator.handle_swipe("right")
                            elif event.key == pygame.K_LEFT:
                                navigator.handle_swipe("left")
                            elif event.key == pygame.K_UP:
                                navigator.handle_swipe("up")
                            elif event.key == pygame.K_DOWN:
                                navigator.handle_swipe("down")
                    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                        lpos = _to_logical(event.pos, win_w, win_h)
                        if modal.active:
                            modal.handle_tap(lpos, client)
                        else:
                            drag_start = lpos
                            drag_last = lpos
                            drag_moved = False
                    elif event.type == pygame.MOUSEMOTION and drag_start is not None and not modal.active:
                        lpos = _to_logical(event.pos, win_w, win_h)
                        dy = lpos[1] - (drag_last[1] if drag_last else lpos[1])
                        if abs(lpos[0] - drag_start[0]) > 10 or abs(lpos[1] - drag_start[1]) > 10:
                            drag_moved = True
                        scr = navigator.current
                        if abs(dy) > 0 and abs(lpos[1] - drag_start[1]) > abs(lpos[0] - drag_start[0]):
                            max_s = max_scroll_by_screen.get(scr, 0)
                            scroll_offsets[scr] = max(0, min(max_s, scroll_offsets[scr] - dy))
                        drag_last = lpos
                    elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and not modal.active:
                        lpos = _to_logical(event.pos, win_w, win_h)
                        if drag_start is not None:
                            dx = lpos[0] - drag_start[0]
                            dy = lpos[1] - drag_start[1]
                            if abs(dx) >= 48 and abs(dx) > abs(dy) * 1.2:
                                navigator.handle_swipe("left" if dx > 0 else "right")
                            elif not drag_moved:
                                # Process tap on nav dots or action hitboxes
                                tapped_nav = False
                                for rect, idx in nav_hitboxes:
                                    if rect.collidepoint(lpos):
                                        navigator.go_to(idx)
                                        tapped_nav = True
                                        break
                                if not tapped_nav:
                                    for rect, action, item in active_hitboxes:
                                        if rect.collidepoint(lpos):
                                            _handle_ui_action(action, item, modal, client)
                                            break
                        drag_start = None
                        drag_last = None
                        drag_moved = False
                    elif event.type == pygame.MOUSEWHEEL and not modal.active:
                        scr = navigator.current
                        max_s = max_scroll_by_screen.get(scr, 0)
                        scroll_offsets[scr] = max(0, min(max_s, scroll_offsets[scr] - event.y * 24))

                # Consume WebSocket events
                for msg in client.pop_events():
                    ev_type = msg.get("event_type")
                    payload = msg.get("payload") or {}
                    if ev_type == "gesture_navigation" and not modal.active:
                        navigator.handle_swipe(payload.get("direction", ""))
                    elif ev_type == "gesture_feedback":
                        anims.trigger_gesture_feedback(
                            payload.get("animation", "rejected"),
                            payload.get("status", ""),
                        )
                    elif ev_type == "pairing_completed":
                        anims.trigger_welcome(payload.get("user_name") or "Friend")

                snapshot = client.get_snapshot()
                connected = client.is_connected()
                registered = bool(snapshot.get("registered", False)) if snapshot else False

                if was_registered is False and registered and not anims.is_welcome_active():
                    anims.trigger_welcome((snapshot or {}).get("user_name") or "Friend")
                if snapshot is not None:
                    was_registered = registered

                canvas.fill(BG)

                if anims.is_welcome_active():
                    anims.render_overlays(canvas, fonts, False, None, not connected)
                elif snapshot is not None and not registered:
                    render_pairing_screen(canvas, fonts, client.get_qr_data(), connected)
                else:
                    is_anim, prog, direction = navigator.transition_progress()
                    scr = navigator.current
                    if is_anim:
                        prev_scr = navigator.previous
                        prev_canvas.fill(BG)
                        curr_canvas.fill(BG)
                        _render_page_by_name(prev_scr, prev_canvas, fonts, snapshot, connected, scroll_offsets[prev_scr])
                        active_hitboxes, max_s = _render_page_by_name(
                            scr, curr_canvas, fonts, snapshot, connected, scroll_offsets[scr]
                        )
                        max_scroll_by_screen[scr] = max_s
                        offset_px = int(LOGICAL_W * (1.0 - prog)) * direction
                        canvas.blit(prev_canvas, (offset_px - LOGICAL_W * direction, 0))
                        canvas.blit(curr_canvas, (offset_px, 0))
                    else:
                        active_hitboxes, max_s = _render_page_by_name(
                            scr, canvas, fonts, snapshot, connected, scroll_offsets[scr]
                        )
                        max_scroll_by_screen[scr] = max_s

                    nav_hitboxes = render_bottom_nav(canvas, fonts, navigator.index, connected)

                    posture_warn = bool((snapshot or {}).get("posture_warning_active", False))
                    posture_reason = ((snapshot or {}).get("vision") or {}).get("posture_reason")
                    anims.render_overlays(canvas, fonts, posture_warn, posture_reason, not connected)
                    modal.render(canvas, fonts)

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


def _handle_ui_action(action: str, item: Any, modal: TouchModal, client: BackendClient) -> None:
    if action == "add_reminder":
        modal.open_reminder()
    elif action == "edit_reminder" and item:
        modal.open_reminder(item)
    elif action == "toggle_reminder" and item:
        client.update_reminder(item["id"], completed=not bool(item.get("completed", False)))
    elif action == "delete_reminder" and item:
        client.delete_reminder(item["id"])
    elif action == "add_task":
        modal.open_task()
    elif action == "edit_task" and item:
        modal.open_task(item)
    elif action == "toggle_task" and item:
        client.update_task(item["id"], completed=not bool(item.get("completed", False)))
    elif action == "delete_task" and item:
        client.delete_task(item["id"])
    elif action == "add_alarm":
        modal.open_alarm()
    elif action == "edit_alarm" and item:
        modal.open_alarm(item)
    elif action == "toggle_alarm" and item:
        client.update_alarm(item["id"], enabled=not bool(item.get("enabled", False)))
    elif action == "delete_alarm" and item:
        client.delete_alarm(item["id"])


if __name__ == "__main__":
    main()
