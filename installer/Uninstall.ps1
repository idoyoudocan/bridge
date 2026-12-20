<#
.SYNOPSIS
    Remove Techseba Bridge from this PC - everything the installer added.

.DESCRIPTION
    Shortcuts, the start-with-Windows shortcut, the firewall rule, the
    keep-awake power settings (put back as they were when we recorded them)
    and the program files.  It asks separately about the state folder
    (config, token hash, audit log), because deleting that is what truly
    revokes a paired assistant, and the log is the owner's record.

    Tailscale and Python are left alone - they are ordinary programs the
    owner may want for other things.  Remove them from Windows Settings if
    you want them gone too.
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$FirewallOnly,
    [switch]$RemoveState,
    [switch]$KeepState
)

$ErrorActionPreference = 'Stop'
$InstallDir = Join-Path $env:LOCALAPPDATA 'TechsebaBridge'
$StateDir   = Join-Path $env:APPDATA 'TechsebaBridge'
$RuleName   = 'Techseba Bridge (Tailscale only)'

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
Add-Type -AssemblyName System.Windows.Forms

function Show-Message([string]$Text, [string]$Buttons = 'OK') {
    return [System.Windows.Forms.MessageBox]::Show($Text, 'Techseba Bridge',
        [System.Windows.Forms.MessageBoxButtons]::$Buttons,
        [System.Windows.Forms.MessageBoxIcon]::Question)
}

if ($FirewallOnly) {
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue |
        Remove-NetFirewallRule -ErrorAction SilentlyContinue
    exit 0
}

Write-Host ''
Write-Host '  Techseba Bridge - uninstall' -ForegroundColor Green
Write-Host '  Tailscale and Python stay; only the bridge goes.'
Write-Host ''

$record = $null
$recordPath = Join-Path $InstallDir 'install.json'
if (Test-Path $recordPath) {
    try { $record = Get-Content $recordPath -Raw | ConvertFrom-Json } catch { }
    if ($record -and $record.port) { $Port = [int]$record.port }
}

# ---- stop it first, and only it --------------------------------------------
try {
    $listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
} catch { $listening = $null }
foreach ($connection in @($listening)) {
    if (-not $connection) { continue }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($connection.OwningProcess)" -ErrorAction SilentlyContinue
    # Never kill a stranger that happens to hold the port.
    if ($process -and $process.CommandLine -like '*techseba*bridge*') {
        $answer = Show-Message "Bridge-টা এখনো চলছে। বন্ধ করে তারপর মুছব?`n`nThe bridge is still running. Stop it and continue?" 'YesNo'
        if ($answer -ne [System.Windows.Forms.DialogResult]::Yes) {
            Write-Host 'Cancelled. Nothing was removed.'
            exit 0
        }
        Stop-Process -Id $connection.OwningProcess -Force -ErrorAction SilentlyContinue
        Write-Host '    Stopped the bridge.'
    } elseif ($process) {
        Write-Host "    Something else is using port $Port ($($process.Name)); leaving it alone." -ForegroundColor Yellow
    }
}

# ---- shortcuts --------------------------------------------------------------
$desktop = [Environment]::GetFolderPath('Desktop')
foreach ($name in 'Start', 'Pair', 'Pause', 'Resume') {
    $path = Join-Path $desktop "Techseba Bridge - $name.lnk"
    if (Test-Path $path) { Remove-Item $path -Force; Write-Host "    Removed desktop shortcut: $name" }
}
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.lnk'
if (Test-Path $startup) { Remove-Item $startup -Force; Write-Host '    Removed the start-with-Windows shortcut.' }

