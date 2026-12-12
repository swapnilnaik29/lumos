"""Authoritative LUMOS MCP tool implementations backed by real DB & services.

Every tool in this module calls the actual SQLAlchemy repositories,
SessionFocusEngine, analytics service, and WebSocket synchronization manager.
No mock data or duplicated business logic.
"""

from __future__ import annotations

import asyncio
import calendar
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app.core.config import get_settings
from app.database.repositories import repositories as repo
from app.database.session import SessionLocal
from app.models.models import Alarm, AttentionEvent, PostureEvent, Reminder, StudySession, Task
from app.services.analytics.service import compute_analytics_summary
from app.services.desk_timer import desk_timer_service
from app.services.display_state import build_display_state_snapshot
from app.services.sessions.engine import session_engine
from app.services.synchronization.ws_manager import ws_manager

logger = logging.getLogger("lumos.mcp.tools")

VALID_THEMES = {"pastel", "winter", "sunset", "forest", "racetrack", "hogwarts"}

VALID_NAV_PAGES = {
    "home",
    "alarms",
    "reminders",
    "todos",
    "analytics",
    "posture",
    "study_session",
    "pomodoro",
}


_background_tasks: set[asyncio.Task[Any]] = set()


async def cancel_background_tasks() -> None:
    """Cancel any pending background UI tasks cleanly during application shutdown."""
    tasks = list(_background_tasks)
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    _background_tasks.clear()


def _normalize_hhmm(value: str) -> str | None:
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hh, mm = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return f"{hh:02d}:{mm:02d}"


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        # Treat naive timestamps as local time before converting to UTC
        local_tz = datetime.now().astimezone().tzinfo
        dt = dt.replace(tzinfo=local_tz)
    return dt.astimezone(timezone.utc)


async def _broadcast_snapshot(event_type: str, extra_payload: dict[str, Any] | None = None) -> None:
    with SessionLocal() as db:
        snapshot = build_display_state_snapshot(db)
    payload = dict(snapshot) if isinstance(snapshot, dict) else snapshot.model_dump(mode="json")
    if extra_payload:
        payload.update(extra_payload)
    await ws_manager.broadcast(event_type, payload, channels=["display", "app"])


# ---------------------------------------------------------------------------
# Alarms
# ---------------------------------------------------------------------------


async def create_alarm(
    label: str,
    time_hhmm: str,
    repeat_days: str = "",
) -> dict[str, Any]:
    """Create a new alarm in LUMOS (time_hhmm in 24h HH:MM format, e.g. '07:00')."""
    norm_time = _normalize_hhmm(time_hhmm)
    if norm_time is None:
        return {"error": "time_hhmm must be valid 24-hour HH:MM (00:00 to 23:59)."}
    with SessionLocal() as db:
        alarm = Alarm(
            label=label.strip() or "Alarm",
            time_hhmm=norm_time,
            repeat_days=repeat_days.strip(),
            enabled=True,
        )
        db.add(alarm)
        db.commit()
        db.refresh(alarm)
        result = {
            "id": alarm.id,
            "label": alarm.label,
            "time_hhmm": alarm.time_hhmm,
            "repeat_days": alarm.repeat_days,
            "enabled": alarm.enabled,
        }
    await _broadcast_snapshot("alarms_updated")
    return {"status": "created", "alarm": result}


async def get_alarms() -> dict[str, Any]:
    """Return all configured alarms."""
    with SessionLocal() as db:
        alarms = repo.list_alarms(db)
        return {
            "count": len(alarms),
            "alarms": [
                {
                    "id": a.id,
                    "label": a.label,
                    "time_hhmm": a.time_hhmm,
                    "repeat_days": a.repeat_days,
                    "enabled": a.enabled,
                }
                for a in alarms
            ],
        }


async def update_alarm(
    alarm_id: int,
    label: str | None = None,
    time_hhmm: str | None = None,
    repeat_days: str | None = None,
    enabled: bool | None = None,
) -> dict[str, Any]:
    """Update an existing alarm by ID."""
    with SessionLocal() as db:
        alarm = db.get(Alarm, alarm_id)
        if alarm is None:
            return {"error": f"Alarm id={alarm_id} not found."}
        if label is not None:
            alarm.label = label.strip()
        if time_hhmm is not None:
            norm_time = _normalize_hhmm(time_hhmm)
            if norm_time is None:
                return {"error": "time_hhmm must be valid 24-hour HH:MM (00:00 to 23:59)."}
            alarm.time_hhmm = norm_time
        if repeat_days is not None:
            alarm.repeat_days = repeat_days.strip()
        if enabled is not None:
            alarm.enabled = bool(enabled)
        db.commit()
        db.refresh(alarm)
        result = {
            "id": alarm.id,
            "label": alarm.label,
            "time_hhmm": alarm.time_hhmm,
            "repeat_days": alarm.repeat_days,
            "enabled": alarm.enabled,
        }
    await _broadcast_snapshot("alarms_updated")
    return {"status": "updated", "alarm": result}


