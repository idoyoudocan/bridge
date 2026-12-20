@echo off
rem Techseba Bridge - double-click me.
rem One form, then everything itself: Tailscale, Python, firewall,
rem shortcuts, pairing code. No VNC, no SSH key, no proxy, no forwarder.
rem This does NOT ask to be run as administrator: the bridge belongs in
rem your own signed-in session. Windows may ask permission once for the
rem firewall rule (and Tailscale's own installer may too).
chcp 65001 >nul
title Techseba Bridge - Setup
cd /d "%~dp0"

powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0Install-TechsebaBridge.ps1" %*
set "RESULT=%ERRORLEVEL%"

echo.
if not "%RESULT%"=="0" (
  echo   Setup did not finish. The message above says why.
  echo   Nothing is half-hidden: you can run this again any time.
  echo.
)
echo   Press any key to close this window.
pause >nul
exit /b %RESULT%
