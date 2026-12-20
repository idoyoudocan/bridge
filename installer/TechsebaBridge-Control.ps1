<#
.SYNOPSIS
    Techseba Bridge - Start / Pair / Pause / Resume, for the desktop shortcuts.

.DESCRIPTION
    Copied next to the agent by the installer.  Everything here is visible:
    Start and Pair run the agent in this console window (close it and access
    ends at once), Pause writes the PAUSED file the agent checks, Resume
    removes it.  Nothing runs hidden and nothing here touches passwords.
#>
[CmdletBinding()]
param(
    [ValidateSet('Start', 'Pair', 'Pause', 'Resume')]
    [string]$Action = 'Start',
    [int]$Port = 8765,
    # First run only: the installer asks us to hand the pairing code back
    # through this one temporary file so it can show it big, with a Copy
    # button.  The installer deletes the file the moment it has read it.
    [string]$CodeFile = ''
)

$ErrorActionPreference = 'Stop'
$InstallDir = $PSScriptRoot
# The agent's own default state directory (see default_state_dir() in the
# agent): config.json, token hash, audit log and the PAUSED file live here.
$StateDir = Join-Path $env:APPDATA 'TechsebaBridge'
$PausedFile = Join-Path $StateDir 'PAUSED'

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$env:PYTHONIOENCODING = 'utf-8'

function Show-Message([string]$Text, [string]$Title = 'Techseba Bridge') {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($Text, $Title,
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Information)
}

function Test-AgentListening {
    try {
        $found = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        return [bool]$found
    } catch {
        return $false
    }
}

function Find-AgentCommand {
    # A PyInstaller build, if one was installed, needs no Python at all.
    $exe = Join-Path $InstallDir 'techseba-bridge-agent.exe'
    if (Test-Path $exe) { return @{ Exe = $exe; Prefix = @() } }

    $agent = Join-Path $InstallDir 'techseba_bridge_agent.py'
    if (-not (Test-Path $agent)) {
        throw "Agent file not found: $agent`nPlease run the installer again."
    }

    $candidates = @()
    $saved = Join-Path $InstallDir 'python-path.txt'
    if (Test-Path $saved) { $candidates += (Get-Content $saved -Raw).Trim() }
    foreach ($version in '313', '312', '311', '310') {
        $candidates += Join-Path $env:LOCALAPPDATA "Programs\Python\Python$version\python.exe"
        $candidates += Join-Path $env:ProgramFiles "Python$version\python.exe"
    }
    foreach ($name in 'python', 'python3') {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        # The Microsoft Store stub in WindowsApps only opens the Store.
        if ($command -and $command.Source -notlike '*\WindowsApps\*') {
            $candidates += $command.Source
        }
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return @{ Exe = $candidate; Prefix = @('-u', $agent) }
        }
    }
    throw "Python was not found on this PC.`nPlease run the Techseba Bridge installer again - it installs Python for you."
}

if ($Action -eq 'Pause') {
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    Set-Content -Path $PausedFile -Value 'Paused by the owner. Delete this file, or use Resume, to allow access again.' -Encoding UTF8
    Show-Message "Techseba Bridge is PAUSED.`n`nYour assistant cannot see the screen, click, type or open files now. Use 'Techseba Bridge - Resume' when you want to allow it again.`n`nবন্ধ করা হয়েছে। আবার চালু করতে Resume-এ ডাবল-ক্লিক করুন।"
    exit 0
}

if ($Action -eq 'Resume') {
    if (Test-Path $PausedFile) { Remove-Item $PausedFile -Force }
    if (Test-AgentListening) {
        Show-Message "Techseba Bridge is running again.`n`nআবার চালু হলো।"
    } else {
        Show-Message "Pause removed, but the bridge window is not open.`nDouble-click 'Techseba Bridge - Start' to start it.`n`nPause উঠে গেছে, কিন্তু জানালাটা খোলা নেই। Start-এ ডাবল-ক্লিক করুন।"
    }
    exit 0
}

# ---- Start / Pair -----------------------------------------------------------
if (Test-AgentListening) {
    Show-Message "Techseba Bridge is already running (port $Port).`n`nTo get a new pairing code, first close the black Techseba Bridge window, then double-click 'Techseba Bridge - Pair'.`n`nআগে থেকেই চলছে। নতুন কোড চাইলে আগে কালো জানালাটা বন্ধ করুন, তারপর Pair চালান।"
    exit 0
}

if ($Action -eq 'Start' -and (Test-Path $PausedFile)) {
    Write-Host 'Note: the bridge is PAUSED. Use Resume to allow access.' -ForegroundColor Yellow
}

try { $host.UI.RawUI.WindowTitle = 'Techseba Bridge - close this window to stop access' } catch { }
$command = Find-AgentCommand
$arguments = @($command.Prefix) + @('--port', "$Port")
if ($Action -eq 'Pair') { $arguments += '--pair' }

if ($CodeFile) {
    # Visible console, exactly as normal - we only also watch the lines go
    # past so the installer can show the code big with a Copy button.
    $handed = $false
    & $command.Exe @arguments | ForEach-Object {
        Write-Host $_
        if (-not $handed -and $_ -match '^\s*([A-Z2-9]{4}-[A-Z2-9]{4})\s*$') {
            $handed = $true
            Set-Content -Path $CodeFile -Value $Matches[1] -Encoding ASCII -NoNewline
        }
    }
} else {
    & $command.Exe @arguments
}

Write-Host ''
Write-Host 'Techseba Bridge has stopped. Access to this PC has ended.' -ForegroundColor Green
Write-Host 'Press Enter to close this window.'
[void](Read-Host)
