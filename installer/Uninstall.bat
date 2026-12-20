@echo off
rem Techseba Bridge - remove it from this PC.
chcp 65001 >nul
title Techseba Bridge - Uninstall
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0Uninstall.ps1" %*
echo.
echo   Press any key to close this window.
pause >nul
