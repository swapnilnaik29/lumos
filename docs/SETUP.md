# LUMOS Setup & Run Guide

## 1. Backend (FastAPI + SQLite + MediaPipe)
```bash
cd backend
cp .env.example .env   # On Windows PowerShell: Copy-Item .env.example .env
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Verify health locally: `http://127.0.0.1:8000/api/health`

### LAN Access & Windows Firewall
`uvicorn` binds to `0.0.0.0:8000`, so the backend is reachable from phones, ESP32-CAM, and Raspberry Pi on the same Wi-Fi/LAN at `http://<YOUR_LAPTOP_LAN_IP>:8000`.

If Windows Defender Firewall blocks incoming LAN connections on port `8000` or `8080`, run [scripts/allow_lan_firewall.bat](file:///e:/College/SEM%205/lumos_v2/scripts/allow_lan_firewall.bat) once (accepts the UAC prompt to open TCP ports `8000` and `8080`).

## 2. Laptop Camera Publisher (Temporary Webcam Source)
```bash
cd laptop_camera
pip install -r requirements.txt
python camera_publisher.py
```
Optional env vars: `LUMOS_BACKEND_URL`, `LUMOS_CAMERA_INDEX`, `LUMOS_CAMERA_FPS=10`.

## 3. Pygame Display Client (480 × 320 Target)
```bash
cd pygame_app
pip install -r requirements.txt
python -m lumos.main --windowed
```
Omit `--windowed` for fullscreen mode. Use arrow keys (`LEFT`/`RIGHT`/`UP`/`DOWN`) as keyboard fallback for camera swipes.

## 4. Flutter Mobile App (`app/`)
```bash
cd app
flutter pub get
flutter run --dart-define=LUMOS_BACKEND_URL=http://<YOUR_LAPTOP_LAN_IP>:8000
```
For Android emulator, the default `http://10.0.2.2:8000` works automatically.

## 5. Admin Web Frontend (`admin_frontend/`)
```bash
cd admin_frontend
python -m http.server 8080
```
Open `http://127.0.0.1:8080`.
