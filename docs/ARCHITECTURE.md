# LUMOS System Architecture

## Overview
LUMOS is an AI-powered smart desk assistant built around a **single authoritative backend** running on the laptop, with thin, portable peripheral clients:

```text
+-------------------+         HTTP POST JPEG         +-------------------------------+
|  Camera Source    | -----------------------------> |  FastAPI Authoritative Core   |
| (Laptop Webcam -> |    /api/v1/camera/frame        |  - Bounded latest-frame slot  |
|  future ESP32-CAM)|                                |  - MediaPipe Pose + Hands     |
+-------------------+                                |  - Presence/Posture/Attention |
                                                     |  - Session & Focus Gate       |
+-------------------+      REST + WS (/ws/display)   |  - SQLite Persistence         |
|  Pygame Display   | <----------------------------> |  - Device & Pairing Registry  |
| (Laptop -> Pi 3A+)|      Heartbeat + Snapshots     +-------------------------------+
+-------------------+                                       ^                ^
                                                            |                |
                              REST + WS (/ws/app)           |                | REST + WS (/ws/admin)
                                    +-----------------------+                +----------------------+
                                    |                                                               |
                          +-------------------+                                           +-------------------+
                          |   Flutter App     |                                           |  Admin Dashboard  |
                          | (Mobile Control)  |                                           | (HTML / CSS / JS) |
                          +-------------------+                                           +-------------------+
```

## Authoritative Boundaries
1. **Backend (`backend/`)**: Single source of truth for operating mode (`normal`, `study`, `break`), effective posture state, focus gating, Pomodoro transitions, analytics, and device registration.
2. **Camera Source (`laptop_camera/` -> future ESP32-CAM)**: Captures and posts JPEG frames to `POST /api/v1/camera/frame`. No webcam-specific code exists inside backend vision or business logic.
3. **Display Client (`pygame_app/`)**: Pure renderer targeting 480 × 320 (3:2). No webcam access, no local AI inference, no authoritative timers.
4. **Mobile Controller (`app/`)**: Existing Flutter project extended for QR pairing, study start/stop, Pomodoro config, tasks, alarms, reminders, weather upload, analytics, and the strict 2-control Settings screen.
5. **Admin Frontend (`admin_frontend/`)**: Lightweight web UI distinguishing administrative enablement (`admin_enabled`) from observed heartbeat connectivity (`connected`).

## Operating Modes & Focus Gate
- **Normal Mode**: No study timer, attention OFF, posture user-controlled via app or Normal-only gestures, presence tracked separately.
- **Study Mode**: Started only from Flutter. Posture forced ON, attention ON. Focused time accrues **only** when `study_phase_active AND present AND attentive AND posture_correct`. Unknown never counts as positive.
- **Break Mode**: Pomodoro break phase. Posture OFF, attention OFF, break countdown runs, focus paused. Returns to Study mode when break ends.

## Restart Recovery Policy
On backend startup, any `StudySession` left `active` in SQLite is explicitly marked `interrupted_by_restart` and its open segments/intervals are closed. Timers are never silently resumed.
