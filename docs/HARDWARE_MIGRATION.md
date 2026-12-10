# Hardware Migration Guide (ESP32-CAM & Raspberry Pi 3A+)

The LUMOS backend, Flutter app, and admin dashboard require **zero code changes** when migrating from laptop webcam + laptop Pygame to physical hardware.

## 1. Replacing Laptop Camera Publisher with ESP32-CAM (OV2640)

### Endpoint & Payload Contract
The ESP32-CAM firmware must send JPEG frames to:
- **URL**: `POST http://<LAPTOP_LAN_IP>:8000/api/v1/camera/frame`
- **Format**: `multipart/form-data` (fields: `device_id`, `sequence`, `timestamp`, `frame` as `image/jpeg`), OR raw `Content-Type: image/jpeg` body.
- **Target rate**: ~10 FPS.
- **Recommended resolution**: Test `FRAMESIZE_QVGA` (320×240) first, then `FRAMESIZE_VGA` (640×480) if Wi-Fi latency and bandwidth remain under 100 ms.

### ESP32-CAM Arduino C++ Snippet (HTTP POST)
```cpp
#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_camera.h"

const char* BACKEND_FRAME_URL = "http://192.168.1.100:8000/api/v1/camera/frame";
uint32_t frameSeq = 0;

void sendLatestFrame() {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) return;

  HTTPClient http;
  http.begin(BACKEND_FRAME_URL);
  http.addHeader("Content-Type", "image/jpeg");
  int code = http.POST(fb->buf, fb->len);
  http.end();
  esp_camera_fb_return(fb);
  frameSeq++;
}
```
Note: Keep the ESP32-CAM strictly as a frame sender; do not run inference on the ESP32.

---

## 2. Moving Pygame Display to Raspberry Pi 3A+ (512 MB RAM)

### Display Target
- Target resolution: **480 × 320 (3:2 landscape)** matching the Waveshare 3.5-inch non-touch LCD.
- Confirm exact Waveshare model/driver/SPI overlay (`/boot/config.txt`) on physical hardware before deployment.
- Use `LUMOS_DISPLAY_ROTATION` (`0`, `90`, `180`, `270`) and `LUMOS_DISPLAY_SCALE` if physical orientation differs.

### Installation on Raspberry Pi OS
```bash
sudo apt-get update && sudo apt-get install -y python3-pygame python3-pil python3-requests
pip3 install websockets python-dotenv
```

### Booting Directly to Fullscreen via `systemd`
Create `/etc/systemd/system/lumos-display.service`:
```ini
[Unit]
Description=LUMOS Pygame Display Client
After=network-online.target graphical.target
Wants=network-online.target

[Service]
User=pi
WorkingDirectory=/home/pi/LUMOS/pygame_app
Environment=DISPLAY=:0
Environment=LUMOS_BACKEND_URL=http://<LAPTOP_LAN_IP>:8000
Environment=LUMOS_WS_URL=ws://<LAPTOP_LAN_IP>:8000/ws/display
Environment=LUMOS_DISPLAY_FULLSCREEN=true
ExecStart=/usr/bin/python3 -m lumos.main
Restart=always
RestartSec=3

[Install]
WantedBy=graphical.target
```
Enable on boot:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now lumos-display.service
```
