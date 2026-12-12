@echo off
setlocal
set "ROOT=%~dp0"

echo Starting LUMOS Backend + Admin (Production / Hardware Mode) from %ROOT%
echo (Laptop camera and laptop Pygame display are NOT launched by this script.)

REM Detect Wi-Fi LAN IPv4 address dynamically (fallback to first non-loopback IPv4)
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "$wifi = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { ($_.InterfaceAlias -like '*Wi-Fi*' -or $_.InterfaceAlias -like '*WLAN*') -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1 -ExpandProperty IPAddress; if ($wifi) { $wifi } else { (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -First 1 -ExpandProperty IPAddress) }"`) do set "LAN_IP=%%I"
if "%LAN_IP%"=="" set "LAN_IP=<YOUR_LAN_IP>"

REM 1. FastAPI Backend (0.0.0.0:8000 - accessible from localhost and LAN)
start "LUMOS Backend" cmd /k "cd /d "%ROOT%backend" && uvicorn app.main:app --host 0.0.0.0 --port 8000"

REM Brief pause so backend binds port 8000 before Admin opens
timeout /t 3 /nobreak > nul

REM 2. Admin Web Frontend (0.0.0.0:8080 - accessible from localhost and LAN)
start "LUMOS Admin" cmd /k "cd /d "%ROOT%admin_frontend" && python -m http.server 8080 --bind 0.0.0.0"

REM Open Admin Dashboard in default browser
start "" "http://127.0.0.1:8080"

echo.
echo LUMOS Backend + Admin launched:
echo   - Backend API (Local): http://127.0.0.1:8000/api/health
echo   - Backend API (LAN):   http://%LAN_IP%:8000/api/health
echo   - Camera HTTP Frame:   http://%LAN_IP%:8000/api/v1/camera/frame
echo   - Camera TCP Stream:   %LAN_IP%:8002 (ESP32-CAM high-speed TCP)
echo   - Camera UDP Stream:   %LAN_IP%:8001 (optional ESP32-CAM UDP)
echo   - Swipe Endpoint:      http://%LAN_IP%:8000/swipe
echo   - Admin (Local):       http://127.0.0.1:8080
echo   - Admin (LAN):         http://%LAN_IP%:8080
echo.
echo Configure ESP32-CAM BACKEND_IP (port 8002) and Raspberry Pi LUMOS_BACKEND_URL (http://%LAN_IP%:8000) to: %LAN_IP%
echo If LAN devices cannot reach ports 8000/8001/8002/8080, run scripts\allow_lan_firewall.bat once.
echo.
endlocal