# ---- firewall ---------------------------------------------------------------
$rule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if ($rule) {
    try {
        $rule | Remove-NetFirewallRule -ErrorAction Stop
        Write-Host '    Removed the firewall rule.'
    } catch {
        Write-Host '    Windows will ask permission once, to remove the firewall rule.'
        try {
            Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
                '-FirewallOnly', '-Port', "$Port") | Out-Null
            Write-Host '    Removed the firewall rule.'
        } catch {
            Write-Host "    The rule '$RuleName' is still there. It only ever allowed" -ForegroundColor Yellow
            Write-Host '    your Tailscale devices, and nothing is listening now.' -ForegroundColor Yellow
        }
    }
}

# ---- power settings back as they were ---------------------------------------
if ($record -and $record.keep_awake) {
    $monitor = $null; $sleep = $null
    if ($record.power_before) {
        $monitor = $record.power_before.monitor_seconds
        $sleep   = $record.power_before.sleep_seconds
    }
    if ($null -ne $monitor -or $null -ne $sleep) {
        if ($null -ne $monitor) { & powercfg /change monitor-timeout-ac ([int]($monitor / 60)) }
        if ($null -ne $sleep)   { & powercfg /change standby-timeout-ac ([int]($sleep / 60)) }
        Write-Host '    Screen and sleep timings put back as they were before setup.'
    } else {
        $answer = Show-Message ("সেটআপের সময় PC-র ঘুম বন্ধ করা হয়েছিল, কিন্তু আগের সময়টা পড়া যায়নি।`n" +
            "সাধারণ মানে ফিরিয়ে দেব — স্ক্রিন ১০ মিনিট, ঘুম ৩০ মিনিট (চার্জে থাকলে)?`n`n" +
            'Restore ordinary timings: screen 10 minutes, sleep 30 minutes on mains power?') 'YesNo'
        if ($answer -eq [System.Windows.Forms.DialogResult]::Yes) {
            & powercfg /change monitor-timeout-ac 10
            & powercfg /change standby-timeout-ac 30
            Write-Host '    Screen 10 minutes, sleep 30 minutes.'
        } else {
            Write-Host '    Left as it is: this PC will not sleep on mains power.'
        }
    }
}

# ---- state: the owner's record, and the real revoke -------------------------
if (Test-Path $StateDir) {
    $delete = [bool]$RemoveState
    if (-not $RemoveState -and -not $KeepState) {
        $answer = Show-Message ("সেটিংস আর লগও মুছে ফেলব?`n`n" +
            "মুছলে: জোড়া লাগানো সহকারী পুরোপুরি বাতিল, আর কবে কী করা হয়েছিল সেই লগটাও যাবে।`n" +
            "রাখলে: পরে আবার ইনস্টল করলে আগের জোড়াটাই চলবে।`n`n" +
            "Yes = delete settings and log too (fully revokes the paired assistant).`nNo = keep them.") 'YesNo'
        $delete = ($answer -eq [System.Windows.Forms.DialogResult]::Yes)
    }
    if ($delete) {
        Remove-Item $StateDir -Recurse -Force
        Write-Host '    Deleted settings, token hash and audit log. The pairing is revoked.'
    } else {
        Write-Host "    Kept settings and log: $StateDir"
    }
}

# ---- program files ----------------------------------------------------------
# This script may itself be running from the install folder, so it deletes
# its neighbours and leaves its own folder to a last, detached sweep.
if (Test-Path $InstallDir) {
    Get-ChildItem $InstallDir -Force |
        Where-Object { $_.FullName -ne $PSCommandPath } |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    if ($PSCommandPath -like "$InstallDir*") {
        Start-Process cmd.exe -WindowStyle Minimized -ArgumentList @(
            '/c', "timeout /t 2 /nobreak >nul & rmdir /s /q `"$InstallDir`"")
        Write-Host '    Program files removed (this last folder goes in two seconds).'
    } else {
        Remove-Item $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host '    Program files removed.'
    }
}

Write-Host ''
Write-Host '  Done. Nothing of Techseba Bridge is running on this PC.' -ForegroundColor Green
Write-Host '  Tailscale and Python were left alone - Windows Settings > Apps removes them.'