async def delete_alarm(alarm_id: int) -> dict[str, Any]:
    """Delete an alarm by ID."""
    with SessionLocal() as db:
        alarm = db.get(Alarm, alarm_id)
        if alarm is None:
            return {"error": f"Alarm id={alarm_id} not found."}
        label = alarm.label
        time_hhmm = alarm.time_hhmm
        db.delete(alarm)
        db.commit()
    await _broadcast_snapshot("alarms_updated")
    return {"status": "deleted", "alarm_id": alarm_id, "label": label, "time_hhmm": time_hhmm}


# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------


async def create_reminder(
    title: str,
    remind_at_iso: str | None = None,
    minutes_from_now: int | None = None,
    time_hhmm: str | None = None,
    day_offset: int = 0,
) -> dict[str, Any]:
    """Create a reminder using minutes_from_now, local time_hhmm (+ day_offset), or remind_at_iso."""
    if minutes_from_now is not None:
        remind_dt = datetime.now(timezone.utc) + timedelta(minutes=max(1, int(minutes_from_now)))
    elif time_hhmm:
        norm_time = _normalize_hhmm(time_hhmm)
        if norm_time is None:
            return {"error": "time_hhmm must be valid 24-hour HH:MM (00:00 to 23:59)."}
        hh, mm = (int(p) for p in norm_time.split(":"))
        now_local = datetime.now().astimezone()
        target_local = (now_local + timedelta(days=int(day_offset))).replace(
            hour=hh, minute=mm, second=0, microsecond=0
        )
        if day_offset == 0 and target_local <= now_local:
            target_local = target_local + timedelta(days=1)
        remind_dt = target_local.astimezone(timezone.utc)
    elif remind_at_iso:
        remind_dt = _parse_iso_dt(remind_at_iso)
    else:
        return {"error": "Provide minutes_from_now, time_hhmm, or remind_at_iso."}

    if remind_dt is None:
        return {"error": "Invalid reminder timestamp."}

    with SessionLocal() as db:
        reminder = Reminder(
            title=title.strip(),
            remind_at=remind_dt,
            completed=False,
        )
        db.add(reminder)
        db.commit()
        db.refresh(reminder)
        result = {
            "id": reminder.id,
            "title": reminder.title,
            "remind_at": reminder.remind_at.isoformat(),
            "completed": reminder.completed,
        }
    await _broadcast_snapshot("reminders_updated")
    return {"status": "created", "reminder": result}


async def get_reminders(include_completed: bool = False) -> dict[str, Any]:
    """List reminders from the database."""
    with SessionLocal() as db:
        reminders = repo.list_reminders(db)
        if not include_completed:
            reminders = [r for r in reminders if not r.completed]
        return {
            "count": len(reminders),
            "reminders": [
                {
                    "id": r.id,
                    "title": r.title,
                    "remind_at": r.remind_at.isoformat(),
                    "completed": r.completed,
                }
                for r in reminders
            ],
        }


async def update_reminder(
    reminder_id: int,
    title: str | None = None,
    remind_at_iso: str | None = None,
    completed: bool | None = None,
) -> dict[str, Any]:
    """Update an existing reminder."""
    with SessionLocal() as db:
        reminder = db.get(Reminder, reminder_id)
        if reminder is None:
            return {"error": f"Reminder id={reminder_id} not found."}
        if title is not None:
            reminder.title = title.strip()
        if remind_at_iso is not None:
            parsed = _parse_iso_dt(remind_at_iso)
            if parsed is None:
                return {"error": "Invalid remind_at_iso format."}
            reminder.remind_at = parsed
        if completed is not None:
            reminder.completed = bool(completed)
        db.commit()
        db.refresh(reminder)
        result = {
            "id": reminder.id,
            "title": reminder.title,
            "remind_at": reminder.remind_at.isoformat(),
            "completed": reminder.completed,
        }
    await _broadcast_snapshot("reminders_updated")
    return {"status": "updated", "reminder": result}


async def delete_reminder(reminder_id: int) -> dict[str, Any]:
    """Delete a reminder by ID."""
    with SessionLocal() as db:
        reminder = db.get(Reminder, reminder_id)
        if reminder is None:
            return {"error": f"Reminder id={reminder_id} not found."}
        title = reminder.title
        db.delete(reminder)
        db.commit()
    await _broadcast_snapshot("reminders_updated")
    return {"status": "deleted", "reminder_id": reminder_id, "title": title}


# ---------------------------------------------------------------------------
# To-do list
# ---------------------------------------------------------------------------


