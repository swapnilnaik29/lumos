# LUMOS API Documentation

Base URL: `http://<laptop-ip>:8000`

## Health
- `GET /api/health` — Returns service health, SQLite status, verified inference device (`cpu` or `cuda`) with benchmark timings, and camera stream stats.

## Camera Ingestion (Hardware-Independent)
- `POST /api/v1/camera/frame`
  - **Content-Type**: `multipart/form-data` (or raw `image/jpeg` body)
  - **Form fields**:
    - `device_id`: string (e.g. `"laptop-cam-01"` or `"esp32-cam-01"`)
    - `sequence`: integer
    - `timestamp`: float (epoch seconds)
    - `frame`: JPEG file upload
  - **Response**: `{"accepted": true, "device_id": "...", "sequence": 42, "received_at": "...", "dropped_previous": false}`
- `GET /api/v1/camera/stats` — Returns `{connected, fps, total_received, total_dropped}`.

## Devices, QR Pairing & Admin
- `GET /api/device/status?device_id=...` — Device registration, `admin_enabled`, and heartbeat-derived `connected` status.
- `GET /api/devices` — List all devices.
- `GET /api/device/pairing/qr?device_id=...` — Generates/returns `{device_id, pairing_token, qr_payload, qr_image_base64, registered}`.
- `POST /api/device/pair` — Body: `{"device_id": "...", "pairing_token": "...", "user_name": "Swapnil"}`.
- `POST /api/device/reset?device_id=...` — Developer/admin reset to repeat QR pairing.
- `POST /api/device/heartbeat` — Body: `{"device_id": "...", "name": "...", "device_type": "display", "firmware_or_app_version": "...", "hardware_info": "..."}`.
- `PATCH /api/device/{device_id}/admin` — Body: `{"admin_enabled": false}`.

## Profile (2 Settings)
- `GET /api/profile`
- `PUT /api/profile` — Body: `{"name": "Swapnil", "normal_posture_enabled": true}`

## Study Sessions
- `POST /api/sessions/start` — Body: `{"session_type": "simple" | "pomodoro", "pomodoro_study_minutes": 25, "pomodoro_short_break_minutes": 5, "pomodoro_long_break_minutes": 15, "pomodoro_cycles_before_long_break": 4}`
- `POST /api/sessions/stop`
- `GET /api/sessions/current`
- `GET /api/sessions/history?limit=20`

## Analytics
- `GET /api/analytics/summary`

## Tasks, Alarms, Reminders, Weather
- `GET / POST /api/tasks`, `PUT / DELETE /api/tasks/{id}`
- `GET / POST /api/alarms`, `PUT / DELETE /api/alarms/{id}`
- `GET / POST /api/reminders`, `PUT / DELETE /api/reminders/{id}`
- `GET / PUT /api/weather` — Phone uploads `{"location_name": "...", "temperature_c": 26.5, "condition": "Clear"}`.

## Display State & WebSockets
- `GET /api/display/state` — Full authoritative `DisplayStateSnapshot`.
- `WS /ws/display`, `WS /ws/app`, `WS /ws/admin`
  - Every event envelope: `{"event_type": "...", "timestamp": "<UTC ISO>", "state_version": 12, "payload": {...}}`.
  - Clients send `{"action": "request_snapshot"}` on reconnect to receive a fresh `state_snapshot`.
