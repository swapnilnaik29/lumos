"""CRUD routes for Tasks, Alarms, Reminders, and Weather upload."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.repositories.repositories import (
    get_latest_weather,
    list_alarms,
    list_reminders,
    list_tasks,
)
from app.database.session import get_db
from app.models.models import Alarm, Reminder, Task, WeatherSnapshot
from app.schemas.schemas import (
    AlarmCreate,
    AlarmOut,
    AlarmUpdate,
    ReminderCreate,
    ReminderOut,
    ReminderUpdate,
    TaskCreate,
    TaskOut,
    TaskUpdate,
    WeatherOut,
    WeatherUploadIn,
)
from app.services.display_state import build_display_state_snapshot
from app.services.synchronization.ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["productivity"])


async def _sync_state(db: Session) -> None:
    snap = build_display_state_snapshot(db)
    await ws_manager.broadcast("state_snapshot", snap, channels=["display", "app"])


# --- Tasks ---
@router.get("/tasks", response_model=list[TaskOut])
def get_tasks(db: Session = Depends(get_db)) -> list[TaskOut]:
    return [TaskOut.model_validate(t) for t in list_tasks(db) if not t.completed]


@router.post("/tasks", response_model=TaskOut, status_code=201)
async def create_task(body: TaskCreate, db: Session = Depends(get_db)) -> TaskOut:
    task = Task(**body.model_dump())
    db.add(task)
    db.commit()
    db.refresh(task)
    await _sync_state(db)
    return TaskOut.model_validate(task)


@router.put("/tasks/{task_id}", response_model=TaskOut)
async def update_task(task_id: int, body: TaskUpdate, db: Session = Depends(get_db)) -> TaskOut:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    was_completed = bool(task.completed)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(task, k, v)
    if not was_completed and bool(task.completed):
        out = TaskOut.model_validate(task)
        db.delete(task)
        db.commit()
        await _sync_state(db)
        from app.mcp.tool_registry import trigger_todo_complete_animation_and_delete

        await trigger_todo_complete_animation_and_delete(out.id, out.title)
        return out
    db.commit()
    db.refresh(task)
    out = TaskOut.model_validate(task)
    await _sync_state(db)
    return out


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: int, db: Session = Depends(get_db)) -> dict:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    db.delete(task)
    db.commit()
    await _sync_state(db)
    return {"deleted": True, "id": task_id}


# --- Alarms ---
@router.get("/alarms", response_model=list[AlarmOut])
def get_alarms(db: Session = Depends(get_db)) -> list[AlarmOut]:
    return [AlarmOut.model_validate(a) for a in list_alarms(db)]


@router.post("/alarms", response_model=AlarmOut, status_code=201)
async def create_alarm(body: AlarmCreate, db: Session = Depends(get_db)) -> AlarmOut:
    alarm = Alarm(**body.model_dump())
    db.add(alarm)
    db.commit()
    db.refresh(alarm)
    await _sync_state(db)
    return AlarmOut.model_validate(alarm)


@router.put("/alarms/{alarm_id}", response_model=AlarmOut)
async def update_alarm(alarm_id: int, body: AlarmUpdate, db: Session = Depends(get_db)) -> AlarmOut:
    alarm = db.get(Alarm, alarm_id)
    if alarm is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(alarm, k, v)
    db.commit()
    db.refresh(alarm)
    await _sync_state(db)
    return AlarmOut.model_validate(alarm)


@router.delete("/alarms/{alarm_id}")
async def delete_alarm(alarm_id: int, db: Session = Depends(get_db)) -> dict:
    alarm = db.get(Alarm, alarm_id)
    if alarm is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    db.delete(alarm)
    db.commit()
    await _sync_state(db)
    return {"deleted": True, "id": alarm_id}


# --- Reminders ---
@router.get("/reminders", response_model=list[ReminderOut])
def get_reminders(db: Session = Depends(get_db)) -> list[ReminderOut]:
    return [ReminderOut.model_validate(r) for r in list_reminders(db)]


@router.post("/reminders", response_model=ReminderOut, status_code=201)
async def create_reminder(body: ReminderCreate, db: Session = Depends(get_db)) -> ReminderOut:
    reminder = Reminder(**body.model_dump())
    db.add(reminder)
    db.commit()
    db.refresh(reminder)
    await _sync_state(db)
    return ReminderOut.model_validate(reminder)


@router.put("/reminders/{reminder_id}", response_model=ReminderOut)
async def update_reminder(
    reminder_id: int, body: ReminderUpdate, db: Session = Depends(get_db)
) -> ReminderOut:
    reminder = db.get(Reminder, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(reminder, k, v)
    db.commit()
    db.refresh(reminder)
    await _sync_state(db)
    return ReminderOut.model_validate(reminder)


@router.delete("/reminders/{reminder_id}")
async def delete_reminder(reminder_id: int, db: Session = Depends(get_db)) -> dict:
    reminder = db.get(Reminder, reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found")
    db.delete(reminder)
    db.commit()
    await _sync_state(db)
    return {"deleted": True, "id": reminder_id}


# --- Weather ---
@router.get("/weather", response_model=WeatherOut | None)
def get_weather(db: Session = Depends(get_db)) -> WeatherOut | None:
    snap = get_latest_weather(db)
    return WeatherOut.model_validate(snap) if snap else None


@router.put("/weather", response_model=WeatherOut)
async def upload_weather(body: WeatherUploadIn, db: Session = Depends(get_db)) -> WeatherOut:
    snap = WeatherSnapshot(**body.model_dump())
    db.add(snap)
    db.commit()
    db.refresh(snap)
    await _sync_state(db)
    return WeatherOut.model_validate(snap)