async def add_todo(
    title: str,
    priority: str = "medium",
    description: str | None = None,
    due_at_iso: str | None = None,
) -> dict[str, Any]:
    """Add a task to the to-do list. Priority: low, medium, or high."""
    prio = priority.lower().strip()
    if prio not in {"low", "medium", "high"}:
        prio = "medium"
    parsed_due: datetime | None = None
    if due_at_iso is not None:
        parsed_due = _parse_iso_dt(due_at_iso)
        if parsed_due is None:
            return {"error": "Invalid due_at_iso format."}
    with SessionLocal() as db:
        task = Task(
            title=title.strip(),
            description=description.strip() if description else None,
            priority=prio,
            due_at=parsed_due,
            completed=False,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        result = {
            "id": task.id,
            "title": task.title,
            "priority": task.priority,
            "completed": task.completed,
            "due_at": task.due_at.isoformat() if task.due_at else None,
        }
    await _broadcast_snapshot("tasks_updated")
    return {"status": "created", "todo": result}


async def get_todos(include_completed: bool = False) -> dict[str, Any]:
    """Get active tasks on the to-do list (completed tasks are deleted)."""
    with SessionLocal() as db:
        tasks = repo.list_tasks(db)
        if not include_completed:
            tasks = [t for t in tasks if not t.completed]
        return {
            "count": len(tasks),
            "todos": [
                {
                    "id": t.id,
                    "title": t.title,
                    "priority": t.priority,
                    "completed": t.completed,
                    "due_at": t.due_at.isoformat() if t.due_at else None,
                }
                for t in tasks
            ],
        }


async def remove_todo(todo_id: int) -> dict[str, Any]:
    """Remove a task from the to-do list by ID."""
    with SessionLocal() as db:
        task = db.get(Task, todo_id)
        if task is None:
            return {"error": f"Todo id={todo_id} not found."}
        title = task.title
        db.delete(task)
        db.commit()
    await _broadcast_snapshot("tasks_updated")
    return {"status": "deleted", "todo_id": todo_id, "title": title}


async def _return_home_after_strike_anim() -> None:
    """Wait 3 seconds for Pygame strike-through animation, then return to Home."""
    try:
        await asyncio.sleep(3.0)
        await ws_manager.broadcast(
            "ui_navigate",
            {"page": "home", "action": "open"},
            channels=["display", "app"],
        )
    except asyncio.CancelledError:
        return
    except Exception as exc:
        logger.debug("Post-strike home navigation failed: %s", exc)


async def trigger_todo_complete_animation_and_delete(todo_id: int, title: str) -> None:
    """Switch display to To-Do page, play 3s strike animation, and return Home."""
    await ws_manager.broadcast(
        "ui_navigate",
        {"page": "todos", "action": "open"},
        channels=["display", "app"],
    )
    await ws_manager.broadcast(
        "todo_completed_anim",
        {"todo_id": todo_id, "title": title, "duration_seconds": 3.0},
        channels=["display", "app"],
    )
    task = asyncio.create_task(_return_home_after_strike_anim())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def mark_todo_complete(todo_id: int, completed: bool = True) -> dict[str, Any]:
    """Mark a task as completed: deletes it immediately, plays 3s strike animation, returns Home."""
    with SessionLocal() as db:
        task = db.get(Task, todo_id)
        if task is None:
            return {"error": f"Todo id={todo_id} not found."}
        title = task.title
        if completed:
            db.delete(task)
            db.commit()
            result = {"id": todo_id, "title": title, "completed": True, "deleted": True}
        else:
            task.completed = False
            db.commit()
            db.refresh(task)
            result = {"id": task.id, "title": task.title, "completed": False}
    await _broadcast_snapshot("tasks_updated")
    if completed:
        await trigger_todo_complete_animation_and_delete(todo_id, title)
    return {"status": "completed_and_deleted" if completed else "updated", "todo": result}


async def update_todo(
    todo_id: int,
    title: str | None = None,
    priority: str | None = None,
    description: str | None = None,
    completed: bool | None = None,
    due_at_iso: str | None = None,
) -> dict[str, Any]:
    """Update fields on an existing to-do task (completing deletes it after 3s animation)."""
    completed_title: str | None = None
    with SessionLocal() as db:
        task = db.get(Task, todo_id)
        if task is None:
            return {"error": f"Todo id={todo_id} not found."}
        if completed is True:
            completed_title = title.strip() if title is not None else task.title
            db.delete(task)
            db.commit()
        else:
            if title is not None:
                task.title = title.strip()
            if priority is not None and priority.lower().strip() in {"low", "medium", "high"}:
                task.priority = priority.lower().strip()
            if description is not None:
                task.description = description.strip()
            if completed is not None:
                task.completed = bool(completed)
            if due_at_iso is not None:
                parsed_due = _parse_iso_dt(due_at_iso)
                if parsed_due is None:
                    return {"error": "Invalid due_at_iso format."}
                task.due_at = parsed_due
            db.commit()
            db.refresh(task)
            result = {
                "id": task.id,
                "title": task.title,
                "priority": task.priority,
                "completed": task.completed,
                "due_at": task.due_at.isoformat() if task.due_at else None,
            }
    if completed_title is not None:
        await _broadcast_snapshot("tasks_updated")
        await trigger_todo_complete_animation_and_delete(todo_id, completed_title)
        return {
            "status": "completed_and_deleted",
            "todo": {"id": todo_id, "title": completed_title, "completed": True, "deleted": True},
        }
    await _broadcast_snapshot("tasks_updated")
    return {"status": "updated", "todo": result}


# ---------------------------------------------------------------------------
# Study sessions
# ---------------------------------------------------------------------------


async def start_study_session(
    session_type: str = "simple",
    study_minutes: int | None = None,
    short_break_minutes: int | None = None,
    long_break_minutes: int | None = None,
) -> dict[str, Any]:
    """Start a Simple or Pomodoro study session."""
    stype = "pomodoro" if session_type == "pomodoro" else "simple"
    with SessionLocal() as db:
        try:
            session = session_engine.start_session(
                db,
                session_type=stype,
                study_minutes=study_minutes,
                short_break_minutes=short_break_minutes,
                long_break_minutes=long_break_minutes,
            )
            state = session_engine.get_current_state(db)
            result = {
                "session_id": session.id,
                "session_type": session.session_type,
                "mode": state["mode"],
                "current_phase": state["current_phase"],
                "phase_remaining_seconds": state["phase_remaining_seconds"],
            }
        except ValueError as exc:
            return {"error": str(exc)}
    await _broadcast_snapshot("session_started")
    return {"status": "started", "session": result}


async def stop_study_session() -> dict[str, Any]:
    """Stop the active study session and return to Normal mode."""
    with SessionLocal() as db:
        session = session_engine.stop_session(db)
        if session is None:
            return {"status": "no_active_session"}
        result = {
            "session_id": session.id,
            "session_type": session.session_type,
            "elapsed_seconds": round(session.elapsed_seconds, 1),
            "focused_seconds": round(session.focused_seconds, 1),
            "break_seconds": round(session.break_seconds, 1),
        }
    await _broadcast_snapshot("session_stopped")
    return {"status": "stopped", "session": result}


async def get_current_study_session() -> dict[str, Any]:
    """Get the current active study/break session status and pause reason."""
    with SessionLocal() as db:
        state = session_engine.get_current_state(db)
        s = state["active_session"]
        return {
            "mode": state["mode"],
            "active": s is not None,
            "session": (
                {
                    "id": s.id,
                    "session_type": s.session_type,
                    "elapsed_seconds": round(s.elapsed_seconds, 1),
                    "focused_seconds": round(s.focused_seconds, 1),
                    "break_seconds": round(s.break_seconds, 1),
                    "completed_cycles": s.completed_cycles,
                }
                if s is not None
                else None
            ),
            "current_phase": state["current_phase"],
            "phase_elapsed_seconds": state["phase_elapsed_seconds"],
            "phase_remaining_seconds": state["phase_remaining_seconds"],
            "focus_active": state["focus_active"],
            "pause_reason": state["pause_reason"],
        }


async def get_study_analytics(days: int = 7) -> dict[str, Any]:
    """Return actual stored study analytics (today and overall/window)."""
    with SessionLocal() as db:
        summary = compute_analytics_summary(db)
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))
        sessions = (
            db.query(StudySession)
            .filter(StudySession.started_at >= cutoff)
            .order_by(StudySession.started_at.desc())
            .all()
        )
        window_focused = sum(s.focused_seconds for s in sessions)
        window_elapsed = sum(s.elapsed_seconds for s in sessions)
        return {
            "today_focused_seconds": summary.get("today_focused_seconds", 0.0),
            "today_sessions": summary.get("today_sessions", 0),
            "total_sessions": summary.get("total_sessions", 0),
            "total_focused_seconds": summary.get("total_focused_seconds", 0.0),
            "total_elapsed_study_seconds": summary.get("total_elapsed_study_seconds", 0.0),
            "total_break_seconds": summary.get("total_break_seconds", 0.0),
            "normal_presence_seconds": summary.get("normal_presence_seconds", 0.0),
            "window_days": days,
            "window_sessions": len(sessions),
            "window_focused_seconds": round(window_focused, 1),
            "window_elapsed_seconds": round(window_elapsed, 1),
        }


