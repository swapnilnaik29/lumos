@echo off
echo Adding Windows Firewall inbound rules for LUMOS (TCP 8000 Backend, TCP 8080 Admin)...

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

netsh advfirewall firewall delete rule name="LUMOS Backend (TCP 8000)" >nul 2>&1
netsh advfirewall firewall add rule name="LUMOS Backend (TCP 8000)" dir=in action=allow protocol=TCP localport=8000 profile=any

netsh advfirewall firewall delete rule name="LUMOS Admin (TCP 8080)" >nul 2>&1
netsh advfirewall firewall add rule name="LUMOS Admin (TCP 8080)" dir=in action=allow protocol=TCP localport=8080 profile=any

echo.
echo Done! Ports 8000 and 8080 are now open for LAN access.
pause
