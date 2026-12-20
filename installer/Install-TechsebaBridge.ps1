<#
.SYNOPSIS
    Techseba Bridge installer for Windows - one form, then everything itself.

.DESCRIPTION
    For the owner of this PC.  Double-click Install.bat, fill in ONE form
    (PC name, Windows username, Windows password, three yes/no choices),
    press "Set up", sign in to Tailscale in Tailscale's own window, and give
    the pairing code to your assistant.  That is the whole job.

    Nothing has to be set up by hand: no VNC, no SSH key, no forwarder, no
    proxy, no port forwarding.  This installer installs Tailscale and Python
    if they are missing (official packages only, through winget), copies the
    agent, makes the desktop shortcuts, adds a firewall rule that only your
    own Tailscale network can use, and starts the bridge showing a pairing
    code.

    About the password, honestly
    -----------------------------
    The bridge runs inside your already signed-in Windows session, so remote
    access itself never needs your Windows password.  In this form it has
    exactly one job: to prove, on this PC only, that the person turning on
    remote access is really you (Windows' own ValidateCredentials against
    this machine).  It is then cleared from memory.  It is NEVER written to
    a file, the registry, a log or the config, never sent to your assistant,
    and auto-login is never set up.  Accounts with only a PIN, a Microsoft
    account, or no password use the explicit consent checkbox instead.

    Tailscale sign-in happens only in Tailscale's own window - this installer
    never asks for, sees or could use your Tailscale password.

    No hidden persistence, no antivirus evasion, no downloaded code except
    official Tailscale / Python through winget.
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    # Internal: the elevated re-run that only adds the firewall rule.
    [switch]$FirewallOnly
)

$ErrorActionPreference = 'Stop'
$InstallDir = Join-Path $env:LOCALAPPDATA 'TechsebaBridge'
# The agent's default state directory (default_state_dir() in the agent).
$StateDir   = Join-Path $env:APPDATA 'TechsebaBridge'
$RuleName   = 'Techseba Bridge (Tailscale only)'
$Tailnet    = '100.64.0.0/10'

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "==> $Text" -ForegroundColor Green
}
function Write-Note([string]$Text) { Write-Host "    $Text" }

function Show-Message([string]$Text, [string]$Title = 'Techseba Bridge',
                      [string]$Buttons = 'OK', [string]$Icon = 'Information') {
    return [System.Windows.Forms.MessageBox]::Show($Text, $Title,
        [System.Windows.Forms.MessageBoxButtons]::$Buttons,
        [System.Windows.Forms.MessageBoxIcon]::$Icon)
}

function Test-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Update-PathFromRegistry {
    # winget installs change PATH in the registry, not in this process.
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = (@($machine, $user) | Where-Object { $_ }) -join ';'
}

function Get-UIFont([float]$Size = 11, [switch]$Bold) {
    # Nirmala UI ships with Windows 10/11 and carries Bengali properly;
    # Segoe UI alone would leave boxes where the Bengali should be.
    if (-not $script:UIFontName) {
        $names = [System.Drawing.FontFamily]::Families | ForEach-Object { $_.Name }
        if ($names -contains 'Nirmala UI') { $script:UIFontName = 'Nirmala UI' }
        else { $script:UIFontName = 'Segoe UI' }
    }
    $style = [System.Drawing.FontStyle]::Regular
    if ($Bold) { $style = [System.Drawing.FontStyle]::Bold }
    return New-Object System.Drawing.Font($script:UIFontName, $Size, $style)
}

$script:Emerald     = [System.Drawing.Color]::FromArgb(4, 120, 87)     # #047857
$script:EmeraldDark = [System.Drawing.Color]::FromArgb(6, 78, 59)
$script:Muted       = [System.Drawing.Color]::FromArgb(90, 100, 96)
$script:Paper       = [System.Drawing.Color]::FromArgb(247, 250, 248)

# --------------------------------------------------------------------------
# Firewall (also the -FirewallOnly elevated re-run)
# --------------------------------------------------------------------------

function Add-BridgeFirewallRule {
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue |
        Remove-NetFirewallRule -ErrorAction SilentlyContinue
    New-NetFirewallRule -DisplayName $RuleName `
        -Description 'Techseba Bridge: your own Tailscale devices only (100.64.0.0/10), never the internet or the LAN.' `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
        -RemoteAddress $Tailnet -Profile Any | Out-Null
}

if ($FirewallOnly) {
    Add-BridgeFirewallRule
    exit 0
}

# --------------------------------------------------------------------------
# Owner check: the password's one and only job
# --------------------------------------------------------------------------

