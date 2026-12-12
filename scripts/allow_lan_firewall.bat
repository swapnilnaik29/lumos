@echo off
echo Adding Windows Firewall inbound rules for LUMOS (TCP 8000 Backend, TCP 8002 Camera Stream, UDP 8001 Camera UDP, TCP 8080 Admin)...

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator privileges...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

netsh advfirewall firewall delete rule name="LUMOS Backend (TCP 8000)" >nul 2>&1
netsh advfirewall firewall add rule name="LUMOS Backend (TCP 8000)" dir=in action=allow protocol=TCP localport=8000 profile=any

netsh advfirewall firewall delete rule name="LUMOS Camera Stream (TCP 8002)" >nul 2>&1
netsh advfirewall firewall add rule name="LUMOS Camera Stream (TCP 8002)" dir=in action=allow protocol=TCP localport=8002 profile=any

netsh advfirewall firewall delete rule name="LUMOS Camera UDP (UDP 8001)" >nul 2>&1
netsh advfirewall firewall add rule name="LUMOS Camera UDP (UDP 8001)" dir=in action=allow protocol=UDP localport=8001 profile=any

netsh advfirewall firewall delete rule name="LUMOS Admin (TCP 8080)" >nul 2>&1
netsh advfirewall firewall add rule name="LUMOS Admin (TCP 8080)" dir=in action=allow protocol=TCP localport=8080 profile=any

echo.
echo Done! Ports TCP 8000, TCP 8002, UDP 8001, and TCP 8080 are now open for LAN access.
pause
