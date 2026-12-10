# LUMOS — AI-Powered Smart Desk Assistant

Complete MVP implementation of **LUMOS**, following `LUMOS_Concise_Project_Specification.pdf`.

## Project Structure
- `backend/` — Authoritative FastAPI core, SQLite persistence, MediaPipe Pose/Hands vision pipeline, session/focus engine, WebSocket sync, and pytest suite.
- `laptop_camera/` — Temporary OpenCV webcam publisher posting JPEG frames to `POST /api/v1/camera/frame` (~10 FPS, bounded latest-frame slot).
- `pygame_app/` — Portable 480 × 320 (3:2) Pygame display client (no webcam access, no local AI, no authoritative logic).
- `app/` — Extended existing Flutter mobile application (QR pairing, study/Pomodoro control, tasks, alarms, reminders, weather upload, analytics, and strict 2-control Settings).
- `admin_frontend/` — Lightweight HTML/CSS/JS admin dashboard distinguishing `admin_enabled` from heartbeat-derived `connected`.
- `docs/` — Architecture, API documentation, setup, and ESP32-CAM / Raspberry Pi 3A+ migration guides.

## Quick Start
See [docs/SETUP.md](docs/SETUP.md) for step-by-step instructions.