function Test-OwnerPassword([string]$UserName, [string]$Password) {
    <#
        Ask Windows itself, on this machine, whether these credentials are
        real.  Returns $true / $false, or $null when Windows cannot answer
        this way at all (then the consent-checkbox path is offered).
        The caller clears $Password immediately afterwards; nothing here
        stores, logs or sends it.
    #>
    try {
        Add-Type -AssemblyName System.DirectoryServices.AccountManagement
    } catch {
        return $null
    }
    $name = $UserName.Trim()
    if ($name -like '*\*') { $name = ($name -split '\\')[-1] }
    $context = $null
    try {
        $context = New-Object System.DirectoryServices.AccountManagement.PrincipalContext(
            [System.DirectoryServices.AccountManagement.ContextType]::Machine)
        return [bool]$context.ValidateCredentials($name, $Password)
    } catch {
        return $null
    } finally {
        if ($context) { $context.Dispose() }
    }
}

# --------------------------------------------------------------------------
# The one form
# --------------------------------------------------------------------------

function Show-SetupForm {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Techseba Bridge - সেটআপ / Set up'
    $form.Size = New-Object System.Drawing.Size(720, 900)
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = $script:Paper
    $form.Font = Get-UIFont 11
    $form.AutoScroll = $true
    $form.MinimizeBox = $false

    $script:Y = 0
    $width = 656
    $left = 24

    function Add-Band([string]$Title, [string]$Sub) {
        $band = New-Object System.Windows.Forms.Panel
        $band.Location = New-Object System.Drawing.Point(0, 0)
        $band.Size = New-Object System.Drawing.Size(720, 92)
        $band.BackColor = $script:EmeraldDark
        $heading = New-Object System.Windows.Forms.Label
        $heading.Text = $Title
        $heading.Font = Get-UIFont 20 -Bold
        $heading.ForeColor = [System.Drawing.Color]::White
        $heading.Location = New-Object System.Drawing.Point(24, 14)
        $heading.Size = New-Object System.Drawing.Size(656, 38)
        $subLabel = New-Object System.Windows.Forms.Label
        $subLabel.Text = $Sub
        $subLabel.Font = Get-UIFont 11
        $subLabel.ForeColor = [System.Drawing.Color]::FromArgb(209, 250, 229)
        $subLabel.Location = New-Object System.Drawing.Point(24, 54)
        $subLabel.Size = New-Object System.Drawing.Size(656, 30)
        $band.Controls.Add($heading); $band.Controls.Add($subLabel)
        $form.Controls.Add($band)
        $script:Y = 108
    }

    function Add-Label([string]$Text, [int]$Height = 26, [float]$Size = 11,
                       [switch]$Bold, [switch]$Muted) {
        $label = New-Object System.Windows.Forms.Label
        $label.Text = $Text
        $label.Font = Get-UIFont $Size -Bold:$Bold
        if ($Muted) { $label.ForeColor = $script:Muted }
        $label.Location = New-Object System.Drawing.Point($left, $script:Y)
        $label.Size = New-Object System.Drawing.Size($width, $Height)
        $form.Controls.Add($label)
        $script:Y += $Height + 4
        return $label
    }

    function Add-TextBox([string]$Value = '', [int]$BoxWidth = 656) {
        $box = New-Object System.Windows.Forms.TextBox
        $box.Text = $Value
        $box.Font = Get-UIFont 12
        $box.Location = New-Object System.Drawing.Point($left, $script:Y)
        $box.Size = New-Object System.Drawing.Size($BoxWidth, 32)
        $form.Controls.Add($box)
        $script:Y += 40
        return $box
    }

    function Add-Check([string]$Text, [string]$Why, [bool]$Checked = $false) {
        $check = New-Object System.Windows.Forms.CheckBox
        $check.Text = $Text
        $check.Font = Get-UIFont 11.5 -Bold
        $check.Checked = $Checked
        $check.Location = New-Object System.Drawing.Point($left, $script:Y)
        $check.Size = New-Object System.Drawing.Size($width, 30)
        $form.Controls.Add($check)
        $script:Y += 32
        $whyLabel = New-Object System.Windows.Forms.Label
        $whyLabel.Text = $Why
        $whyLabel.Font = Get-UIFont 9.5
        $whyLabel.ForeColor = $script:Muted
        $whyLabel.Location = New-Object System.Drawing.Point(($left + 24), $script:Y)
        $whyLabel.Size = New-Object System.Drawing.Size(($width - 24), 40)
        $form.Controls.Add($whyLabel)
        $script:Y += 46
        return $check
    }

    Add-Band 'Techseba Bridge' 'আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।  Your PC, your assistant, your key.'

    [void](Add-Label 'এই একটা ফর্মই সব। VNC, SSH key, proxy — কিছুই হাতে সাজাতে হবে না। সেটআপ বোতামে চাপ দিলে বাকি সব নিজে নিজে হবে; শুধু Tailscale-এর নিজের জানালায় নিজের অ্যাকাউন্টে লগইন করতে হবে (ওই পাসওয়ার্ড আমরা নিই না, নিতেও পারি না)।' 66 10.5)

    [void](Add-Label 'PC-র নাম / Name of this PC' 26 11 -Bold)
    $txtDevice = Add-TextBox $env:COMPUTERNAME

    [void](Add-Label 'Windows username' 26 11 -Bold)
    $txtUser = Add-TextBox $env:USERNAME

    [void](Add-Label 'Windows password' 26 11 -Bold)
    $passwordTop = $script:Y
    $txtPassword = Add-TextBox '' 520
    $txtPassword.UseSystemPasswordChar = $true
    $btnShow = New-Object System.Windows.Forms.Button
    $btnShow.Text = 'দেখাও / Show'
    $btnShow.Font = Get-UIFont 10.5
    $btnShow.Location = New-Object System.Drawing.Point(556, $passwordTop)
    $btnShow.Size = New-Object System.Drawing.Size(124, 32)
    $btnShow.Add_Click({
        $txtPassword.UseSystemPasswordChar = -not $txtPassword.UseSystemPasswordChar
        if ($txtPassword.UseSystemPasswordChar) { $btnShow.Text = 'দেখাও / Show' }
        else { $btnShow.Text = 'লুকাও / Hide' }
    })
    $form.Controls.Add($btnShow)

    [void](Add-Label 'পাসওয়ার্ড শুধু এই PC-তেই যাচাই হবে — আপনি মালিক কিনা দেখার জন্য। কোথাও রাখা বা পাঠানো হবে না, ফাইলে নয়, সহকারীর কাছেও নয়।  Checked on this PC only, never stored or sent.' 48 9.5 -Muted)

    $chkNoPassword = Add-Check 'আমার অ্যাকাউন্টে পাসওয়ার্ড নেই / PIN বা Microsoft অ্যাকাউন্ট' `
        'তাহলে পাসওয়ার্ডের ঘর খালি থাকবে, আর নিচের সম্মতির ঘরে টিক দেওয়াই আপনার প্রমাণ। No password, PIN only, or a Microsoft account.'
    $chkNoPassword.Add_CheckedChanged({
        $txtPassword.Enabled = -not $chkNoPassword.Checked
        $btnShow.Enabled = -not $chkNoPassword.Checked
        if ($chkNoPassword.Checked) { $txtPassword.Clear() }
    })

    $chkCommands = Add-Check 'সহকারীকে command চালাতে দেওয়া / Allow commands' `
        'বন্ধ থাকাই নিরাপদ, আর সেটাই স্বাভাবিক। চালু করলে সহকারী এই PC-তে যেকোনো command চালাতে পারবে — স্ক্রিন, মাউস, কিবোর্ড, ফাইলের জন্য এটা লাগে না। Off is the safe default.'

    $chkAutoStart = Add-Check 'Windows চালু হলে নিজে শুরু হবে / Start with Windows' `
        'চালু করলে Startup ফোল্ডারে সাধারণ একটা shortcut বসবে, জানালাটা চোখের সামনেই খুলবে, লুকানো কিছু নয়। যেকোনো সময় মুছে ফেলা যায়। A visible Startup shortcut, nothing hidden.'

    $chkKeepAwake = Add-Check 'PC-কে ঘুমাতে না দেওয়া / Keep this PC awake' `
        'PC ঘুমিয়ে গেলে বা স্ক্রিন লক হলে সহকারী কিছুই দেখতে পায় না। চালু করলে চার্জে থাকা অবস্থায় ঘুম আর স্ক্রিন-বন্ধ দুটোই বন্ধ হবে (বিদ্যুৎ একটু বেশি খরচ হবে)। Uninstall-এ আগের মতো করে দেওয়া যায়।'

    $chkConsent = Add-Check 'আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি' `
        'আমার সহকারী আমার Tailscale নেটওয়ার্ক দিয়ে এই PC-র স্ক্রিন দেখতে, মাউস-কিবোর্ড চালাতে আর ফাইল নিতে-দিতে পারবে। জানালা বন্ধ করলেই বা Pause করলেই সঙ্গে সঙ্গে বন্ধ। I own this PC and I am turning this on myself.'

    $lblError = Add-Label '' 52 10.5 -Bold
    $lblError.ForeColor = [System.Drawing.Color]::FromArgb(185, 28, 28)

    $btnSetup = New-Object System.Windows.Forms.Button
    $btnSetup.Text = 'সেটআপ করো  /  Set up'
    $btnSetup.Font = Get-UIFont 14 -Bold
    $btnSetup.BackColor = $script:Emerald
    $btnSetup.ForeColor = [System.Drawing.Color]::White
    $btnSetup.FlatStyle = 'Flat'
    $btnSetup.Location = New-Object System.Drawing.Point($left, $script:Y)
    $btnSetup.Size = New-Object System.Drawing.Size(420, 54)
    $form.Controls.Add($btnSetup)

    $btnCancel = New-Object System.Windows.Forms.Button
    $btnCancel.Text = 'বাতিল / Cancel'
    $btnCancel.Font = Get-UIFont 11
    $btnCancel.Location = New-Object System.Drawing.Point(460, $script:Y)
    $btnCancel.Size = New-Object System.Drawing.Size(220, 54)
    $btnCancel.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
    $form.Controls.Add($btnCancel)
    $form.CancelButton = $btnCancel
    $form.AcceptButton = $btnSetup

    $script:SetupChoices = $null
    $btnSetup.Add_Click({
        $lblError.Text = ''
        if (-not $txtDevice.Text.Trim()) {
            $lblError.Text = 'PC-র একটা নাম দিন। / Please name this PC.'; return
        }
        if (-not $txtUser.Text.Trim()) {
            $lblError.Text = 'Windows username দিন। / Please enter the Windows username.'; return
        }
        if (-not $chkConsent.Checked) {
            $lblError.Text = 'আগে সম্মতির ঘরে টিক দিন — "আমি এই PC-র মালিক..."। / Please tick the consent box first.'; return
        }

        $verified = 'consent-checkbox'
        if (-not $chkNoPassword.Checked) {
            if (-not $txtPassword.Text) {
                $lblError.Text = 'পাসওয়ার্ড দিন, অথবা "আমার অ্যাকাউন্টে পাসওয়ার্ড নেই" ঘরে টিক দিন। / Enter the password, or tick the no-password box.'; return
            }
            $btnSetup.Enabled = $false
            $btnSetup.Text = 'যাচাই হচ্ছে... / Checking...'
            $form.Refresh()
            $plain = $txtPassword.Text
            try {
                $result = Test-OwnerPassword $txtUser.Text $plain
            } finally {
                # Its one job is done.  (.NET strings cannot be scrubbed
                # byte for byte; clearing the box and dropping every
                # reference is the honest best a form can do, and it was
                # never written anywhere.)
                $txtPassword.Clear()
                $plain = $null
                [GC]::Collect()
            }
            $btnSetup.Enabled = $true
            $btnSetup.Text = 'সেটআপ করো  /  Set up'

            if ($result -eq $false) {
                $lblError.Text = 'পাসওয়ার্ড মিলল না, তাই সেটআপ এগোল না। আবার দেখে লিখুন। PIN বা Microsoft অ্যাকাউন্ট হলে উপরের ওই ঘরে টিক দিন। / That password did not match, so nothing was set up.'
                return
            }
            if ($null -eq $result) {
                $lblError.Text = 'Windows এইভাবে যাচাই করতে পারল না (PIN / Microsoft অ্যাকাউন্টে এমন হয়)। "আমার অ্যাকাউন্টে পাসওয়ার্ড নেই" ঘরে টিক দিয়ে আবার চাপ দিন। / Windows could not check it this way; tick the no-password box.'
                return
            }
            $verified = 'windows-password'
        }

        $script:SetupChoices = @{
            DeviceName    = $txtDevice.Text.Trim()
            UserName      = $txtUser.Text.Trim()
            AllowCommands = [bool]$chkCommands.Checked
            AutoStart     = [bool]$chkAutoStart.Checked
            KeepAwake     = [bool]$chkKeepAwake.Checked
            VerifiedBy    = $verified
            # Deliberately no password in here.  Ever.
        }
        $form.DialogResult = [System.Windows.Forms.DialogResult]::OK
        $form.Close()
    })

    $answer = $form.ShowDialog()
    $txtPassword.Clear()
    $form.Dispose()
    if ($answer -ne [System.Windows.Forms.DialogResult]::OK) { return $null }
    return $script:SetupChoices
}

function Show-FinalWindow([string]$DeviceName, [string]$Ip, [string]$Code) {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Techseba Bridge - হয়ে গেছে / Ready'
    $form.Size = New-Object System.Drawing.Size(640, 520)
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = $script:Paper
    $form.Font = Get-UIFont 11
    $form.TopMost = $true

    function Add-Line([string]$Text, [int]$Top, [int]$Height, [float]$Size,
                      [switch]$Bold, [switch]$Muted, [switch]$Emerald) {
        $label = New-Object System.Windows.Forms.Label
        $label.Text = $Text
        $label.Font = Get-UIFont $Size -Bold:$Bold
        $label.TextAlign = 'MiddleCenter'
        if ($Muted) { $label.ForeColor = $script:Muted }
        if ($Emerald) { $label.ForeColor = $script:EmeraldDark }
        $label.Location = New-Object System.Drawing.Point(24, $Top)
        $label.Size = New-Object System.Drawing.Size(576, $Height)
        $form.Controls.Add($label)
        return $label
    }

    [void](Add-Line 'হয়ে গেছে!  /  All set up' 20 42 19 -Bold -Emerald)
    [void](Add-Line 'Ido-কে এই দুটো দিন — আর কিছু লাগবে না।' 68 30 12)
    [void](Add-Line 'Tailscale IP' 112 24 10 -Muted)
    [void](Add-Line $Ip 136 46 24 -Bold)
    [void](Add-Line 'Pairing code  (১০ মিনিট, একবারই কাজ করবে)' 192 24 10 -Muted)
    if ($Code) {
        [void](Add-Line $Code 216 58 32 -Bold -Emerald)
    } else {
        [void](Add-Line 'কোডটা কালো Techseba Bridge জানালায় বড় করে লেখা আছে।' 216 58 12 -Bold)
    }
    [void](Add-Line 'কালো জানালাটা খোলা রাখুন — ওটা বন্ধ করলেই সহকারীর ঢোকা বন্ধ। Desktop-এ Start / Pair / Pause / Resume আছে।' 286 56 10.5 -Muted)

    $btnCopy = New-Object System.Windows.Forms.Button
    $btnCopy.Text = 'Copy করো / Copy for Ido'
    $btnCopy.Font = Get-UIFont 13 -Bold
    $btnCopy.BackColor = $script:Emerald
    $btnCopy.ForeColor = [System.Drawing.Color]::White
    $btnCopy.FlatStyle = 'Flat'
    $btnCopy.Location = New-Object System.Drawing.Point(70, 360)
    $btnCopy.Size = New-Object System.Drawing.Size(300, 52)
    $btnCopy.Add_Click({
        $text = "Techseba Bridge`r`nPC: $DeviceName`r`nTailscale IP: $Ip`r`nPairing code: $Code"
        [System.Windows.Forms.Clipboard]::SetText($text)
        $btnCopy.Text = 'Copy হয়ে গেছে / Copied'
    })
    $form.Controls.Add($btnCopy)

    $btnClose = New-Object System.Windows.Forms.Button
    $btnClose.Text = 'বন্ধ করো / Close'
    $btnClose.Font = Get-UIFont 11
    $btnClose.Location = New-Object System.Drawing.Point(386, 360)
    $btnClose.Size = New-Object System.Drawing.Size(184, 52)
    $btnClose.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $form.Controls.Add($btnClose)
    [void]$form.ShowDialog()
    $form.Dispose()
}

# --------------------------------------------------------------------------
# Tailscale and Python: installed for you, official packages only
# --------------------------------------------------------------------------

function Install-WithWinget([string]$Id, [string]$Name, [string]$Scope = '') {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) { return $false }
    Write-Note "Installing $Name with winget ($Id). Windows may ask permission - please say Yes."
    $arguments = @('install', '--id', $Id, '-e', '--accept-source-agreements',
                   '--accept-package-agreements')
    if ($Scope) { $arguments += @('--scope', $Scope) }
    & winget @arguments
    if ($LASTEXITCODE -ne 0 -and $Scope) {
        Write-Note "That scope did not work; trying the normal way."
        & winget install --id $Id -e --accept-source-agreements --accept-package-agreements
    }
    Update-PathFromRegistry
    return ($LASTEXITCODE -eq 0)
}

function Get-TailscaleExe {
    $command = Get-Command tailscale -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    foreach ($folder in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($folder) {
            $path = Join-Path $folder 'Tailscale\tailscale.exe'
            if (Test-Path $path) { return $path }
        }
    }
    return $null
}

function Test-TailnetIp([string]$Value) {
    $parts = $Value.Trim() -split '\.'
    if ($parts.Count -ne 4) { return $false }
    $numbers = @()
    foreach ($part in $parts) {
        $n = 0
        if (-not [int]::TryParse($part, [ref]$n)) { return $false }
        $numbers += $n
    }
    return ($numbers[0] -eq 100 -and $numbers[1] -ge 64 -and $numbers[1] -le 127)
}

function Get-TailscaleIp {
    $exe = Get-TailscaleExe
    if ($exe) {
        try {
            foreach ($line in (& $exe ip -4 2>$null)) {
                if (Test-TailnetIp "$line") { return "$line".Trim() }
            }
        } catch { }
    }
    try {
        foreach ($address in (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue)) {
            if (Test-TailnetIp $address.IPAddress) { return $address.IPAddress }
        }
    } catch { }
    return $null
}

function Ensure-Tailscale {
    Write-Step 'Tailscale (your private network - this is what keeps the PC off the internet)'
    $ip = Get-TailscaleIp
    if ($ip) { Write-Note "Already connected: $ip"; return $ip }

    if (-not (Get-TailscaleExe)) {
        if (-not (Install-WithWinget 'Tailscale.Tailscale' 'Tailscale')) {
            Write-Note 'winget is not available, so the official download page will open.'
            Start-Process 'https://tailscale.com/download'
            [void](Show-Message "Tailscale-এর অফিসিয়াল পেজ খুলেছে। Windows-এরটা নামিয়ে ইনস্টল করুন, তারপর এখানে OK চাপুন।`n`nInstall Tailscale from the official page that just opened, then press OK here.")
        }
    }

    while (-not ($ip = Get-TailscaleIp)) {
        # Tailscale's own window, Tailscale's own sign-in.  We never see it.
        $gui = Join-Path $env:ProgramFiles 'Tailscale\tailscale-ipn.exe'
        if (Test-Path $gui) { Start-Process $gui }
        elseif (Get-TailscaleExe) { Start-Process (Get-TailscaleExe) -ArgumentList 'up' }
        $answer = Show-Message ("এবার Tailscale-এর নিজের জানালায় লগইন করুন — একই অ্যাকাউন্টে, যেটাতে আপনার সহকারী আছে। অন্য অ্যাকাউন্ট হলে সহকারী এই PC দেখতেই পাবে না।`n`n" +
            "লগইন হয়ে Connected দেখালে এখানে OK চাপুন।`n`n" +
            "Sign in to Tailscale in Tailscale's own window, with the SAME account your assistant is on, then press OK. Cancel stops the setup.") `
            'Techseba Bridge - Tailscale' 'OKCancel'
        if ($answer -ne [System.Windows.Forms.DialogResult]::OK) {
            throw 'Setup stopped: Tailscale is not signed in yet. Run the installer again any time.'
        }
        # Give the service a moment to get its address.
        foreach ($attempt in 1..15) {
            $ip = Get-TailscaleIp
            if ($ip) { break }
            Start-Sleep -Seconds 2
        }
        if (-not $ip) {
            Write-Note 'Still no Tailscale address. Is Tailscale showing Connected?'
        }
    }
    Write-Note "Connected: $ip"
    return $ip
}