# ---------------------------------------------------------------------------
# Pomodoro
# ---------------------------------------------------------------------------


async def start_pomodoro(
    study_minutes: int | None = None,
    short_break_minutes: int | None = None,
    long_break_minutes: int | None = None,
    cycles_before_long_break: int | None = None,
) -> dict[str, Any]:
    """Start a Pomodoro session using existing app/backend defaults unless overridden."""
    settings = get_settings()
    with SessionLocal() as db:
        try:
            session = session_engine.start_session(
                db,
                session_type="pomodoro",
                study_minutes=study_minutes or settings.pomodoro_study_minutes,
                short_break_minutes=short_break_minutes or settings.pomodoro_short_break_minutes,
                long_break_minutes=long_break_minutes or settings.pomodoro_long_break_minutes,
                cycles_before_long_break=(
                    cycles_before_long_break or settings.pomodoro_cycles_before_long_break
                ),
            )
            state = session_engine.get_current_state(db)
            result = {
                "session_id": session.id,
                "study_minutes": session.pomodoro_study_minutes,
                "short_break_minutes": session.pomodoro_short_break_minutes,
                "long_break_minutes": session.pomodoro_long_break_minutes,
                "current_phase": state["current_phase"],
                "phase_remaining_seconds": state["phase_remaining_seconds"],
            }
        except ValueError as exc:
            return {"error": str(exc)}
    await _broadcast_snapshot("session_started")
    return {"status": "started", "pomodoro": result}


