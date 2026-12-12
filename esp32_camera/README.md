# LUMOS ESP32-CAM (OV2640) Firmware

Streams raw length-prefixed JPEG frames from an **AI-Thinker ESP32-CAM (OV2640)** directly to the LUMOS backend's dedicated high-speed TCP stream server (`TCP <BACKEND_IP>:8002`), keeping HTTP/WebSocket port `8000` free for the Flutter app, Raspberry Pi display, Voice, and MCP traffic.

## Wire Protocol
Each frame is sent over a persistent TCP connection (`TCP_NODELAY` enabled) as:
- `4 bytes`: big-endian `uint32` JPEG payload length
- `N bytes`: raw JPEG image bytes

## Setup
1. Open [lumos_esp32_cam.ino](lumos_esp32_cam/lumos_esp32_cam.ino) in Arduino IDE (with the ESP32 board package installed).
2. Update `WIFI_SSID`, `WIFI_PASSWORD`, and `BACKEND_IP` (your backend PC's LAN IP; `CAMERA_PORT` defaults to `8002`, matching `LUMOS_CAMERA_STREAM_PORT`).
3. Ensure Windows/OS firewall allows inbound **TCP 8002** (run `scripts/allow_lan_firewall.bat` on Windows).
4. Select **Board: AI Thinker ESP32-CAM**, flash the sketch, and open Serial Monitor at `115200` baud.

## Orientation Note
By default the backend rotates `esp32-*` camera feeds 180° before vision inference (`LUMOS_CAMERA_ROTATE_180=esp32`). Keep `CAMERA_ROTATE_180_HW 0` unless you set `LUMOS_CAMERA_ROTATE_180=none` on the backend.