function Find-Python {
    $candidates = @()
    foreach ($version in '313', '312', '311', '310') {
        $candidates += Join-Path $env:LOCALAPPDATA "Programs\Python\Python$version\python.exe"
        $candidates += Join-Path $env:ProgramFiles "Python$version\python.exe"
    }
    foreach ($name in 'python', 'python3') {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command -and $command.Source -notlike '*\WindowsApps\*') {
            $candidates += $command.Source
        }
    }
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (-not ($candidate -and (Test-Path $candidate))) { continue }
        try {
            $version = & $candidate -c 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])' 2>$null
            if ([int]$version -ge 310) { return $candidate }
        } catch { }
    }
    return $null
}

function Ensure-Python {
    Write-Step 'Python (runs the bridge; nothing else is downloaded)'
    $python = Find-Python
    if ($python) { Write-Note "Found: $python"; return $python }

    [void](Install-WithWinget 'Python.Python.3.12' 'Python 3.12' 'user')
    $python = Find-Python
    while (-not $python) {
        Start-Process 'https://www.python.org/downloads/'
        $answer = Show-Message ("Python-এর অফিসিয়াল পেজ খুলেছে। Python 3.12 নামিয়ে ইনস্টল করুন — ইনস্টলের প্রথম পর্দায় 'Add python.exe to PATH' ঘরে টিক দিতে ভুলবেন না। তারপর এখানে OK চাপুন।`n`n" +
            "Install Python 3.12 from the official page (tick 'Add python.exe to PATH'), then press OK.") `
            'Techseba Bridge - Python' 'OKCancel'
        if ($answer -ne [System.Windows.Forms.DialogResult]::OK) {
            throw 'Setup stopped: Python is not installed yet. Run the installer again any time.'
        }
        Update-PathFromRegistry
        $python = Find-Python
    }
    Write-Note "Installed: $python"
    return $python
}

# --------------------------------------------------------------------------
# Files, shortcuts, power
# --------------------------------------------------------------------------

function Find-AgentSource {
    $places = @(
        (Join-Path $PSScriptRoot '..\agent\techseba_bridge_agent.py'),
        (Join-Path $PSScriptRoot 'techseba_bridge_agent.py'),
        (Join-Path $PSScriptRoot 'agent\techseba_bridge_agent.py')
    )
    foreach ($place in $places) {
        if (Test-Path $place) { return (Resolve-Path $place).Path }
    }
    return $null
}

function Find-AgentExe {
    foreach ($place in @((Join-Path $PSScriptRoot 'techseba-bridge-agent.exe'),
                         (Join-Path $PSScriptRoot '..\dist\techseba-bridge-agent.exe'))) {
        if (Test-Path $place) { return (Resolve-Path $place).Path }
    }
    return $null
}

function New-BridgeShortcut([string]$Path, [string]$Action, [string]$Description) {
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $control = Join-Path $InstallDir 'TechsebaBridge-Control.ps1'
    $shortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -STA -File `"$control`" -Action $Action -Port $Port"
    $shortcut.WorkingDirectory = $InstallDir
    $shortcut.Description = $Description
    $shortcut.Save()
}

function Get-PowerSettingSeconds([string]$SubGroup, [string]$Setting) {
    try {
        $output = & powercfg /query SCHEME_CURRENT $SubGroup $Setting 2>$null
        foreach ($line in $output) {
            if ($line -match 'Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)') {
                return [Convert]::ToInt32($Matches[1], 16)
            }
        }
    } catch { }
    return $null
}

function Set-KeepAwake {
    # Remember what it was, so Uninstall can put it back.  On a non-English
    # Windows the query text differs and we simply record nothing.
    $before = @{
        monitor_seconds = Get-PowerSettingSeconds 'SUB_VIDEO' 'VIDEOIDLE'
        sleep_seconds   = Get-PowerSettingSeconds 'SUB_SLEEP' 'STANDBYIDLE'
    }
    & powercfg /change monitor-timeout-ac 0
    & powercfg /change standby-timeout-ac 0
    Write-Note 'On mains power this PC will no longer sleep or turn the screen off.'
    Write-Note 'Locking the screen (Win+L) still hides everything - that is Windows, and it is right.'
    return $before
}

function Ensure-FirewallRule {
    Write-Step "Windows Firewall (only your Tailscale devices, port $Port)"
    if (Test-Admin) {
        Add-BridgeFirewallRule
        Write-Note "Rule added: $RuleName"
        return $true
    }
    Write-Note 'Windows will now ask permission once, for this one firewall rule. Please say Yes.'
    try {
        Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
            '-FirewallOnly', '-Port', "$Port") | Out-Null
        # Ask Windows, rather than trusting an exit code across elevation.
        if (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue) {
            Write-Note "Rule added: $RuleName"
            return $true
        }
    } catch {
        Write-Note 'Permission was not given, so no rule was added.'
    }
    Write-Host '    No problem: when the bridge starts, Windows may show its own firewall' -ForegroundColor Yellow
    Write-Host '    question about Python. Choose "Allow access". The bridge itself still' -ForegroundColor Yellow
    Write-Host '    listens only on your Tailscale address and refuses everyone else.' -ForegroundColor Yellow
    return $false
}

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