async def pause_pomodoro() -> dict[str, Any]:
    """Pause the active Pomodoro/study session."""
    with SessionLocal() as db:
        session = session_engine.pause_session(db)
        if session is None:
            return {"status": "no_active_session"}
        state = session_engine.get_current_state(db)
    await _broadcast_snapshot("session_paused")
    return {
        "status": "paused",
        "session_id": session.id,
        "phase": state["current_phase"],
        "phase_remaining_seconds": state["phase_remaining_seconds"],
    }


async def resume_pomodoro() -> dict[str, Any]:
    """Resume a paused Pomodoro/study session."""
    with SessionLocal() as db:
        session = session_engine.resume_session(db)
        if session is None:
            return {"status": "no_active_session"}
        state = session_engine.get_current_state(db)
    await _broadcast_snapshot("session_resumed")
    return {
        "status": "resumed",
        "session_id": session.id,
        "phase": state["current_phase"],
        "phase_remaining_seconds": state["phase_remaining_seconds"],
    }


async def stop_pomodoro() -> dict[str, Any]:
    """Stop the active Pomodoro session."""
    return await stop_study_session()


async def get_pomodoro_status() -> dict[str, Any]:
    """Get current Pomodoro timer phase, remaining seconds, and cycles."""
    with SessionLocal() as db:
        state = session_engine.get_current_state(db)
        s = state["active_session"]
        if s is None or s.session_type != "pomodoro":
            return {"active": False, "mode": state["mode"]}
        return {
            "active": True,
            "mode": state["mode"],
            "current_phase": state["current_phase"],
            "phase_elapsed_seconds": state["phase_elapsed_seconds"],
            "phase_remaining_seconds": state["phase_remaining_seconds"],
            "completed_cycles": s.completed_cycles,
            "pause_reason": state["pause_reason"],
            "focus_active": state["focus_active"],
        }


# ---------------------------------------------------------------------------
# Posture & Attention Analytics
# ---------------------------------------------------------------------------


async def get_current_posture_status() -> dict[str, Any]:
    """Get live posture & camera observation status without fabricating data."""
    with SessionLocal() as db:
        effective = session_engine.get_effective_posture_enabled(db)
        stale_sec = get_settings().camera_stale_seconds
        updated_at = session_engine.latest_vision_updated_at
        camera_active = False
        if updated_at is not None:
            age = (datetime.now(timezone.utc) - updated_at).total_seconds()
            camera_active = age <= stale_sec
        return {
            "camera_active": camera_active,
            "posture_monitoring_enabled": effective,
            "person_present": session_engine.latest_presence if camera_active else False,
            "posture_state": session_engine.latest_posture_state if camera_active else "unknown",
            "posture_reason": (
                session_engine.latest_posture_reason if camera_active else "camera_inactive"
            ),
            "attention_state": session_engine.latest_attention_state if camera_active else "unknown",
        }


async def get_posture_analytics(days: int = 1) -> dict[str, Any]:
    """Get stored posture analytics for the requested window (default: today/1 day)."""
    with SessionLocal() as db:
        summary = compute_analytics_summary(db)
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))
        events = db.query(PostureEvent).filter(PostureEvent.started_at >= cutoff).all()
        correct_sec = sum(e.duration_seconds for e in events if e.state == "correct")
        incorrect_sec = sum(e.duration_seconds for e in events if e.state == "incorrect")
        unknown_sec = sum(e.duration_seconds for e in events if e.state == "unknown")
        known_total = correct_sec + incorrect_sec
        pct = round((correct_sec / known_total) * 100.0, 1) if known_total > 0 else 0.0
        return {
            "window_days": days,
            "posture_correct_percent": pct,
            "correct_seconds": round(correct_sec, 1),
            "incorrect_seconds": round(incorrect_sec, 1),
            "unknown_seconds": round(unknown_sec, 1),
            "overall_posture_percent": summary.get("posture_percent", 0.0),
            "overall_incorrect_seconds": summary.get("incorrect_posture_seconds", 0.0),
            "has_tracked_data": known_total > 0,
        }


