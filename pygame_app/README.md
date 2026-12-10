# LUMOS Pygame Display Client

Portable display client targeting **480 × 320 (3:2 landscape)** proportions (Waveshare 3.5-inch LCD on Raspberry Pi 3A+ with 512 MB RAM).

## Architecture Rules
- **No direct webcam access**
- **No local AI inference**
- **No authoritative business logic**
- All network I/O (WebSocket, REST snapshot recovery, heartbeats) runs on background threads so the render loop stays responsive.

## Running on Laptop (Testing)

```bash
cd pygame_app
pip install -r requirements.txt
python -m lumos.main --windowed
```

Use `LEFT`/`RIGHT`/`UP`/`DOWN` arrow keys as desktop fallback for camera swipe gestures, and `ESC` to exit.
Omit `--windowed` (or set `LUMOS_DISPLAY_FULLSCREEN=true`) for fullscreen mode.

## Environment Variables
- `LUMOS_BACKEND_URL` (default `http://127.0.0.1:8000`)
- `LUMOS_WS_URL` (default `ws://127.0.0.1:8000/ws/display`)
- `LUMOS_DEVICE_ID` (default `lumos-display-01`)
- `LUMOS_DISPLAY_WIDTH` / `LUMOS_DISPLAY_HEIGHT` (default `480` × `320`)
- `LUMOS_DISPLAY_SCALE` (default `1.0`)
- `LUMOS_DISPLAY_ROTATION` (`0`, `90`, `180`, `270`)
- `LUMOS_DISPLAY_FULLSCREEN` (`true` | `false`)
- `LUMOS_DISPLAY_FPS` (default `30`)