Write-Host ''
Write-Host '  Techseba Bridge' -ForegroundColor Green
Write-Host '  One form, then everything itself. No VNC, no SSH key, no proxy, no forwarder.'
Write-Host '  ফর্মটা খুলছে...'

$choices = Show-SetupForm
if (-not $choices) {
    Write-Host 'Cancelled. Nothing was changed on this PC.'
    exit 0
}

$ip = Ensure-Tailscale

$agentExe = Find-AgentExe
$agentSource = Find-AgentSource
if (-not $agentExe -and -not $agentSource) {
    throw ("Could not find the agent (agent\techseba_bridge_agent.py) next to this installer.`n" +
           'Please unzip the whole Techseba Bridge folder and run Install.bat from inside it.')
}
$python = $null
if ($agentExe) {
    Write-Step 'Bridge program (ready-made .exe, so Python is not needed)'
} else {
    $python = Ensure-Python
}

Write-Step 'Copying the bridge and saving your choices'
New-Item -ItemType Directory -Force -Path $InstallDir, $StateDir | Out-Null
if ($agentExe) {
    Copy-Item $agentExe (Join-Path $InstallDir 'techseba-bridge-agent.exe') -Force
} else {
    Copy-Item $agentSource (Join-Path $InstallDir 'techseba_bridge_agent.py') -Force
    Set-Content -Path (Join-Path $InstallDir 'python-path.txt') -Value $python -Encoding UTF8
}
Copy-Item (Join-Path $PSScriptRoot 'TechsebaBridge-Control.ps1') $InstallDir -Force
foreach ($extra in 'Uninstall.ps1', 'Uninstall.bat') {
    $source = Join-Path $PSScriptRoot $extra
    if (Test-Path $source) { Copy-Item $source $InstallDir -Force }
}

