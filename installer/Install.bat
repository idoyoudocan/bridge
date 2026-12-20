@echo off
rem Techseba Bridge - double-click me.
rem
rem Three steps: 1 the form, 2 Tailscale, 3 the code. Everything else
rem itself: Tailscale, Python, firewall, shortcuts, pairing code.
rem No VNC, no SSH key, no proxy, no forwarder.
rem
rem This does NOT ask to be run as administrator: the bridge belongs in
rem your own signed-in session. Windows may ask permission once for the
rem firewall rule (and Tailscale's own installer may too).
rem
rem If Windows would not even open this file
rem -----------------------------------------
rem A downloaded ZIP carries an "from the internet" mark on everything
rem inside it, and Smart App Control may refuse this .bat before one line
rem of it runs. No code in here can fix that first click, and we will not
rem try to sneak round it: nothing here unblocks files for you, turns
rem Smart App Control off, or asks you to paste a mystery one-liner into
rem PowerShell (that is the same unsigned code, with the same warnings,
rem only harder to read first).
rem
rem The honest fix, once, in SETUP.md as well:
rem   1. Right-click the ZIP you downloaded, choose Properties.
rem   2. At the bottom, tick Unblock, then OK.
rem   3. Extract the ZIP again, and double-click Install.bat in the new
rem      folder.
rem Smart App Control stays on. The real long-term fix is a code-signing
rem certificate, and the project says so rather than pretending.
rem
rem This window is English on purpose: the classic Windows console cannot
rem shape Bengali letters. Every setup window is Bengali first.
chcp 65001 >nul
title Techseba Bridge - Setup
cd /d "%~dp0"

if not exist "%~dp0Install-TechsebaBridge.ps1" (
  echo.
  echo   Install-TechsebaBridge.ps1 is not next to this file.
  echo   Please extract the whole Techseba Bridge ZIP first, then
  echo   double-click Install.bat inside the extracted folder -
  echo   not from inside the ZIP preview.
  echo.
  echo   Press any key to close this window.
  pause >nul
  exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0Install-TechsebaBridge.ps1" %*
set "RESULT=%ERRORLEVEL%"

echo.
if not "%RESULT%"=="0" (
  echo   Setup did not finish. The window and the lines above say why,
  echo   in plain words - we would rather say "not yet" than show a
  echo   success window with no code in it.
  echo   Nothing is half-hidden: you can run this again any time.
  echo.
  echo   If Windows refused a file as coming from the internet:
  echo   right-click the ZIP, Properties, tick Unblock, OK, extract
  echo   again. Please do not turn Smart App Control off.
  echo.
)
echo   Press any key to close this window.
pause >nul
exit /b %RESULT%