async def get_posture_history(limit: int = 20) -> dict[str, Any]:
    """Get recent recorded posture events."""
    with SessionLocal() as db:
        events = (
            db.query(PostureEvent)
            .order_by(PostureEvent.started_at.desc())
            .limit(max(1, min(int(limit), 50)))
            .all()
        )
        return {
            "count": len(events),
            "events": [
                {
                    "state": e.state,
                    "reason": e.reason,
                    "duration_seconds": round(e.duration_seconds, 1),
                    "started_at": e.started_at.isoformat(),
                }
                for e in events
            ],
        }


async def get_attention_analytics(days: int = 1) -> dict[str, Any]:
    """Get stored attention analytics from study sessions."""
    with SessionLocal() as db:
        summary = compute_analytics_summary(db)
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))
        events = db.query(AttentionEvent).filter(AttentionEvent.started_at >= cutoff).all()
        att_sec = sum(e.duration_seconds for e in events if e.state == "attentive")
        inatt_sec = sum(e.duration_seconds for e in events if e.state == "inattentive")
        known = att_sec + inatt_sec
        pct = round((att_sec / known) * 100.0, 1) if known > 0 else 0.0
        return {
            "window_days": days,
            "attention_percent": pct,
            "attentive_seconds": round(att_sec, 1),
            "inattentive_seconds": round(inatt_sec, 1),
            "overall_attention_percent": summary.get("attention_percent", 0.0),
            "has_tracked_data": known > 0,
        }


# ---------------------------------------------------------------------------
# Raspberry Pi UI Navigation
# ---------------------------------------------------------------------------


async def navigate_ui(page: str, action: str = "open") -> dict[str, Any]:
    """Navigate the Raspberry Pi Pygame UI to a specific page or perform back/close.

    Pages: home, alarms, reminders, todos, analytics, posture, study_session, pomodoro.
    Actions: open, back, close.
    """
    norm_page = page.lower().strip()
    norm_action = action.lower().strip()
    if norm_page not in VALID_NAV_PAGES:
        norm_page = "home"
    if norm_action not in {"open", "back", "close"}:
        norm_action = "open"
    if norm_action in {"back", "close"}:
        norm_page = "home"

    await ws_manager.broadcast(
        "ui_navigate",
        {"page": norm_page, "action": norm_action},
        channels=["display", "app"],
    )
    return {"status": "navigated", "page": norm_page, "action": norm_action}


async def change_ui_theme(theme: str) -> dict[str, Any]:
    """Change the active LUMOS UI theme across Raspberry Pi and mobile app.

    Supported themes: pastel, winter, sunset, forest, racetrack, hogwarts.
    """
    norm = theme.lower().strip()
    if norm not in VALID_THEMES:
        return {"error": f"Unsupported theme '{theme}'. Choose from: {', '.join(sorted(VALID_THEMES))}."}
    with SessionLocal() as db:
        profile = repo.get_or_create_profile(db)
        profile.ui_theme = norm
        db.commit()
    await ws_manager.broadcast(
        "theme_updated",
        {"ui_theme": norm},
        channels=["display", "app"],
    )
    await _broadcast_snapshot("state_snapshot")
    return {"status": "updated", "ui_theme": norm}


async def get_weather() -> dict[str, Any]:
    """Return the latest stored weather snapshot."""
    with SessionLocal() as db:
        w = repo.get_latest_weather(db)
        if w is None:
            return {"available": False}
        return {
            "available": True,
            "location_name": w.location_name,
            "temperature_c": w.temperature_c,
            "condition": w.condition,
            "humidity_percent": w.humidity_percent,
            "wind_kph": w.wind_kph,
            "recorded_at": w.recorded_at.isoformat(),
        }


async def get_current_datetime() -> dict[str, Any]:
    """Return current local date, day of week, time, and days remaining in the month."""
    now = datetime.now().astimezone()
    days_in_month = calendar.monthrange(now.year, now.month)[1]
    days_left = days_in_month - now.day
    return {
        "date": now.strftime("%Y-%m-%d"),
        "day_of_week": now.strftime("%A"),
        "month": now.strftime("%B"),
        "year": now.year,
        "day_of_month": now.day,
        "days_in_month": days_in_month,
        "days_left_in_month": days_left,
        "time_24h": now.strftime("%H:%M:%S"),
        "time_12h": now.strftime("%I:%M %p"),
        "timezone": str(now.tzinfo or "local"),
    }


# ---------------------------------------------------------------------------
# Desk Stopwatch & Countdown Timer (Clock Page + Voice)
# ---------------------------------------------------------------------------


async def start_stopwatch() -> dict[str, Any]:
    """Start the stopwatch on the main clock screen."""
    state = desk_timer_service.start_stopwatch()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "running", **state}


async def pause_stopwatch() -> dict[str, Any]:
    """Pause the stopwatch."""
    state = desk_timer_service.pause_stopwatch()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "paused", **state}