# config.json: merge, never clobber.  Device name and username are plain
# information; the password is not here and never was.
$configPath = Join-Path $StateDir 'config.json'
$config = @{}
if (Test-Path $configPath) {
    try {
        (Get-Content $configPath -Raw | ConvertFrom-Json).PSObject.Properties |
            ForEach-Object { $config[$_.Name] = $_.Value }
    } catch { Write-Note 'Old config.json could not be read; writing a fresh one.' }
}
$config['allow_commands']  = [bool]$choices.AllowCommands
$config['device_name']     = $choices.DeviceName
$config['owner_username']  = $choices.UserName
$config | ConvertTo-Json | Set-Content -Path $configPath -Encoding UTF8
Write-Note ("Commands: " + $(if ($choices.AllowCommands) { 'ALLOWED (you ticked it)' } else { 'off' }))
Write-Note "Config: $configPath"

$powerBefore = $null
if ($choices.KeepAwake) {
    Write-Step 'Keeping this PC awake'
    $powerBefore = Set-KeepAwake
}

Write-Step 'Desktop shortcuts'
$desktop = [Environment]::GetFolderPath('Desktop')
New-BridgeShortcut (Join-Path $desktop 'Techseba Bridge - Start.lnk')  'Start'  'Start Techseba Bridge (visible window; close it to stop access)'
New-BridgeShortcut (Join-Path $desktop 'Techseba Bridge - Pair.lnk')   'Pair'   'Show a new pairing code (the old client is revoked)'
New-BridgeShortcut (Join-Path $desktop 'Techseba Bridge - Pause.lnk')  'Pause'  'Pause Techseba Bridge at once'
New-BridgeShortcut (Join-Path $desktop 'Techseba Bridge - Resume.lnk') 'Resume' 'Allow Techseba Bridge again'
Write-Note 'Start / Pair / Pause / Resume are on your desktop.'

$startupShortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.lnk'
if ($choices.AutoStart) {
    New-BridgeShortcut $startupShortcut 'Start' 'Techseba Bridge, started with Windows because the owner asked for it'
    Write-Note "It will start with Windows, visibly: $startupShortcut"
} elseif (Test-Path $startupShortcut) {
    Remove-Item $startupShortcut -Force
    Write-Note 'Removed the old start-with-Windows shortcut (you did not tick it).'
}

$firewallAdded = Ensure-FirewallRule

# What we did, so Uninstall can undo exactly that.  No secrets in here.
@{
    installed_at   = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK')
    port           = $Port
    device_name    = $choices.DeviceName
    owner_username = $choices.UserName
    verified_by    = $choices.VerifiedBy
    allow_commands = [bool]$choices.AllowCommands
    auto_start     = [bool]$choices.AutoStart
    keep_awake     = [bool]$choices.KeepAwake
    power_before   = $powerBefore
    firewall_rule  = [bool]$firewallAdded
    python         = $python
} | ConvertTo-Json -Depth 4 |
    Set-Content -Path (Join-Path $InstallDir 'install.json') -Encoding UTF8

Write-Step 'Starting the bridge and getting your pairing code'
$codeFile = Join-Path $env:TEMP ("techseba-bridge-code-" + [Guid]::NewGuid().ToString('N') + '.txt')
$control = Join-Path $InstallDir 'TechsebaBridge-Control.ps1'
Start-Process powershell.exe -ArgumentList @(
    '-NoProfile', '-ExecutionPolicy', 'Bypass', '-STA', '-File', "`"$control`"",
    '-Action', 'Pair', '-Port', "$Port", '-CodeFile', "`"$codeFile`"")

$code = ''
foreach ($attempt in 1..60) {
    if (Test-Path $codeFile) {
        $code = (Get-Content $codeFile -Raw).Trim()
        Remove-Item $codeFile -Force -ErrorAction SilentlyContinue
        if ($code) { break }
    }
    Start-Sleep -Milliseconds 500
}
if (Test-Path $codeFile) { Remove-Item $codeFile -Force -ErrorAction SilentlyContinue }

# The address may have settled only just now.
$settled = Get-TailscaleIp
if ($settled) { $ip = $settled }

Write-Host ''
Write-Host "  Tailscale IP : $ip" -ForegroundColor Green
if ($code) { Write-Host "  Pairing code : $code   (10 minutes, once)" -ForegroundColor Green }
else { Write-Host '  Pairing code : in the black Techseba Bridge window' -ForegroundColor Yellow }
Write-Host '  Give these two to Ido. Keep the black window open.'
Write-Host ''

Show-FinalWindow $choices.DeviceName $ip $code
