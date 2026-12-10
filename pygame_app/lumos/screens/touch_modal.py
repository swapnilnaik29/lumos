"""Touch-friendly on-screen modal for adding/editing Tasks, Reminders, and Alarms."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import pygame

from lumos.components.theme import (
    BG,
    CORAL,
    CORAL_SOFT,
    LAVENDER_SOFT,
    LOGICAL_H,
    LOGICAL_W,
    MINT_SOFT,
    MUTED,
    NAVY,
    PEACH_SOFT,
    SKY_SOFT,
    WHITE,
    YELLOW_SOFT,
    Fonts,
    draw_pill,
    draw_soft_card,
)

KEY_ROWS = [
    list("QWERTYUIOP"),
    list("ASDFGHJKL"),
    list("ZXCVBNM "),
]


class TouchModal:
    """In-app touch modal so add/edit works without a physical keyboard."""

    def __init__(self) -> None:
        self.active: bool = False
        self.kind: str = "task"  # "task" | "reminder" | "alarm"
        self.item_id: int | None = None
        self.text: str = ""
        self.priority: str = "medium"
        self.minutes_ahead: int = 30
        self.alarm_hour: int = 7
        self.alarm_min: int = 30
        self._hitboxes: list[tuple[pygame.Rect, str, Any]] = []

    def open_task(self, item: dict[str, Any] | None = None) -> None:
        self.active = True
        self.kind = "task"
        self.item_id = item["id"] if item else None
        self.text = str(item.get("title") or "") if item else ""
        self.priority = str(item.get("priority") or "medium") if item else "medium"

    def open_reminder(self, item: dict[str, Any] | None = None) -> None:
        self.active = True
        self.kind = "reminder"
        self.item_id = item["id"] if item else None
        self.text = str(item.get("title") or "") if item else ""
        self.minutes_ahead = 30

    def open_alarm(self, item: dict[str, Any] | None = None) -> None:
        self.active = True
        self.kind = "alarm"
        self.item_id = item["id"] if item else None
        self.text = str(item.get("label") or "Study") if item else "Study"
        if item and item.get("time_hhmm"):
            try:
                parts = str(item["time_hhmm"]).split(":")
                self.alarm_hour = int(parts[0]) % 24
                self.alarm_min = int(parts[1]) % 60
            except Exception:
                self.alarm_hour, self.alarm_min = 7, 30
        else:
            self.alarm_hour, self.alarm_min = 7, 30

    def close(self) -> None:
        self.active = False

    def handle_tap(self, pos: tuple[int, int], client) -> bool:
        """Process a touch tap inside the modal. Returns True if consumed."""
        if not self.active:
            return False

        for rect, action, val in self._hitboxes:
            if rect.collidepoint(pos):
                if action == "cancel":
                    self.close()
                elif action == "save":
                    self._commit(client)
                    self.close()
                elif action == "key":
                    if len(self.text) < 28:
                        self.text += str(val)
                elif action == "bksp":
                    self.text = self.text[:-1]
                elif action == "priority":
                    self.priority = str(val)
                elif action == "mins":
                    self.minutes_ahead = max(5, self.minutes_ahead + int(val))
                elif action == "hour":
                    self.alarm_hour = (self.alarm_hour + int(val)) % 24
                elif action == "min":
                    self.alarm_min = (self.alarm_min + int(val)) % 60
                return True
        return True

    def _commit(self, client) -> None:
        title = self.text.strip() or (
            "New Task" if self.kind == "task" else ("Reminder" if self.kind == "reminder" else "Alarm")
        )
        if self.kind == "task":
            if self.item_id is not None:
                client.update_task(self.item_id, title=title, priority=self.priority)
            else:
                client.create_task(title=title, priority=self.priority)
        elif self.kind == "reminder":
            remind_iso = (
                datetime.now(timezone.utc) + timedelta(minutes=self.minutes_ahead)
            ).isoformat()
            if self.item_id is not None:
                client.update_reminder(self.item_id, title=title, remind_at=remind_iso)
            else:
                client.create_reminder(title=title, remind_at_iso=remind_iso)
        elif self.kind == "alarm":
            hhmm = f"{self.alarm_hour:02d}:{self.alarm_min:02d}"
            if self.item_id is not None:
                client.update_alarm(self.item_id, label=title, time_hhmm=hhmm)
            else:
                client.create_alarm(label=title, time_hhmm=hhmm, enabled=True)

    def render(self, surface: pygame.Surface, fonts: Fonts) -> None:
        if not self.active:
            return
        self._hitboxes.clear()

        # Soft backdrop
        dim = pygame.Surface((LOGICAL_W, LOGICAL_H), pygame.SRCALPHA)
        dim.fill((32, 40, 63, 95))
        surface.blit(dim, (0, 0))

        card = pygame.Rect(14, 10, LOGICAL_W - 28, LOGICAL_H - 20)
        draw_soft_card(surface, card, color=BG, radius=20)

        mode_verb = "Edit" if self.item_id is not None else "New"
        heading = f"{mode_verb} {self.kind.title()}"
        surface.blit(fonts.h2.render(heading, True, NAVY), (28, 22))

        cancel_r = draw_pill(surface, fonts, 340, 20, "Cancel", CORAL_SOFT, NAVY)
        save_r = draw_pill(surface, fonts, 402, 20, "Save", MINT_SOFT, NAVY)
        self._hitboxes.append((cancel_r, "cancel", None))
        self._hitboxes.append((save_r, "save", None))

        # Input field
        inp_rect = pygame.Rect(28, 52, LOGICAL_W - 56, 34)
        draw_soft_card(surface, inp_rect, color=WHITE, radius=12, shadow=False)
        shown = self.text if self.text else "Tap keys below..."
        col = NAVY if self.text else MUTED
        surface.blit(fonts.body.render(shown[:34], True, col), (38, 61))

        # Context controls row (priority / minutes / alarm time)
        y_opt = 94
        if self.kind == "task":
            surface.blit(fonts.caption_bold.render("Priority:", True, MUTED), (28, y_opt + 5))
            px = 86
            for p_val, p_col in [("low", MINT_SOFT), ("medium", YELLOW_SOFT), ("high", CORAL_SOFT)]:
                bg = p_col if self.priority == p_val else WHITE
                r = draw_pill(surface, fonts, px, y_opt, p_val.title(), bg, NAVY)
                if self.priority == p_val:
                    pygame.draw.rect(surface, NAVY, r, width=1, border_radius=10)
                self._hitboxes.append((r, "priority", p_val))
                px = r.right + 8
        elif self.kind == "reminder":
            surface.blit(fonts.caption_bold.render("In:", True, MUTED), (28, y_opt + 5))
            r_sub = draw_pill(surface, fonts, 56, y_opt, "-15m", SKY_SOFT, NAVY)
            r_val = draw_pill(surface, fonts, 112, y_opt, f"{self.minutes_ahead} min", LAVENDER_SOFT, NAVY)
            r_add = draw_pill(surface, fonts, 184, y_opt, "+15m", SKY_SOFT, NAVY)
            self._hitboxes.append((r_sub, "mins", -15))
            self._hitboxes.append((r_add, "mins", 15))
            _ = r_val
        elif self.kind == "alarm":
            hhmm = f"{self.alarm_hour:02d}:{self.alarm_min:02d}"
            r_hm = draw_pill(surface, fonts, 28, y_opt, "-1h", PEACH_SOFT, NAVY)
            r_hp = draw_pill(surface, fonts, 70, y_opt, "+1h", PEACH_SOFT, NAVY)
            draw_pill(surface, fonts, 118, y_opt, hhmm, YELLOW_SOFT, NAVY)
            r_mm = draw_pill(surface, fonts, 178, y_opt, "-5m", SKY_SOFT, NAVY)
            r_mp = draw_pill(surface, fonts, 224, y_opt, "+5m", SKY_SOFT, NAVY)
            self._hitboxes.append((r_hm, "hour", -1))
            self._hitboxes.append((r_hp, "hour", 1))
            self._hitboxes.append((r_mm, "min", -5))
            self._hitboxes.append((r_mp, "min", 5))

        # Compact touch keyboard
        y_kb = 132
        for row_idx, row in enumerate(KEY_ROWS):
            key_w = 38
            key_h = 46
            gap = 4
            row_w = len(row) * key_w + (len(row) - 1) * gap
            start_x = (LOGICAL_W - row_w) // 2
            if row_idx == 2:
                start_x -= 22
            for col_idx, ch in enumerate(row):
                kx = start_x + col_idx * (key_w + gap)
                kr = pygame.Rect(kx, y_kb + row_idx * (key_h + 6), key_w, key_h)
                draw_soft_card(surface, kr, color=WHITE, radius=10, shadow=False)
                lbl_txt = "SPC" if ch == " " else ch
                lbl = fonts.body_bold.render(lbl_txt, True, NAVY)
                surface.blit(lbl, (kr.centerx - lbl.get_width() // 2, kr.centery - lbl.get_height() // 2))
                self._hitboxes.append((kr, "key", ch.lower()))

            if row_idx == 2:
                bk_rect = pygame.Rect(start_x + len(row) * (key_w + gap), y_kb + row_idx * (key_h + 6), 52, key_h)
                draw_soft_card(surface, bk_rect, color=CORAL_SOFT, radius=10, shadow=False)
                bk_lbl = fonts.caption_bold.render("DEL", True, NAVY)
                surface.blit(bk_lbl, (bk_rect.centerx - bk_lbl.get_width() // 2, bk_rect.centery - bk_lbl.get_height() // 2))
                self._hitboxes.append((bk_rect, "bksp", None))