async def resume_stopwatch() -> dict[str, Any]:
    """Resume the stopwatch."""
    state = desk_timer_service.resume_stopwatch()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "running", **state}


async def reset_stopwatch() -> dict[str, Any]:
    """Reset/stop the stopwatch."""
    state = desk_timer_service.reset_stopwatch()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "reset", **state}


async def stop_stopwatch() -> dict[str, Any]:
    """Stop and reset the stopwatch."""
    return await reset_stopwatch()


async def start_timer(duration_seconds: int, label: str = "Timer") -> dict[str, Any]:
    """Start a countdown timer on the main clock screen."""
    state = desk_timer_service.start_timer(duration_seconds=duration_seconds, label=label)
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "running", **state}


async def pause_timer() -> dict[str, Any]:
    """Pause the countdown timer."""
    state = desk_timer_service.pause_timer()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "paused", **state}


async def resume_timer() -> dict[str, Any]:
    """Resume the countdown timer."""
    state = desk_timer_service.resume_timer()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "running", **state}


async def cancel_timer() -> dict[str, Any]:
    """Cancel the countdown timer."""
    state = desk_timer_service.cancel_timer()
    await _broadcast_snapshot("desk_timer_updated")
    return {"status": "cancelled", **state}


async def get_timer_stopwatch_status() -> dict[str, Any]:
    """Get current stopwatch and countdown timer state."""
    return desk_timer_service.to_dict()


# ---------------------------------------------------------------------------
# Tool Registry for FastMCP and OpenAI / DeepSeek Function Calling
# ---------------------------------------------------------------------------

TOOL_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "create_alarm": create_alarm,
    "get_alarms": get_alarms,
    "update_alarm": update_alarm,
    "delete_alarm": delete_alarm,
    "create_reminder": create_reminder,
    "get_reminders": get_reminders,
    "update_reminder": update_reminder,
    "delete_reminder": delete_reminder,
    "add_todo": add_todo,
    "get_todos": get_todos,
    "remove_todo": remove_todo,
    "mark_todo_complete": mark_todo_complete,
    "update_todo": update_todo,
    "start_study_session": start_study_session,
    "stop_study_session": stop_study_session,
    "get_current_study_session": get_current_study_session,
    "get_study_analytics": get_study_analytics,
    "start_pomodoro": start_pomodoro,
    "pause_pomodoro": pause_pomodoro,
    "resume_pomodoro": resume_pomodoro,
    "stop_pomodoro": stop_pomodoro,
    "get_pomodoro_status": get_pomodoro_status,
    "get_current_posture_status": get_current_posture_status,
    "get_posture_analytics": get_posture_analytics,
    "get_posture_history": get_posture_history,
    "get_attention_analytics": get_attention_analytics,
    "navigate_ui": navigate_ui,
    "change_ui_theme": change_ui_theme,
    "get_weather": get_weather,
    "get_current_datetime": get_current_datetime,
    "start_stopwatch": start_stopwatch,
    "pause_stopwatch": pause_stopwatch,
    "resume_stopwatch": resume_stopwatch,
    "reset_stopwatch": reset_stopwatch,
    "stop_stopwatch": stop_stopwatch,
    "start_timer": start_timer,
    "pause_timer": pause_timer,
    "resume_timer": resume_timer,
    "cancel_timer": cancel_timer,
    "get_timer_stopwatch_status": get_timer_stopwatch_status,
}


