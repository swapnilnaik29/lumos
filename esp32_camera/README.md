# LUMOS ESP32-CAM (OV2640) Firmware

Streams JPEG frames from an **AI-Thinker ESP32-CAM (OV2640)** directly to the LUMOS FastAPI backend (`POST /api/v1/camera/frame`) using the same `multipart/form-data` contract as the laptop camera publisher.

## Setup
1. Open [lumos_esp32_cam.ino](lumos_esp32_cam/lumos_esp32_cam.ino) in Arduino IDE (with ESP32 board package installed).
2. Set `WIFI_SSID`, `WIFI_PASSWORD`, and `BACKEND_HOST` (the LAN IP printed when you run `start_all_final.bat`).
3. Select **Board: AI Thinker ESP32-CAM**, flash the sketch, and open Serial Monitor at `115200` baud.
