<#
.SYNOPSIS
    Techseba Bridge - Start / Pair / Pause / Resume, from a terminal.

.DESCRIPTION
    The app window (techseba_bridge_app.py) is the ordinary way to do all
    of this, and the only shortcut setup leaves.  This script stays for
    anyone who prefers a terminal, and for old habits; no shortcut points
    at it.

    Copied next to the agent by the installer.  Everything here is visible:
    Start and Pair run the agent in this window (close it and access ends at
    once), Pause writes the PAUSED file the agent checks, Resume removes it.
    Nothing runs hidden and nothing here touches passwords.

    Three things the first real setup taught us:

    * A listener is not proof.  Port 8765 was held by a completely different
      program and this script cheerfully said "already running".  Now the
      port is identified properly - GET /health, and only an answer of
      {"name":"techseba-bridge"} counts as us; anybody else is named (process
      and PID when Windows will say) in a clear Bengali window.  This script
      never closes or kills somebody else's program, and it never quietly
      moves to another port either: the app shortcut and the firewall rule name
      one port, so changing it belongs to the installer, which updates all
      of them together.
    * The pairing code is never scraped off the console.  When the installer
      asks for it, the agent itself writes it to --code-file, and only after
      it really bound the port.
    * Bengali only where Bengali works.  Windows Terminal shapes conjuncts
      properly, so Start/Pair reopen themselves there when it exists.  The
      classic black console cannot, so there the agent gets --plain-console
      (English only) instead of broken letters.  The windows this script
      shows are Bengali first in Nirmala UI either way.  No registry font
      hacks.
#>
[CmdletBinding()]
param(
    [ValidateSet('Start', 'Pair', 'Pause', 'Resume')]
    [string]$Action = 'Start',
    [int]$Port = 8765,
    # First run only: the installer asks for the pairing code through this
    # one temporary file, written by the agent itself after a successful
    # bind, so it can show the code big with a Copy button.  The installer
    # deletes the file the moment it has read it.  When this is set the
    # installer is the one explaining problems, so this script stays quiet
    # and lets it.
    [string]$CodeFile = '',
    # Internal: do not look for Windows Terminal (the installer's retry).
    [switch]$NoTerminal,
    # Internal: this run is already inside Windows Terminal.
    [switch]$InTerminal
)

$ErrorActionPreference = 'Stop'
$InstallDir = $PSScriptRoot
# The agent's own default state directory (see default_state_dir() in the
# agent): config.json, token hash, audit log and the PAUSED file live here.
$StateDir = Join-Path $env:APPDATA 'TechsebaBridge'
$PausedFile = Join-Path $StateDir 'PAUSED'

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$env:PYTHONIOENCODING = 'utf-8'

# --------------------------------------------------------------------------
# A small Techseba window, in Bengali, instead of a bare message box.
# (Kept here, not shared, because this file is copied on its own.)
# --------------------------------------------------------------------------

function Get-UIFont([float]$Size = 11, [switch]$Bold) {
    if (-not $script:UIFontName) {
        Add-Type -AssemblyName System.Drawing
        $names = [System.Drawing.FontFamily]::Families | ForEach-Object { $_.Name }
        if ($names -contains 'Nirmala UI') { $script:UIFontName = 'Nirmala UI' }
        else { $script:UIFontName = 'Segoe UI' }
    }
    $style = [System.Drawing.FontStyle]::Regular
    if ($Bold) { $style = [System.Drawing.FontStyle]::Bold }
    return New-Object System.Drawing.Font($script:UIFontName, $Size, $style)
}