OPENAI_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "create_alarm",
            "description": "Set a new alarm on LUMOS.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Alarm label"},
                    "time_hhmm": {"type": "string", "description": "24-hour time HH:MM, e.g. 07:00"},
                    "repeat_days": {"type": "string", "description": "Optional comma-separated days e.g. Mon,Tue"},
                },
                "required": ["label", "time_hhmm"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_alarms",
            "description": "List all alarms.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_alarm",
            "description": "Update an existing alarm by ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "alarm_id": {"type": "integer"},
                    "label": {"type": "string"},
                    "time_hhmm": {"type": "string"},
                    "repeat_days": {"type": "string"},
                    "enabled": {"type": "boolean"},
                },
                "required": ["alarm_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_alarm",
            "description": "Delete an alarm by ID. Ask confirmation for bulk deletion.",
            "parameters": {
                "type": "object",
                "properties": {"alarm_id": {"type": "integer"}},
                "required": ["alarm_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_reminder",
            "description": "Create a reminder using minutes_from_now, local 24h time_hhmm (+ day_offset: 0=today, 1=tomorrow), or ISO timestamp remind_at_iso.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "remind_at_iso": {"type": "string", "description": "ISO-8601 timestamp with timezone"},
                    "minutes_from_now": {"type": "integer", "description": "Relative minutes from now"},
                    "time_hhmm": {"type": "string", "description": "Local 24-hour time HH:MM, e.g. 08:00 or 20:30"},
                    "day_offset": {"type": "integer", "description": "Days from today (0=today, 1=tomorrow)"},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_reminders",
            "description": "List reminders.",
            "parameters": {
                "type": "object",
                "properties": {"include_completed": {"type": "boolean"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_reminder",
            "description": "Update a reminder by ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reminder_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "remind_at_iso": {"type": "string"},
                    "completed": {"type": "boolean"},
                },
                "required": ["reminder_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_reminder",
            "description": "Delete a reminder by ID.",
            "parameters": {
                "type": "object",
                "properties": {"reminder_id": {"type": "integer"}},
                "required": ["reminder_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_todo",
            "description": "Add a task to the user's to-do list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    "description": {"type": "string"},
                    "due_at_iso": {"type": "string"},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_todos",
            "description": "List tasks on the to-do list.",
            "parameters": {
                "type": "object",
                "properties": {"include_completed": {"type": "boolean"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remove_todo",
            "description": "Remove a to-do task by ID.",
            "parameters": {
                "type": "object",
                "properties": {"todo_id": {"type": "integer"}},
                "required": ["todo_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mark_todo_complete",
            "description": "Mark a to-do task as completed or incomplete.",
            "parameters": {
                "type": "object",
                "properties": {
                    "todo_id": {"type": "integer"},
                    "completed": {"type": "boolean"},
                },
                "required": ["todo_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_todo",
            "description": "Update a to-do task's title, priority, description, completion, or due_at_iso deadline.",
            "parameters": {
                "type": "object",
                "properties": {
                    "todo_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    "description": {"type": "string"},
                    "completed": {"type": "boolean"},
                    "due_at_iso": {"type": "string"},
                },
                "required": ["todo_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_study_session",
            "description": "Start a simple or pomodoro study session.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_type": {"type": "string", "enum": ["simple", "pomodoro"]},
                    "study_minutes": {"type": "integer"},
                    "short_break_minutes": {"type": "integer"},
                    "long_break_minutes": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_study_session",
            "description": "Stop the active study session.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_study_session",
            "description": "Get the current active study session and focus status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_study_analytics",
            "description": "Get stored study time analytics for today and recent days.",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_pomodoro",
            "description": "Start a Pomodoro timer immediately using existing app defaults.",
            "parameters": {
                "type": "object",
                "properties": {
                    "study_minutes": {"type": "integer"},
                    "short_break_minutes": {"type": "integer"},
                    "long_break_minutes": {"type": "integer"},
                    "cycles_before_long_break": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pause_pomodoro",
            "description": "Pause the active Pomodoro session.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resume_pomodoro",
            "description": "Resume a paused Pomodoro session.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_pomodoro",
            "description": "Stop the active Pomodoro session.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pomodoro_status",
            "description": "Get current Pomodoro timer phase and remaining time.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_posture_status",
            "description": "Get live posture and camera status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_posture_analytics",
            "description": "Get stored posture percentage and duration analytics.",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_posture_history",
            "description": "Get recent recorded posture events.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_attention_analytics",
            "description": "Get stored attention analytics from study sessions.",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_ui",
            "description": "Navigate the Raspberry Pi display UI to a page (use 'home' for main page / clock page) or go back/close.",
            "parameters": {
                "type": "object",
                "properties": {
                    "page": {
                        "type": "string",
                        "enum": [
                            "home",
                            "alarms",
                            "reminders",
                            "todos",
                            "analytics",
                            "posture",
                            "study_session",
                            "pomodoro",
                        ],
                    },
                    "action": {"type": "string", "enum": ["open", "back", "close"]},
                },
                "required": ["page"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "change_ui_theme",
            "description": "Change the LUMOS UI theme on both Raspberry Pi and mobile app.",
            "parameters": {
                "type": "object",
                "properties": {
                    "theme": {
                        "type": "string",
                        "enum": ["pastel", "winter", "sunset", "forest", "racetrack", "hogwarts"],
                    },
                },
                "required": ["theme"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get the latest weather snapshot (temperature, condition, location).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_datetime",
            "description": "Get current local date, day of week, time, and days remaining in the month.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_stopwatch",
            "description": "Start the stopwatch on the main clock screen.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pause_stopwatch",
            "description": "Pause the stopwatch.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resume_stopwatch",
            "description": "Resume the stopwatch.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reset_stopwatch",
            "description": "Reset/stop the stopwatch.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_stopwatch",
            "description": "Stop and reset the stopwatch.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_timer",
            "description": "Start a countdown timer in seconds on the main clock screen.",
            "parameters": {
                "type": "object",
                "properties": {
                    "duration_seconds": {"type": "integer"},
                    "label": {"type": "string"},
                },
                "required": ["duration_seconds"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pause_timer",
            "description": "Pause the countdown timer.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resume_timer",
            "description": "Resume the countdown timer.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_timer",
            "description": "Cancel the countdown timer.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_timer_stopwatch_status",
            "description": "Check current stopwatch and countdown timer status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
