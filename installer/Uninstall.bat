@echo off
rem Techseba Bridge - remove it from this PC completely.
rem Program files, settings, token hash and log, desktop and Startup
rem shortcuts, the firewall rule, and the keep-awake settings put back.
rem A window first says exactly what will go, and a window at the end
rem lists what did.
rem
rem Tailscale is NOT removed: it is a separate program with your own
rem account. Windows Settings > Apps removes it (and Python) if you
rem want them gone too.
chcp 65001 >nul
title Techseba Bridge - Uninstall
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0Uninstall.ps1" %*
echo.
echo   Press any key to close this window.
pause >nul
