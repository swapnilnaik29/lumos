# Convenience script to start Backend, Admin HTTP server, and Pygame display on Windows
$root = Split-Path -Parent $PSScriptRoot

Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; uvicorn app.main:app --host 0.0.0.0 --port 8000"
Start-Sleep -Seconds 2
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\admin_frontend'; python -m http.server 8080 --bind 0.0.0.0"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\pygame_app'; `$env:LUMOS_BACKEND_URL='http://127.0.0.1:8000'; python -m lumos.main --windowed"

Write-Host "Started Backend (HTTP/WS :8000, Camera TCP :8002, Camera UDP :8001), Admin (:8080), and Pygame Display."
Write-Host "Run 'cd laptop_camera; python camera_publisher.py' to stream webcam frames."
