@echo off
setlocal
set "ROOT=%~dp0"

echo Starting LUMOS components from %ROOT%

REM Detect Wi-Fi LAN IPv4 address dynamically (fallback to first non-loopback IPv4)
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "$wifi = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { ($_.InterfaceAlias -like '*Wi-Fi*' -or $_.InterfaceAlias -like '*WLAN*') -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1 -ExpandProperty IPAddress; if ($wifi) { $wifi } else { (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -First 1 -ExpandProperty IPAddress) }"`) do set "LAN_IP=%%I"
if "%LAN_IP%"=="" set "LAN_IP=<YOUR_LAN_IP>"

REM 1. FastAPI Backend (0.0.0.0:8000 - accessible from localhost and LAN)
start "LUMOS Backend" cmd /k "cd /d "%ROOT%backend" && uvicorn app.main:app --host 0.0.0.0 --port 8000"

REM Brief pause so backend binds port 8000 before clients connect
timeout /t 3 /nobreak > nul

REM 2. Laptop Webcam Publisher
start "LUMOS Camera" cmd /k "cd /d "%ROOT%laptop_camera" && python camera_publisher.py"

REM 3. Pygame Display Client (480x320 windowed)
start "LUMOS Display" cmd /k "cd /d "%ROOT%pygame_app" && python -m lumos.main --windowed"

REM 4. Admin Web Frontend (0.0.0.0:8080 - accessible from localhost and LAN)
start "LUMOS Admin" cmd /k "cd /d "%ROOT%admin_frontend" && python -m http.server 8080 --bind 0.0.0.0"

REM Open Admin Dashboard in default browser
start "" "http://127.0.0.1:8080"

echo.
echo All laptop services launched:
echo   - Backend API (Local): http://127.0.0.1:8000/api/health
echo   - Backend API (LAN):   http://%LAN_IP%:8000/api/health
echo   - Camera TCP Stream:   %LAN_IP%:8002 (and UDP :8001 / HTTP /api/v1/camera/frame)
echo   - Admin (Local):       http://127.0.0.1:8080
echo   - Admin (LAN):         http://%LAN_IP%:8080
echo   - Pygame Display:      480x320 window
echo   - Camera Stream:       Laptop webcam publisher
echo.
echo If LAN devices cannot reach ports 8000/8001/8002/8080, run scripts\allow_lan_firewall.bat once.
echo To launch the Flutter mobile app against LAN:
echo   cd app ^&^& flutter run --dart-define=LUMOS_BACKEND_URL=http://%LAN_IP%:8000
echo.
endlocal