function Show-BridgeWindow([string]$Heading, [string]$Body, [switch]$Problem) {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()

    $emerald     = [System.Drawing.Color]::FromArgb(4, 120, 87)
    $emeraldDark = [System.Drawing.Color]::FromArgb(6, 78, 59)
    $width = 600
    $side = 28
    $inner = $width - (2 * $side)
    $headingFont = Get-UIFont 15 -Bold
    $bodyFont = Get-UIFont 11.5

    function Measure([string]$Text, $Font) {
        $size = [System.Windows.Forms.TextRenderer]::MeasureText(
            $Text, $Font, (New-Object System.Drawing.Size($inner, 4000)),
            [System.Windows.Forms.TextFormatFlags]::WordBreak)
        return ($size.Height + 6)
    }
    $headingHeight = Measure $Heading $headingFont
    $bodyHeight = Measure $Body $bodyFont

    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Techseba Bridge'
    $form.ClientSize = New-Object System.Drawing.Size(
        $width, (72 + 24 + $headingHeight + 10 + $bodyHeight + 24 + 54 + 24))
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = [System.Drawing.Color]::FromArgb(243, 247, 245)
    $form.Font = Get-UIFont 11
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    $form.TopMost = $true

    $band = New-Object System.Windows.Forms.Panel
    $band.Location = New-Object System.Drawing.Point(0, 0)
    $band.Size = New-Object System.Drawing.Size($width, 72)
    $band.BackColor = $emeraldDark
    $brand = New-Object System.Windows.Forms.Label
    $brand.Text = 'TECHSEBA'
    $brand.Font = Get-UIFont 9 -Bold
    $brand.ForeColor = [System.Drawing.Color]::FromArgb(110, 231, 183)
    $brand.Location = New-Object System.Drawing.Point(28, 10)
    $brand.Size = New-Object System.Drawing.Size($inner, 18)
    $band.Controls.Add($brand)
    $title = New-Object System.Windows.Forms.Label
    $title.Text = 'Techseba Bridge'
    $title.Font = Get-UIFont 18 -Bold
    $title.ForeColor = [System.Drawing.Color]::White
    $title.Location = New-Object System.Drawing.Point(26, 28)
    $title.Size = New-Object System.Drawing.Size($inner, 36)
    $band.Controls.Add($title)
    $form.Controls.Add($band)

    $y = 72 + 24
    $headingLabel = New-Object System.Windows.Forms.Label
    $headingLabel.Text = $Heading
    $headingLabel.Font = $headingFont
    if ($Problem) { $headingLabel.ForeColor = [System.Drawing.Color]::FromArgb(185, 28, 28) }
    else { $headingLabel.ForeColor = $emeraldDark }
    $headingLabel.Location = New-Object System.Drawing.Point($side, $y)
    $headingLabel.Size = New-Object System.Drawing.Size($inner, $headingHeight)
    $form.Controls.Add($headingLabel)
    $y += $headingHeight + 10

    $bodyLabel = New-Object System.Windows.Forms.Label
    $bodyLabel.Text = $Body
    $bodyLabel.Font = $bodyFont
    $bodyLabel.Location = New-Object System.Drawing.Point($side, $y)
    $bodyLabel.Size = New-Object System.Drawing.Size($inner, $bodyHeight)
    $form.Controls.Add($bodyLabel)
    $y += $bodyHeight + 24

    $button = New-Object System.Windows.Forms.Button
    $button.Text = 'ঠিক আছে / OK'
    $button.Font = Get-UIFont 12.5 -Bold
    $button.FlatStyle = 'Flat'
    $button.BackColor = $emerald
    $button.ForeColor = [System.Drawing.Color]::White
    $button.FlatAppearance.BorderColor = $emeraldDark
    $button.Location = New-Object System.Drawing.Point($side, $y)
    $button.Size = New-Object System.Drawing.Size($inner, 54)
    $button.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $form.Controls.Add($button)
    $form.AcceptButton = $button

    [void]$form.ShowDialog()
    $form.Dispose()
}

function Get-AssistantLabel {
    # The name the owner gave at setup, if they gave one.  Nobody's
    # assistant is assumed to be called anything in particular.
    try {
        $configPath = Join-Path $StateDir 'config.json'
        if (Test-Path $configPath) {
            $config = Get-Content $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($config.assistant_name) { return [string]$config.assistant_name }
        }
    } catch { }
    return 'আপনার AI সহকারী'
}

# --------------------------------------------------------------------------
# Who is on the port, really?
# --------------------------------------------------------------------------

function Get-BridgeHealth([string]$Address, [int]$PortNumber, [int]$TimeoutMs = 1200) {
    if (-not $Address) { return $null }
    $response = $null
    try {
        $request = [System.Net.WebRequest]::Create("http://${Address}:${PortNumber}/health")
        $request.Proxy = $null          # a Tailscale address never goes to a proxy
        $request.Method = 'GET'
        $request.Timeout = $TimeoutMs
        $request.ReadWriteTimeout = $TimeoutMs
        $response = $request.GetResponse()
        if ([int]$response.StatusCode -ne 200) { return $null }
        $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
        try { $text = $reader.ReadToEnd() } finally { $reader.Dispose() }
        if (-not $text) { return $null }
        return ($text | ConvertFrom-Json)
    } catch {
        return $null
    } finally {
        if ($response) { $response.Close() }
    }
}

