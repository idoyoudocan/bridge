<#
.SYNOPSIS
    Optional: build a one-file techseba-bridge-agent.exe with PyInstaller.

.DESCRIPTION
    Honest notes, before you bother:

    * This must be run ON WINDOWS.  PyInstaller is not a cross-compiler;
      a Linux or Mac build will not produce a Windows .exe.
    * The .exe is unsigned, so Windows SmartScreen will very likely say
      "Windows protected your PC" the first time somebody runs a downloaded
      copy (More info > Run anyway), and some antivirus products are
      suspicious of unsigned one-file PyInstaller binaries in general.
      That is a reputation problem, not a code problem, and the only real
      fixes are a code-signing certificate or time.  This project does not
      do antivirus evasion of any kind.
    * Smart App Control is stricter still: a downloaded, unsigned .exe
      (or even Install.bat) may simply be refused, with no "run anyway"
      at all.  The guide's fix is the owner's own click - right-click the
      ZIP, Properties, Unblock, extract again, Smart App Control left on.
      Nothing in this project unblocks files for anybody, weakens Smart
      App Control, or offers a paste-this-one-liner detour; a signing
      certificate is the honest end of this problem.
    * The normal installer does not need this at all, and since v0.4.0 it
      does not use it either: the product is the app window
      (app\techseba_bridge_app.py, Tkinter), which needs Python anyway and
      expects techseba_bridge_agent.py beside it in the install folder.
      An .exe-only install would be a bridge with no window to start, stop
      or pair it from, so the installer installs Python through winget and
      runs the plain, readable .py files, which anyone can open and check.
      It even removes an earlier install's .exe agent, so nothing a version
      behind is left for the control script to prefer.
    * This script therefore remains only for an agent somebody runs by
      hand, from a terminal, knowing what they are doing.  It does not
      build the app: a PyInstaller Tkinter build is possible in principle,
      but it is untested here, it would be unsigned like everything above,
      and the app's contract is a .py agent beside it - so this project
      does not claim one.  If that is ever done properly, it is done with
      a signing certificate and a real Windows test, not as a flag here.
    * It is a CONSOLE build on purpose.  The visible window is the safety
      feature: close it and access ends.  Never build this with --noconsole.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\build-exe.ps1
#>
[CmdletBinding()]
param(
    [string]$Python = '',
    [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'
$Root  = Split-Path $PSScriptRoot -Parent
$Agent = Join-Path $Root 'agent\techseba_bridge_agent.py'
if (-not (Test-Path $Agent)) { throw "Agent not found: $Agent" }

if (-not $Python) {
    foreach ($version in '313', '312', '311', '310') {
        $candidate = Join-Path $env:LOCALAPPDATA "Programs\Python\Python$version\python.exe"
        if (Test-Path $candidate) { $Python = $candidate; break }
    }
}
if (-not $Python) {
    $command = Get-Command python -ErrorAction SilentlyContinue
    if ($command -and $command.Source -notlike '*\WindowsApps\*') { $Python = $command.Source }
}
if (-not $Python) {
    throw 'Python 3.10+ was not found. Install it (winget install --id Python.Python.3.12 -e) or pass -Python <path>.'
}

Write-Host "Python : $Python"
& $Python --version
Write-Host "Agent  : $Agent"

if (-not $SkipInstall) {
    Write-Host 'Installing PyInstaller for this user (from PyPI)...'
    & $Python -m pip install --user --upgrade pyinstaller
    if ($LASTEXITCODE -ne 0) { throw 'pip could not install PyInstaller.' }
}

Push-Location $Root
try {
    # The agent is pure standard library, so there is nothing to bundle
    # beyond Python itself: no data files, no hidden imports, no hooks.
    & $Python -m PyInstaller --onefile --console --clean --noconfirm `
        --name techseba-bridge-agent `
        --distpath (Join-Path $Root 'dist') `
        --workpath (Join-Path $Root 'build') `
        --specpath (Join-Path $Root 'build') `
        $Agent
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed; see its output above.' }
} finally {
    Pop-Location
}

$exe = Join-Path $Root 'dist\techseba-bridge-agent.exe'
Write-Host ''
Write-Host "Built: $exe" -ForegroundColor Green
Write-Host 'Check it yourself before giving it to anyone:'
Write-Host "    `"$exe`" --help"
Write-Host "    `"$exe`" --localhost --fake      (demo on this PC only)"
Write-Host ''
Write-Host 'Remember: unsigned, so SmartScreen will warn on a downloaded copy,' -ForegroundColor Yellow
Write-Host 'and Smart App Control may refuse it outright. The guide says to' -ForegroundColor Yellow
Write-Host 'Unblock the ZIP itself and leave Smart App Control on.' -ForegroundColor Yellow
Write-Host 'The plain .py plus the normal installer avoids that entirely.'