function Get-PortState([int]$PortNumber) {
    $listeners = @()
    try {
        $listeners = @(Get-NetTCPConnection -LocalPort $PortNumber -State Listen `
                           -ErrorAction SilentlyContinue)
    } catch { }
    if ($listeners.Count -eq 0) {
        return @{ State = 'free'; ProcessName = ''; ProcessId = 0; Health = $null }
    }
    foreach ($listener in $listeners) {
        $address = [string]$listener.LocalAddress
        if ($address -eq '0.0.0.0' -or $address -eq '::' -or $address -eq '::1') {
            $address = '127.0.0.1'
        }
        if ($address -like '*:*') { continue }
        $health = Get-BridgeHealth $address $PortNumber
        if ($health -and $health.name -eq 'techseba-bridge') {
            return @{ State = 'ours'; ProcessName = 'Techseba Bridge'
                      ProcessId = [int]$listener.OwningProcess; Health = $health }
        }
    }
    $first = $listeners[0]
    $name = ''
    try {
        $process = Get-Process -Id $first.OwningProcess -ErrorAction SilentlyContinue
        if ($process) { $name = [string]$process.ProcessName }
    } catch { }
    return @{ State = 'other'; ProcessName = $name
              ProcessId = [int]$first.OwningProcess; Health = $null }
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
    if (Test-Path $saved) { $candidates += (Get-Content $saved -Raw -Encoding UTF8).Trim() }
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

# --------------------------------------------------------------------------
# Pause / Resume: a window, no console needed
# --------------------------------------------------------------------------

if ($Action -eq 'Pause') {
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    Set-Content -Path $PausedFile -Value 'Paused by the owner. Delete this file, or use Resume, to allow access again.' -Encoding ASCII
    Show-BridgeWindow 'বন্ধ করা হয়েছে' `
        ("$(Get-AssistantLabel) এখন স্ক্রিন দেখতে, ক্লিক করতে, লিখতে বা ফাইল খুলতে পারবে না।`n`n" +
         "আবার চালু করতে Techseba Bridge app খুলুন।`n`n" +
         'Techseba Bridge is paused. Your AI assistant cannot see or touch anything now.')
    exit 0
}

if ($Action -eq 'Resume') {
    if (Test-Path $PausedFile) { Remove-Item $PausedFile -Force }
    $state = Get-PortState $Port
    if ($state.State -eq 'ours') {
        Show-BridgeWindow 'আবার চালু হলো' `
            "Pause উঠে গেছে, আর Bridge চলছেও (port $Port)।`n`nTechseba Bridge is running again."
    } elseif ($state.State -eq 'other') {
        $who = 'অন্য একটা প্রোগ্রাম'
        if ($state.ProcessName) { $who = "'$($state.ProcessName)' (PID $($state.ProcessId))" }
        Show-BridgeWindow 'Pause উঠেছে, কিন্তু Bridge চলছে না' -Problem `
            ("Port $Port এখন $who ব্যবহার করছে — ওটা Techseba Bridge নয়, তাই Bridge ওখানে চালু হতে পারবে না।`n`n" +
             'ওই প্রোগ্রামটা বন্ধ করে Start চালান, অথবা installer আবার চালান — ও ফাঁকা port বেছে সব জায়গায় বসিয়ে দেবে।')
    } else {
        Show-BridgeWindow 'Pause উঠে গেছে' `
            ("কিন্তু Bridge চলছে না। Techseba Bridge app খুলে ওখান থেকে চালু করুন।`n`n" +
             'Pause removed, but the bridge is not running. Open the app to start it.')
    }
    exit 0
}

# --------------------------------------------------------------------------
# Start / Pair
# --------------------------------------------------------------------------

# Windows Terminal first, when it exists: it shapes Bengali conjuncts
# properly, which the classic console simply cannot do.  Same script, same
# arguments, one visible window either way - and if anything about the
# terminal is odd, we fall through and run right here instead.
$inTerminal = [bool]($InTerminal -or $env:WT_SESSION)
if (-not $inTerminal -and -not $NoTerminal) {
    $wt = $null
    $command = Get-Command 'wt.exe' -ErrorAction SilentlyContinue
    if ($command) { $wt = $command.Source }
    if (-not $wt) {
        $alias = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\wt.exe'
        if (Test-Path $alias) { $wt = $alias }
    }
    if ($wt) {
        $line = ('-w new --title "Techseba Bridge" powershell.exe -NoProfile ' +
                 '-ExecutionPolicy Bypass -STA -File "' + $PSCommandPath + '"' +
                 " -Action $Action -Port $Port -InTerminal")
        if ($CodeFile) { $line += ' -CodeFile "' + $CodeFile + '"' }
        try {
            Start-Process $wt -ArgumentList $line
            exit 0
        } catch {
            Write-Host 'Windows Terminal would not open; using this window instead.' -ForegroundColor Yellow
        }
    }
}

$state = Get-PortState $Port
if ($state.State -eq 'ours') {
    if ($CodeFile) {
        # The installer is watching and will explain this itself.
        Write-Host "Techseba Bridge is already running on port $Port." -ForegroundColor Yellow
        exit 3
    }
    Show-BridgeWindow 'Techseba Bridge আগেই চলছে' `
        ("এই PC-তে Bridge আগেই চলছে (port $Port), তাই আরেকটা চালু করলাম না।`n`n" +
         "অবস্থা দেখতে বা নতুন pairing code পেতে Techseba Bridge app খুলুন।`n`n" +
         "Already running on port $Port. Open the app for its state or a new code.")
    exit 0
}
if ($state.State -eq 'other') {
    $who = 'নাম জানা যায়নি এমন একটা প্রোগ্রাম'
    if ($state.ProcessName) { $who = "'$($state.ProcessName)' নামের প্রোগ্রামটা (PID $($state.ProcessId))" }
    if ($CodeFile) {
        Write-Host "Port $Port is held by another program, not by Techseba Bridge." -ForegroundColor Yellow
        exit 3
    }
    Show-BridgeWindow "Port $Port অন্য প্রোগ্রাম ব্যবহার করছে" -Problem `
        ("এটা Techseba Bridge নয়: $who এখন port $Port দখল করে আছে, তাই Bridge চালু হয়নি। " +
         "আমরা ওই প্রোগ্রামটা বন্ধ করিনি — সিদ্ধান্ত আপনার।`n`n" +
         "দুটো পথ: ওই প্রোগ্রামটা বন্ধ করে আবার চালান, অথবা installer আবার চালান — " +
         "ও ফাঁকা port বেছে app-এর আইকন, firewall, সব জায়গায় বসিয়ে দেবে। এখান থেকে চুপিচুপি port বদলে দিলে আইকন আর firewall পুরোনোটাতেই থেকে যেত।`n`n" +
         "Port $Port is held by another program. Close it, or run the installer again to move everything to a free port.")
    exit 3
}

if ($Action -eq 'Start' -and (Test-Path $PausedFile)) {
    Write-Host 'Note: the bridge is PAUSED. Use Resume to allow access.' -ForegroundColor Yellow
}

try { $host.UI.RawUI.WindowTitle = 'Techseba Bridge - close this window to stop access' } catch { }
$command = Find-AgentCommand
$arguments = @($command.Prefix) + @('--port', "$Port")
if ($Action -eq 'Pair') { $arguments += '--pair' }
if ($CodeFile) {
    # The agent writes the code here itself, only after it really bound the
    # port.  Nothing is scraped off this console any more.
    $arguments += @('--code-file', $CodeFile)
}
if (-not $inTerminal) {
    # Classic console: English only, rather than Bengali in pieces.
    $arguments += '--plain-console'
}

& $command.Exe @arguments
$agentExit = $LASTEXITCODE

Write-Host ''
if ($agentExit -eq 3) {
    # The agent's own "that port was taken" - it can still happen if
    # something grabbed the port between our check and its bind.
    Write-Host "Techseba Bridge could not start: port $Port was taken." -ForegroundColor Yellow
    if (-not $CodeFile) {
        $now = Get-PortState $Port
        $who = 'অন্য একটা প্রোগ্রাম'
        if ($now.State -eq 'ours') { $who = 'Techseba Bridge-এর আরেকটা জানালা' }
        elseif ($now.ProcessName) { $who = "'$($now.ProcessName)' (PID $($now.ProcessId))" }
        Show-BridgeWindow 'Bridge চালু হতে পারেনি' -Problem `
            ("Port $Port এর মধ্যে $who নিয়ে নিয়েছে, তাই Bridge থেমে গেছে — অর্ধেক চালু হয়ে ঝুলে নেই।`n`n" +
             'ওই জানালাটা বন্ধ করে আবার চালান, অথবা installer আবার চালান — ও ফাঁকা port বেছে দেবে।')
    }
} elseif ($agentExit -ne 0) {
    Write-Host "Techseba Bridge stopped with an error (code $agentExit). The lines above say why." -ForegroundColor Yellow
} else {
    Write-Host 'Techseba Bridge has stopped. Access to this PC has ended.' -ForegroundColor Green
}
Write-Host 'Press Enter to close this window.'
[void](Read-Host)
exit $agentExit
