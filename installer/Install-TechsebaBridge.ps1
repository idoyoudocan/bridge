<#
.SYNOPSIS
    Techseba Bridge installer for Windows - one form, then everything itself.

.DESCRIPTION
    For the owner of this PC.  Double-click Install.bat, fill in ONE form
    (PC name, your AI assistant's name if you like, Windows username,
    a few clear choices - no password anywhere), press "Set up", sign in to
    Tailscale in Tailscale's own window, and give the pairing code to your
    AI assistant.  That is the whole job.

    Three steps, shown on every window:  1 the form, 2 Tailscale, 3 the code.

    Nothing has to be set up by hand: no VNC, no SSH key, no forwarder, no
    proxy, no port forwarding.  This installer installs Tailscale and Python
    if they are missing (official packages only, through winget), copies the
    agent and its app window, makes the one shortcut, adds a firewall rule
    that only your own Tailscale network can use, and starts the bridge
    showing a pairing code.

    One app afterwards, not a black window
    --------------------------------------
    Setup leaves ONE shortcut, "Techseba Bridge", on the desktop and in the
    Start menu: the Tkinter app in app\, copied next to the agent and opened
    with pythonw.exe, so no console appears behind it.  Start, stop, pause,
    a new pairing code, permissions, the log, autostart, updates and
    uninstall all live in that one window.  The old Start / Pair / Pause /
    Resume PowerShell shortcuts are not made any more, and an earlier
    install's are removed by name - a black terminal is no place to send an
    ordinary person.  TechsebaBridge-Control.ps1 itself stays in the install
    folder for anyone who wants it; nothing points at it.

    That is also why Python is no longer optional and a ready-made
    techseba-bridge-agent.exe is no longer used here: the app window is
    Python (Tkinter) and expects techseba_bridge_agent.py beside it, so an
    .exe-only install would leave a bridge with no window to control it
    from.  Python without Tkinter is said plainly, with the python.org fix,
    never installed around.

    Who starts the agent at the end, and why it is this installer: success
    here means PROVED (below), and only the installer holds the code file
    that proves the code in the big final window is real.  It starts the
    agent directly - pythonw.exe, no console, its banner (which carries the
    code) written to no log anywhere - proves it, shows the code big with a
    Copy button, and when that window closes it opens the app with --start.
    The app recognises the already-running agent (runtime.json / /health)
    and simply shows it: --start means "make sure it is running", never
    "restart it", so the code the owner just sent stays alive.

    Honest success, learned the hard way
    -------------------------------------
    On the very first real setup, port 8765 was already held by another
    program.  The old installer saw "something is listening", never got a
    pairing code, and still showed an "all done" window with an empty Copy
    button.  Never again:

    * Before anything else the port is checked properly: who is listening
      (process name and PID when Windows will say), and GET /health to tell
      our own Bridge ({"name":"techseba-bridge"}) from a stranger.  A
      stranger means a clear Bengali window naming it, with real choices -
      close that window and look again, use the next free port, or cancel.
      The chosen port then goes everywhere: the app shortcut, firewall,
      config.json, install.json, the final window and the copied text
      ("Address: IP:PORT", always with the port).
    * "Done" is shown only when it is PROVED: the agent wrote the pairing
      code to the code file we asked for (--code-file, which it writes only
      after a successful bind; no scraping the console), AND /health on the
      Tailscale address answers name=techseba-bridge with pairing_open=true.
      Anything less is a plain Bengali error window with a way to try again.
      There is no final window without a real code in it.

    No password, on purpose
    -----------------------
    There is no PC password box in this form, and that is deliberate.  The
    bridge runs inside your already signed-in Windows session, so remote
    access never needed your Windows password.  An earlier version asked
    for it only as proof the owner was sitting at the PC - and on the very
    first real setup Windows rejected the owner's CORRECT password (PIN /
    Microsoft accounts do that), while leaving it out worked.  So the box
    is gone, at the owner's word.  Nothing got weaker: the real locks were
    always your own Tailscale network (this PC is never on the public
    internet) plus the one-time pairing code, then a 256-bit token - and
    the explicit "I own this PC" consent box, which setup will not pass
    without.  If Windows itself needs permission (the firewall rule), it
    asks in Windows' own window; this installer never sees a password.

    Tailscale sign-in happens only in Tailscale's own window - this installer
    never asks for, sees or could use your Tailscale password.

    Bengali where Bengali works
    ---------------------------
    Every window is Bengali first, in Nirmala UI (the Bengali font Windows
    ships), so conjuncts shape properly.  The classic black console cannot
    shape Bengali at all, so this console speaks English only, and no bridge
    console is opened at all any more: the agent runs behind the app window,
    which is where its state, its log and its Stop button are.  No registry
    font hacks.

    Smart App Control / the internet mark
    -------------------------------------
    A ZIP downloaded from the internet carries a mark (Zone.Identifier) on
    everything inside it, and Smart App Control may refuse Install.bat
    before a single line of this file can run - so no code here can fix that
    first click, and this installer deliberately does NOT unblock files
    behind your back, weaken Smart App Control, or offer a "paste this
    one-liner" detour: a script run that way is the same unsigned code with
    the same warnings, only harder to read first.  The honest fix is in the
    guide (SETUP.md): right-click the ZIP > Properties > Unblock, then
    extract again.  Smart App Control stays on.  The real long-term fix is
    a code-signing certificate.  All this script does is notice the mark
    and explain it, in case a later window is refused.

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

function Write-Utf8NoBom([string]$Path, [string]$Text) {
    # UTF-8 WITHOUT a BOM, learned on the first real Windows PC (0.4.2).
    # Windows PowerShell 5.1's "Set-Content -Encoding UTF8" always writes
    # a byte-order mark, and Python's json.loads refuses a BOM
    # ("Unexpected UTF-8 BOM") - so the config.json this installer wrote
    # was silently ignored by the agent at startup (the owner's chosen
    # commands, name and port lost) and every permission switch then
    # failed with "config.json is not valid JSON".  The Python side now
    # reads utf-8-sig too, so an old BOM file heals itself; nothing new
    # is written with one.  (This .ps1 file itself KEEPS its BOM on
    # purpose: PowerShell 5.1 reads a BOM-less script as the legacy code
    # page, and the Bengali windows would break.  Scripts want the BOM;
    # JSON must never have it.)  Reads here say -Encoding UTF8 for the
    # same reason: a BOM-less config with Bengali names must not be read
    # back as the legacy code page.
    [System.IO.File]::WriteAllText($Path, $Text,
        (New-Object System.Text.UTF8Encoding($false)))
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

function Test-MarkOfTheWeb([string]$Path) {
    # The "this came from the internet" mark.  We only ever LOOK at it, so
    # we can explain a Windows refusal in plain words.  Removing it is the
    # owner's own click (ZIP > Properties > Unblock), never ours.
    if (-not $Path -or -not (Test-Path $Path)) { return $false }
    try {
        return [bool](Get-Item -Path $Path -Stream 'Zone.Identifier' -ErrorAction SilentlyContinue)
    } catch {
        return $false
    }
}

# --------------------------------------------------------------------------
# The look: Techseba emerald, white cards with room to breathe, big buttons.
# WinForms has no rounded corners or shadows worth faking; what it can do
# honestly is colour, space, measured text (nothing clipped) and clear steps.
# --------------------------------------------------------------------------

$script:Emerald      = [System.Drawing.Color]::FromArgb(4, 120, 87)     # #047857
$script:EmeraldDark  = [System.Drawing.Color]::FromArgb(6, 78, 59)      # #064E3B
$script:EmeraldPale  = [System.Drawing.Color]::FromArgb(209, 250, 229)  # #D1FAE5
$script:EmeraldWash  = [System.Drawing.Color]::FromArgb(236, 253, 245)  # #ECFDF5
$script:Ink          = [System.Drawing.Color]::FromArgb(23, 33, 29)
$script:Muted        = [System.Drawing.Color]::FromArgb(92, 104, 99)
$script:Paper        = [System.Drawing.Color]::FromArgb(243, 247, 245)
$script:CardEdge     = [System.Drawing.Color]::FromArgb(214, 226, 220)
$script:Danger       = [System.Drawing.Color]::FromArgb(185, 28, 28)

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

function Get-MonoFont([float]$Size = 14, [switch]$Bold) {
    # Codes and addresses only (Latin letters and digits): a fixed-width
    # font makes a pairing code far easier to read out and type.
    $style = [System.Drawing.FontStyle]::Regular
    if ($Bold) { $style = [System.Drawing.FontStyle]::Bold }
    return New-Object System.Drawing.Font('Consolas', $Size, $style)
}

function Get-TextHeight([string]$Text, $Font, [int]$Width) {
    # Measure, never guess: Bengali lines are taller than they look, and a
    # clipped sentence is exactly the kind of small breakage owners find.
    if (-not $Text) { return 0 }
    $size = [System.Windows.Forms.TextRenderer]::MeasureText(
        $Text, $Font, (New-Object System.Drawing.Size($Width, 4000)),
        [System.Windows.Forms.TextFormatFlags]::WordBreak)
    return ($size.Height + 6)
}

function New-BridgeForm([string]$Title, [int]$Width, [int]$Height) {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = $Title
    $form.ClientSize = New-Object System.Drawing.Size($Width, $Height)
    $form.StartPosition = 'CenterScreen'
    $form.BackColor = $script:Paper
    $form.ForeColor = $script:Ink
    $form.Font = Get-UIFont 11
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    return $form
}

function Add-BrandBand($Form, [int]$Width, [string]$Subtitle, [int]$Height = 92) {
    $band = New-Object System.Windows.Forms.Panel
    $band.Location = New-Object System.Drawing.Point(0, 0)
    $band.Size = New-Object System.Drawing.Size($Width, $Height)
    $band.BackColor = $script:EmeraldDark

    $brand = New-Object System.Windows.Forms.Label
    $brand.Text = 'TECHSEBA'
    $brand.Font = Get-UIFont 9 -Bold
    $brand.ForeColor = [System.Drawing.Color]::FromArgb(110, 231, 183)
    $brand.Location = New-Object System.Drawing.Point(28, 12)
    $brand.Size = New-Object System.Drawing.Size(($Width - 56), 18)
    $band.Controls.Add($brand)

    $heading = New-Object System.Windows.Forms.Label
    $heading.Text = 'Techseba Bridge'
    $heading.Font = Get-UIFont 20 -Bold
    $heading.ForeColor = [System.Drawing.Color]::White
    $heading.Location = New-Object System.Drawing.Point(26, 30)
    $heading.Size = New-Object System.Drawing.Size(($Width - 52), 36)
    $band.Controls.Add($heading)

    if ($Subtitle) {
        $sub = New-Object System.Windows.Forms.Label
        $sub.Text = $Subtitle
        $sub.Font = Get-UIFont 10.5
        $sub.ForeColor = $script:EmeraldPale
        $sub.Location = New-Object System.Drawing.Point(28, 66)
        $sub.Size = New-Object System.Drawing.Size(($Width - 56), 24)
        $band.Controls.Add($sub)
    }
    $Form.Controls.Add($band)
    return $Height
}

function Add-StepStrip($Form, [int]$Width, [int]$Top, [int]$Active) {
    # 1 form, 2 Tailscale, 3 code - the same three words on every window,
    # so the owner always knows where they are and how much is left.
    $strip = New-Object System.Windows.Forms.Panel
    $strip.Location = New-Object System.Drawing.Point(0, $Top)
    $strip.Size = New-Object System.Drawing.Size($Width, 50)
    $strip.BackColor = $script:EmeraldWash

    $labels = @('১   ফর্ম', '২   Tailscale', '৩   কোড')
    $gap = 14
    $side = 26
    $pillWidth = [int](($Width - (2 * $side) - (2 * $gap)) / 3)
    for ($i = 0; $i -lt 3; $i++) {
        $pill = New-Object System.Windows.Forms.Label
        $pill.Text = $labels[$i]
        $pill.TextAlign = 'MiddleCenter'
        $pill.Font = Get-UIFont 11 -Bold
        $pill.Location = New-Object System.Drawing.Point(
            ($side + $i * ($pillWidth + $gap)), 9)
        $pill.Size = New-Object System.Drawing.Size($pillWidth, 32)
        if (($i + 1) -eq $Active) {
            $pill.BackColor = $script:Emerald
            $pill.ForeColor = [System.Drawing.Color]::White
        } elseif (($i + 1) -lt $Active) {
            $pill.BackColor = $script:EmeraldPale
            $pill.ForeColor = $script:EmeraldDark
            $pill.Text = $labels[$i] + '   ✓'
        } else {
            $pill.BackColor = [System.Drawing.Color]::White
            $pill.ForeColor = $script:Muted
        }
        $strip.Controls.Add($pill)
    }
    $Form.Controls.Add($strip)
    return ($Top + 50)
}

function New-BridgeButton([string]$Text, [switch]$Primary, [float]$Size = 12) {
    $button = New-Object System.Windows.Forms.Button
    $button.Text = $Text
    $button.Font = Get-UIFont $Size -Bold:$Primary
    $button.FlatStyle = 'Flat'
    $button.Cursor = 'Hand'
    if ($Primary) {
        $button.BackColor = $script:Emerald
        $button.ForeColor = [System.Drawing.Color]::White
        $button.FlatAppearance.BorderColor = $script:EmeraldDark
    } else {
        $button.BackColor = [System.Drawing.Color]::White
        $button.ForeColor = $script:Ink
        $button.FlatAppearance.BorderColor = $script:CardEdge
    }
    $button.FlatAppearance.BorderSize = 1
    return $button
}

function Show-ChoiceWindow {
    <#
        One clear question, in Bengali, with big full-width choices - never a
        cryptic Yes/No box.  $Choices is a list of
        @{ Text = '...'; Value = '...'; Primary = $true } and the chosen
        Value comes back ('cancel' if the window is simply closed).
    #>
    param(
        [string]$Heading,
        [string]$Body,
        [array]$Choices,
        [string]$Title = 'Techseba Bridge',
        [int]$Step = 0,
        [switch]$Problem
    )
    $width = 620
    $side = 28
    $inner = $width - (2 * $side)
    $headingFont = Get-UIFont 15 -Bold
    $bodyFont = Get-UIFont 11.5
    $headingHeight = Get-TextHeight $Heading $headingFont $inner
    $bodyHeight = Get-TextHeight $Body $bodyFont $inner
    $top = 92
    if ($Step -gt 0) { $top += 50 }
    $height = $top + 26 + $headingHeight + 10 + $bodyHeight + 24 +
              ($Choices.Count * 62) + 18

    # A long receipt on a small laptop must scroll, never run off the
    # bottom of the screen with the buttons unreachable.
    $working = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea.Height
    if ($height -gt ($working - 30)) { $height = $working - 30 }
    $form = New-BridgeForm $Title $width $height
    $form.AutoScroll = $true
    $form.TopMost = $true
    $form.Tag = 'cancel'
    [void](Add-BrandBand $form $width 'আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।')
    $y = 92
    if ($Step -gt 0) { $y = Add-StepStrip $form $width $y $Step }
    $y += 26

    $headingLabel = New-Object System.Windows.Forms.Label
    $headingLabel.Text = $Heading
    $headingLabel.Font = $headingFont
    if ($Problem) { $headingLabel.ForeColor = $script:Danger }
    else { $headingLabel.ForeColor = $script:EmeraldDark }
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

    foreach ($choice in $Choices) {
        $button = New-BridgeButton $choice.Text -Primary:([bool]$choice.Primary) -Size 12.5
        $button.Location = New-Object System.Drawing.Point($side, $y)
        $button.Size = New-Object System.Drawing.Size($inner, 52)
        $value = [string]$choice.Value
        $button.Add_Click({ $form.Tag = $value; $form.Close() }.GetNewClosure())
        $form.Controls.Add($button)
        if ($choice.Primary) { $form.AcceptButton = $button }
        $y += 62
    }

    [void]$form.ShowDialog()
    $result = [string]$form.Tag
    $form.Dispose()
    return $result
}

# --------------------------------------------------------------------------
# Who is on the port, really?  (the first-setup lesson)
# --------------------------------------------------------------------------

function Get-BridgeHealth([string]$Address, [int]$PortNumber, [int]$TimeoutMs = 1500) {
    # GET /health, straight there: no system proxy (a 100.x Tailscale
    # address must never be sent to some office proxy), short timeout, and
    # $null for anything that is not a clean JSON answer.
    if (-not $Address) { return $null }
    $response = $null
    try {
        $request = [System.Net.WebRequest]::Create("http://${Address}:${PortNumber}/health")
        $request.Proxy = $null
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

function Test-IsOurBridge($Health) {
    return [bool]($Health -and $Health.name -eq 'techseba-bridge')
}

function Get-PortState([int]$PortNumber) {
    <#
        'free', 'ours' (a Techseba Bridge answered /health with its own
        name) or 'other' (somebody else is listening - named when Windows
        will tell us).  A listener alone proves nothing; that was the bug.
    #>
    $listeners = @()
    try {
        $listeners = @(Get-NetTCPConnection -LocalPort $PortNumber -State Listen `
                           -ErrorAction SilentlyContinue)
    } catch { }
    if ($listeners.Count -eq 0) {
        return @{ State = 'free'; Port = $PortNumber; ProcessName = ''; ProcessId = 0; Health = $null }
    }

    foreach ($listener in $listeners) {
        $address = [string]$listener.LocalAddress
        if ($address -eq '0.0.0.0' -or $address -eq '::' -or $address -eq '::1') {
            $address = '127.0.0.1'
        }
        if ($address -like '*:*') { continue }   # other IPv6: the bridge never binds it
        $health = Get-BridgeHealth $address $PortNumber 1200
        if (Test-IsOurBridge $health) {
            return @{ State = 'ours'; Port = $PortNumber; ProcessName = 'Techseba Bridge'
                      ProcessId = [int]$listener.OwningProcess; Health = $health }
        }
    }

    $first = $listeners[0]
    $name = ''
    try {
        $process = Get-Process -Id $first.OwningProcess -ErrorAction SilentlyContinue
        if ($process) { $name = [string]$process.ProcessName }
    } catch { }
    return @{ State = 'other'; Port = $PortNumber; ProcessName = $name
              ProcessId = [int]$first.OwningProcess; Health = $null }
}

function Find-FreePort([int]$From) {
    $taken = @()
    try {
        $taken = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
                   ForEach-Object { [int]$_.LocalPort })
    } catch { }
    for ($candidate = $From; $candidate -le ($From + 60); $candidate++) {
        if ($taken -notcontains $candidate) { return $candidate }
    }
    return 0
}

function Resolve-BridgePort([int]$Wanted, [int]$Step = 1) {
    <#
        A port we may really use, or $null if the owner cancelled.  We never
        close, kill or move somebody else's program: the owner chooses.
    #>
    while ($true) {
        $state = Get-PortState $Wanted
        if ($state.State -eq 'free') { return $Wanted }

        if ($state.State -eq 'ours') {
            $answer = Show-ChoiceWindow -Step $Step -Problem `
                -Heading 'Techseba Bridge আগেই চলছে' `
                -Body ("এই PC-তে Techseba Bridge আগেই চলছে (port $Wanted)। " +
                       "একসঙ্গে দুটো চালানো ঠিক হবে না — কোনটা আসল, সেটাই গুলিয়ে যাবে।`n`n" +
                       "নতুন করে সেটআপ করতে চাইলে আগে Techseba Bridge app-এর ভেতর থেকে Stop করুন, " +
                       "তারপর নিচের প্রথম বোতামে চাপ দিন। Bridge যেমন চলছে তেমনই রাখতে চাইলে বাতিল করুন।`n`n" +
                       "Techseba Bridge is already running on port $Wanted. Stop it in the app first, then look again.") `
                -Choices @(
                    @{ Text = 'App থেকে Stop করেছি — আবার দেখো'; Value = 'retry'; Primary = $true },
                    @{ Text = 'বাতিল / Cancel'; Value = 'cancel' }
                )
            if ($answer -ne 'retry') { return $null }
            continue
        }

        # Somebody else.  Name them if we can, and offer a real free port.
        $who = 'নাম জানা যায়নি এমন একটা প্রোগ্রাম'
        if ($state.ProcessName) {
            $who = "'$($state.ProcessName)' নামের প্রোগ্রামটা"
            if ($state.ProcessId) { $who += " (PID $($state.ProcessId))" }
        }
        $free = Find-FreePort ($Wanted + 1)
        $choices = @()
        if ($free) {
            $choices += @{ Text = "অন্য ফাঁকা port ব্যবহার করো — $free"; Value = 'other-port'; Primary = $true }
        }
        $choices += @{ Text = 'ওই জানালা বন্ধ করেছি — আবার দেখো'; Value = 'retry'; Primary = (-not $free) }
        $choices += @{ Text = 'বাতিল / Cancel'; Value = 'cancel' }

        $answer = Show-ChoiceWindow -Step $Step -Problem `
            -Heading "Port $Wanted অন্য প্রোগ্রাম ব্যবহার করছে" `
            -Body ("এটা Techseba Bridge নয়: $who এখন port $Wanted দখল করে আছে, " +
                   "তাই Bridge ওখানে চালু হতে পারবে না। আমরা ওই প্রোগ্রামটা বন্ধ করব না — সিদ্ধান্ত আপনার।`n`n" +
                   $(if ($free) { "সবচেয়ে সহজ হলো ফাঁকা port $free ব্যবহার করা। তাতে কিছুই বন্ধ করতে হবে না, আর ঠিকানার সঙ্গে port-টা সব জায়গায় লেখা থাকবে।`n`n" } else { '' }) +
                   "Port $Wanted is held by another program" +
                   $(if ($state.ProcessName) { " ($($state.ProcessName), PID $($state.ProcessId))" } else { '' }) +
                   ", not by Techseba Bridge.") `
            -Choices $choices
        if ($answer -eq 'other-port' -and $free) {
            $Wanted = $free
            continue          # look again, in case it was taken meanwhile
        }
        if ($answer -eq 'retry') { continue }
        return $null
    }
}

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
# Step 1: the one form.  Fixed band, fixed steps, cards that scroll, and
# the buttons always in sight at the bottom - on a small laptop too.
# --------------------------------------------------------------------------

function Show-SetupForm {
    $width = 740
    $working = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea.Height
    $height = [Math]::Min(860, [Math]::Max(580, $working - 40))
    $form = New-BridgeForm 'Techseba Bridge - সেটআপ / Set up' $width $height

    [void](Add-BrandBand $form $width 'আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।')
    $contentTop = Add-StepStrip $form $width 92 1
    $footerHeight = 122

    $scroll = New-Object System.Windows.Forms.Panel
    $scroll.Location = New-Object System.Drawing.Point(0, $contentTop)
    $scroll.Size = New-Object System.Drawing.Size($width, ($height - $contentTop - $footerHeight))
    $scroll.BackColor = $script:Paper
    $scroll.AutoScroll = $true
    $form.Controls.Add($scroll)

    # Cards: 26 in from the left, 676 wide, which still leaves a matching
    # gap on the right once Windows puts its scrollbar there.  20 between
    # cards, 22 of padding inside - room to breathe, nothing crowded.
    $ui = @{ Y = 22; Card = $null; Inner = $null; CardY = 0 }
    $cardWidth = 676
    $innerWidth = $cardWidth - 46          # 22 padding each side, + the edge

    function Add-Card([string]$Title, [string]$Note = '') {
        $outer = New-Object System.Windows.Forms.Panel
        $outer.Location = New-Object System.Drawing.Point(26, $ui.Y)
        $outer.Size = New-Object System.Drawing.Size($cardWidth, 100)
        $outer.BackColor = $script:CardEdge
        $inner = New-Object System.Windows.Forms.Panel
        $inner.Location = New-Object System.Drawing.Point(1, 1)
        $inner.Size = New-Object System.Drawing.Size(($cardWidth - 2), 98)
        $inner.BackColor = [System.Drawing.Color]::White
        $outer.Controls.Add($inner)
        $scroll.Controls.Add($outer)
        $ui.Card = $outer
        $ui.Inner = $inner
        $ui.CardY = 20

        $titleLabel = New-Object System.Windows.Forms.Label
        $titleLabel.Text = $Title
        $titleLabel.Font = Get-UIFont 13.5 -Bold
        $titleLabel.ForeColor = $script:EmeraldDark
        $titleLabel.Location = New-Object System.Drawing.Point(22, $ui.CardY)
        $titleLabel.Size = New-Object System.Drawing.Size($innerWidth, 30)
        $inner.Controls.Add($titleLabel)
        $ui.CardY += 38
        if ($Note) { [void](Add-CardText $Note 10.5 -Muted -Gap 14) }
    }

    function End-Card {
        $cardHeight = $ui.CardY + 8
        $ui.Card.Size = New-Object System.Drawing.Size($cardWidth, $cardHeight)
        $ui.Inner.Size = New-Object System.Drawing.Size(($cardWidth - 2), ($cardHeight - 2))
        $ui.Y += $cardHeight + 20
        $ui.Card = $null
        $ui.Inner = $null
    }

    function Add-CardText([string]$Text, [float]$Size = 11, [switch]$Bold,
                          [switch]$Muted, [int]$Gap = 8, [int]$Indent = 0) {
        $font = Get-UIFont $Size -Bold:$Bold
        $textWidth = $innerWidth - $Indent
        $textHeight = Get-TextHeight $Text $font $textWidth
        $label = New-Object System.Windows.Forms.Label
        $label.Text = $Text
        $label.Font = $font
        if ($Muted) { $label.ForeColor = $script:Muted }
        $label.Location = New-Object System.Drawing.Point((22 + $Indent), $ui.CardY)
        $label.Size = New-Object System.Drawing.Size($textWidth, $textHeight)
        $ui.Inner.Controls.Add($label)
        $ui.CardY += $textHeight + $Gap
        return $label
    }

    function Add-Field([string]$Label, [string]$Value = '', [int]$BoxWidth = 0) {
        [void](Add-CardText $Label 11 -Bold -Gap 5)
        if (-not $BoxWidth) { $BoxWidth = $innerWidth }
        $box = New-Object System.Windows.Forms.TextBox
        $box.Text = $Value
        $box.Font = Get-UIFont 12
        $box.BorderStyle = 'FixedSingle'
        $box.Location = New-Object System.Drawing.Point(22, $ui.CardY)
        $box.Size = New-Object System.Drawing.Size($BoxWidth, 34)
        $ui.Inner.Controls.Add($box)
        $ui.CardY += 34
        return $box
    }

    function Add-Check([string]$Text, [string]$Why, [bool]$Checked = $false) {
        $font = Get-UIFont 11.5 -Bold
        $checkHeight = [Math]::Max(30, (Get-TextHeight $Text $font ($innerWidth - 30)))
        $check = New-Object System.Windows.Forms.CheckBox
        $check.Text = $Text
        $check.Font = $font
        $check.Checked = $Checked
        $check.Cursor = 'Hand'
        $check.Location = New-Object System.Drawing.Point(22, $ui.CardY)
        $check.Size = New-Object System.Drawing.Size($innerWidth, $checkHeight)
        $ui.Inner.Controls.Add($check)
        $ui.CardY += $checkHeight + 2
        if ($Why) { [void](Add-CardText $Why 9.5 -Muted -Gap 16 -Indent 26) }
        else { $ui.CardY += 14 }
        return $check
    }

    # ---- card: what this is ------------------------------------------------
    Add-Card 'এই একটা ফর্মই সব' `
        'VNC, SSH key, proxy — কিছুই হাতে সাজাতে হবে না। সেটআপ বোতামে চাপ দিলে বাকি সব নিজে নিজে হবে; শুধু Tailscale-এর নিজের জানালায় নিজের অ্যাকাউন্টে লগইন করতে হবে। ওই পাসওয়ার্ড আমরা নিই না, নিতেও পারি না। এই ফর্মে PC-র পাসওয়ার্ডের ঘরও নেই — আসল তালা আপনার নিজের Tailscale আর একবারের pairing code।'
    End-Card

    # ---- card: this PC, and who it is for ----------------------------------
    Add-Card 'এই PC'
    $txtDevice = Add-Field 'PC-র নাম / Name of this PC' $env:COMPUTERNAME
    $ui.CardY += 16
    $txtUser = Add-Field 'Windows username' $env:USERNAME
    $ui.CardY += 16

    # Nobody's assistant has the same name.  The box is optional, the
    # example is only an example, and without it every window simply says
    # "your AI assistant".
    $txtAssistant = Add-Field 'আপনার AI সহকারীর নাম (না দিলেও চলবে) / Your AI assistant''s name (optional)'
    $assistantPlaceholder = 'যেমন: Ido'
    $txtAssistant.Text = $assistantPlaceholder
    $txtAssistant.ForeColor = $script:Muted
    $txtAssistant.Tag = 'placeholder'
    $txtAssistant.Add_GotFocus({
        if ($txtAssistant.Tag -eq 'placeholder') {
            $txtAssistant.Text = ''
            $txtAssistant.ForeColor = $script:Ink
            $txtAssistant.Tag = ''
        }
    })
    $txtAssistant.Add_LostFocus({
        if (-not $txtAssistant.Text.Trim()) {
            $txtAssistant.Text = $assistantPlaceholder
            $txtAssistant.ForeColor = $script:Muted
            $txtAssistant.Tag = 'placeholder'
        }
    })
    $ui.CardY += 6
    [void](Add-CardText 'নাম দিলে জানালা আর Copy করা লেখায় সেই নামটাই থাকবে। খালি রাখলে সব জায়গায় "আপনার AI সহকারী" লেখা থাকবে।' 9.5 -Muted -Gap 10)
    End-Card

    # ---- card: your choices -------------------------------------------------
    Add-Card 'আপনার পছন্দ' 'তিনটাই পরে বদলানো যায়। না বুঝলে যেমন আছে তেমনই রেখে দিন — সেটাই নিরাপদ।'
    $chkCommands = Add-Check 'সহকারীকে command চালাতে দেওয়া / Allow commands' `
        'বন্ধ থাকাই নিরাপদ, আর সেটাই স্বাভাবিক। চালু করলে সহকারী এই PC-তে যেকোনো command চালাতে পারবে — স্ক্রিন, মাউস, কিবোর্ড, ফাইলের জন্য এটা লাগে না। Off is the safe default.'
    $chkAutoStart = Add-Check 'Windows চালু হলে নিজে শুরু হবে / Start with Windows' `
        'চালু করলে Startup ফোল্ডারে সাধারণ একটা shortcut বসবে: Windows চালু হলে app-এর জানালাটাই চোখের সামনে খুলবে, Bridge চালু অবস্থায়, লুকানো কিছু নয়। App-এর ভেতর থেকেই বন্ধ করা যায়। A visible Startup shortcut, nothing hidden.'
    $chkKeepAwake = Add-Check 'PC-কে ঘুমাতে না দেওয়া / Keep this PC awake' `
        'PC ঘুমিয়ে গেলে বা স্ক্রিন লক হলে সহকারী কিছুই দেখতে পায় না। চালু করলে চার্জে থাকা অবস্থায় ঘুম আর স্ক্রিন-বন্ধ দুটোই বন্ধ হবে (বিদ্যুৎ একটু বেশি খরচ হবে)। Uninstall-এ আগের মতো করে দেওয়া যায়।'
    End-Card

    # ---- card: consent, on its own so it cannot be skimmed past -------------
    Add-Card 'আপনার সম্মতি'
    $chkConsent = Add-Check 'আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি' `
        'আমার সহকারী আমার Tailscale নেটওয়ার্ক দিয়ে এই PC-র স্ক্রিন দেখতে, মাউস-কিবোর্ড চালাতে আর ফাইল নিতে-দিতে পারবে। App-এর ভেতর থেকে Stop বা Pause করলেই সঙ্গে সঙ্গে বন্ধ। I own this PC and I am turning this on myself.'
    End-Card

    # A little air under the last card, so the scroll does not end abruptly.
    $spacer = New-Object System.Windows.Forms.Panel
    $spacer.Location = New-Object System.Drawing.Point(26, $ui.Y)
    $spacer.Size = New-Object System.Drawing.Size(10, 6)
    $spacer.BackColor = $script:Paper
    $scroll.Controls.Add($spacer)

    # ---- footer: the problem, in plain words, and the two buttons ----------
    $footer = New-Object System.Windows.Forms.Panel
    $footer.Location = New-Object System.Drawing.Point(0, ($height - $footerHeight))
    $footer.Size = New-Object System.Drawing.Size($width, $footerHeight)
    $footer.BackColor = [System.Drawing.Color]::White
    $form.Controls.Add($footer)

    $rule = New-Object System.Windows.Forms.Panel
    $rule.Location = New-Object System.Drawing.Point(0, 0)
    $rule.Size = New-Object System.Drawing.Size($width, 1)
    $rule.BackColor = $script:CardEdge
    $footer.Controls.Add($rule)

    $lblError = New-Object System.Windows.Forms.Label
    $lblError.Text = ''
    $lblError.Font = Get-UIFont 10.5 -Bold
    $lblError.ForeColor = $script:Danger
    $lblError.Location = New-Object System.Drawing.Point(26, 10)
    $lblError.Size = New-Object System.Drawing.Size(($width - 52), 40)
    $footer.Controls.Add($lblError)

    $btnSetup = New-BridgeButton 'সেটআপ করো  /  Set up' -Primary -Size 14
    $btnSetup.Location = New-Object System.Drawing.Point(26, 54)
    $btnSetup.Size = New-Object System.Drawing.Size(440, 56)
    $footer.Controls.Add($btnSetup)

    $btnCancel = New-BridgeButton 'বাতিল / Cancel' -Size 11.5
    $btnCancel.Location = New-Object System.Drawing.Point(482, 54)
    $btnCancel.Size = New-Object System.Drawing.Size(232, 56)
    $btnCancel.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
    $footer.Controls.Add($btnCancel)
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
            $lblError.Text = 'আগে নিচের সম্মতির ঘরে টিক দিন — "আমি এই PC-র মালিক..."। / Please tick the consent box first.'; return
        }

        # No password was asked for: the consent box above, your own
        # Tailscale network and the one-time pairing code are the locks.
        $verified = 'consent-checkbox'

        $assistantName = ''
        if ($txtAssistant.Tag -ne 'placeholder') {
            $assistantName = $txtAssistant.Text.Trim()
        }

        $script:SetupChoices = @{
            DeviceName    = $txtDevice.Text.Trim()
            UserName      = $txtUser.Text.Trim()
            AssistantName = $assistantName
            AllowCommands = [bool]$chkCommands.Checked
            AutoStart     = [bool]$chkAutoStart.Checked
            KeepAwake     = [bool]$chkKeepAwake.Checked
            VerifiedBy    = $verified
            # No password exists to put in here.  Ever.
        }
        $form.DialogResult = [System.Windows.Forms.DialogResult]::OK
        $form.Close()
    })

    $answer = $form.ShowDialog()
    $form.Dispose()
    if ($answer -ne [System.Windows.Forms.DialogResult]::OK) { return $null }
    return $script:SetupChoices
}

function Get-AssistantLabel([string]$AssistantName) {
    if ($AssistantName) { return $AssistantName }
    return 'আপনার AI সহকারী'
}

# --------------------------------------------------------------------------
# Step 3: the code, big, in this window.  Called only with a code the agent
# really wrote and a /health answer that really proved it - there is no
# version of this window without a code in it.
# --------------------------------------------------------------------------

function Show-FinalWindow {
    param(
        [string]$DeviceName,
        [string]$AssistantName,
        [string]$Ip,
        [int]$PortNumber,
        [string]$Code,
        # pythonw.exe was not there, so the app opens with a console
        # behind it.  Said here, where the owner is reading, not buried
        # in a console they were never meant to look at.
        [switch]$AppHasConsole
    )
    if (-not $Code) { throw 'Internal error: the final window must never open without a pairing code.' }

    $width = 640
    $side = 28
    $inner = $width - (2 * $side)
    $who = Get-AssistantLabel $AssistantName
    $address = "${Ip}:${PortNumber}"
    $until = (Get-Date).AddMinutes(10).ToString('h:mm tt')

    if ($AssistantName) {
        $intro = "নিচের লেখাটা $AssistantName-কে দিন — আর কিছু লাগবে না।"
    } else {
        $intro = 'নিচের লেখাটা আপনার AI সহকারীকে দিন — আর কিছু লাগবে না।'
    }
    $nextSteps = ("এরপর যা হবে: $who এই কোড দিয়ে একবার জোড়া লাগাবে, তারপর কোডটা নিজে থেকেই মরে যাবে। " +
                  'কোডটা পাঠিয়ে এই জানালা বন্ধ করলেই Techseba Bridge app-টা খুলবে — এরপর থেকে সব ওই একটা জানালাতেই: ' +
                  'চালু, বন্ধ, Pause, নতুন কোড, লগ। থামাতে চাইলে app-এর ভেতর থেকে Stop বা Pause করুন। ' +
                  'Desktop আর Start menu-তে একটাই "Techseba Bridge" আইকন আছে।')
    if ($AppHasConsole) {
        $nextSteps += (' একটা সৎ কথা: এই PC-র Python-এ pythonw.exe নেই, তাই app-এর পেছনে একটা কালো জানালা দেখা যাবে। ' +
                       'ওটা Bridge নয়, Python-এর নিজের জানালা; python.org থেকে Python আবার বসালে ওটা আর থাকবে না।')
    }

    $introFont = Get-UIFont 12.5
    $nextFont = Get-UIFont 10.5
    $introHeight = Get-TextHeight $intro $introFont $inner
    $nextHeight = Get-TextHeight $nextSteps $nextFont $inner
    # band 92 + steps 50 + 24 + heading 40 + intro + 18 + card 196 + 18
    # + next steps + 22 + buttons 56 + 26
    $height = 92 + 50 + 24 + 40 + $introHeight + 18 + 196 + 18 + $nextHeight + 22 + 56 + 26

    $form = New-BridgeForm 'Techseba Bridge - হয়ে গেছে / Ready' $width $height
    $form.TopMost = $true
    [void](Add-BrandBand $form $width 'আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।')
    $y = Add-StepStrip $form $width 92 3
    $y += 24

    function Add-Line([string]$Text, [int]$LineHeight, $Font, $Colour,
                      [string]$Align = 'MiddleCenter', [int]$Left = 28, [int]$LineWidth = 0) {
        if (-not $LineWidth) { $LineWidth = $inner }
        $label = New-Object System.Windows.Forms.Label
        $label.Text = $Text
        $label.Font = $Font
        $label.ForeColor = $Colour
        $label.TextAlign = $Align
        $label.Location = New-Object System.Drawing.Point($Left, $y)
        $label.Size = New-Object System.Drawing.Size($LineWidth, $LineHeight)
        $form.Controls.Add($label)
        return $label
    }

    [void](Add-Line 'হয়ে গেছে!  /  All set up' 40 (Get-UIFont 19 -Bold) $script:EmeraldDark)
    $y += 40
    [void](Add-Line $intro $introHeight $introFont $script:Ink)
    $y += $introHeight + 18

    # The card the owner is here for: address, then the code, very big.
    $cardTop = $y
    $outer = New-Object System.Windows.Forms.Panel
    $outer.Location = New-Object System.Drawing.Point($side, $cardTop)
    $outer.Size = New-Object System.Drawing.Size($inner, 196)
    $outer.BackColor = $script:CardEdge
    $card = New-Object System.Windows.Forms.Panel
    $card.Location = New-Object System.Drawing.Point(1, 1)
    $card.Size = New-Object System.Drawing.Size(($inner - 2), 194)
    $card.BackColor = [System.Drawing.Color]::White
    $outer.Controls.Add($card)
    $form.Controls.Add($outer)

    function Add-CardLine([string]$Text, [int]$Top, [int]$LineHeight, $Font, $Colour) {
        $label = New-Object System.Windows.Forms.Label
        $label.Text = $Text
        $label.Font = $Font
        $label.ForeColor = $Colour
        $label.TextAlign = 'MiddleCenter'
        $label.Location = New-Object System.Drawing.Point(16, $Top)
        $label.Size = New-Object System.Drawing.Size(($inner - 34), $LineHeight)
        $card.Controls.Add($label)
        return $label
    }

    [void](Add-CardLine 'ঠিকানা / Address (port-সহ)' 14 24 (Get-UIFont 10) $script:Muted)
    [void](Add-CardLine $address 38 38 (Get-MonoFont 19 -Bold) $script:Ink)
    [void](Add-CardLine 'Pairing code' 84 24 (Get-UIFont 10) $script:Muted)
    [void](Add-CardLine $Code 106 56 (Get-MonoFont 32 -Bold) $script:EmeraldDark)
    [void](Add-CardLine "১০ মিনিট চলবে (প্রায় $until পর্যন্ত), আর একবারই কাজ করবে।" 164 24 (Get-UIFont 10) $script:Muted)
    $y = $cardTop + 196 + 18

    [void](Add-Line $nextSteps $nextHeight $nextFont $script:Muted 'TopLeft')
    $y += $nextHeight + 22

    $btnCopy = New-BridgeButton 'Copy করো / Copy' -Primary -Size 13.5
    $btnCopy.Location = New-Object System.Drawing.Point($side, $y)
    $btnCopy.Size = New-Object System.Drawing.Size(356, 56)
    $btnCopy.Add_Click({
        $lines = @('Techseba Bridge', "PC: $DeviceName")
        if ($AssistantName) { $lines += "Assistant: $AssistantName" }
        $lines += "Address: $address"
        $lines += "Pairing code: $Code"
        $lines += 'The code works once, for 10 minutes.'
        [System.Windows.Forms.Clipboard]::SetText($lines -join "`r`n")
        $btnCopy.Text = 'Copy হয়ে গেছে ✓ / Copied'
    })
    $form.Controls.Add($btnCopy)

    $btnClose = New-BridgeButton 'বন্ধ করো / Close' -Size 11.5
    $btnClose.Location = New-Object System.Drawing.Point(($side + 372), $y)
    $btnClose.Size = New-Object System.Drawing.Size(($inner - 372), 56)
    $btnClose.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $form.Controls.Add($btnClose)
    $form.AcceptButton = $btnCopy
    [void]$form.ShowDialog()
    $form.Dispose()
}

# --------------------------------------------------------------------------
# Step 2: Tailscale and Python, installed for you, official packages only
# --------------------------------------------------------------------------

function Install-WithWinget([string]$Id, [string]$Name, [string]$Scope = '') {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) { return $false }
    Write-Note "Installing $Name with winget ($Id). Windows may ask permission - please say Yes."
    $arguments = @('install', '--id', $Id, '-e', '--accept-source-agreements',
                   '--accept-package-agreements')
    if ($Scope) { $arguments += @('--scope', $Scope) }
    # Out-Host: winget's lines belong on the screen, not in this
    # function's return value, where they would hide the real $false.
    & winget @arguments | Out-Host
    if ($LASTEXITCODE -ne 0 -and $Scope) {
        Write-Note 'That scope did not work; trying the normal way.'
        & winget install --id $Id -e --accept-source-agreements --accept-package-agreements | Out-Host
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
    Write-Step 'Step 2 of 3: Tailscale (your private network - this is what keeps the PC off the internet)'
    $ip = Get-TailscaleIp
    if ($ip) { Write-Note "Already connected: $ip"; return $ip }

    if (-not (Get-TailscaleExe)) {
        if (-not (Install-WithWinget 'Tailscale.Tailscale' 'Tailscale')) {
            Write-Note 'winget is not available, so the official download page will open.'
            Start-Process 'https://tailscale.com/download'
            [void](Show-ChoiceWindow -Step 2 `
                -Heading 'Tailscale ইনস্টল করুন' `
                -Body "Tailscale-এর অফিসিয়াল পেজ খুলেছে। Windows-এরটা নামিয়ে ইনস্টল করুন, তারপর এখানে ফিরে আসুন।`n`nInstall Tailscale from the official page that just opened, then come back here." `
                -Choices @(@{ Text = 'ইনস্টল হয়ে গেছে — এগিয়ে যাও'; Value = 'ok'; Primary = $true }))
        }
    }

    while (-not ($ip = Get-TailscaleIp)) {
        # Tailscale's own window, Tailscale's own sign-in.  We never see it.
        $gui = Join-Path $env:ProgramFiles 'Tailscale\tailscale-ipn.exe'
        if (Test-Path $gui) { Start-Process $gui }
        elseif (Get-TailscaleExe) { Start-Process (Get-TailscaleExe) -ArgumentList 'up' }
        $answer = Show-ChoiceWindow -Step 2 `
            -Title 'Techseba Bridge - Tailscale' `
            -Heading 'এবার Tailscale-এ লগইন করুন' `
            -Body ("Tailscale-এর নিজের জানালায় লগইন করুন — একই অ্যাকাউন্টে, যেটাতে আপনার সহকারী আছে। " +
                   "অন্য অ্যাকাউন্ট হলে সহকারী এই PC দেখতেই পাবে না।`n`n" +
                   "লগইন হয়ে Connected দেখালে নিচের বোতামে চাপ দিন।`n`n" +
                   "Sign in to Tailscale in Tailscale's own window, with the SAME account your assistant is on.") `
            -Choices @(
                @{ Text = 'Connected দেখাচ্ছে — এগিয়ে যাও'; Value = 'ok'; Primary = $true },
                @{ Text = 'এখন থাক / Stop the setup'; Value = 'cancel' }
            )
        if ($answer -ne 'ok') {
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

function Test-Tkinter([string]$Python) {
    # The app window IS Tkinter, so this is checked for real - a Python
    # installed without tcl/tk (the embeddable zip, or a custom install
    # with the box unticked) would leave an icon that opens nothing.
    if (-not $Python) { return $false }
    try {
        & $Python -c 'import tkinter' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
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
    # A Python that can open the window wins over a newer one that cannot:
    # two Pythons on one PC is ordinary, and picking the windowless one
    # would send the owner off to reinstall something they already have.
    $windowless = $null
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if (-not ($candidate -and (Test-Path $candidate))) { continue }
        try {
            $version = & $candidate -c 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])' 2>$null
            if ([int]$version -lt 310) { continue }
        } catch { continue }
        if (Test-Tkinter $candidate) { return $candidate }
        if (-not $windowless) { $windowless = $candidate }
    }
    # Returned anyway, so the caller can say exactly what is wrong with
    # the Python that IS here, instead of "Python is missing".
    return $windowless
}

function Get-AppPython([string]$Python) {
    # pythonw.exe beside python.exe: the same Python, no console.  That
    # one file is the difference between an app and an app with a black
    # window behind it.  $null when it is not there, and the caller says
    # so rather than quietly leaving the console to be discovered.
    if (-not $Python) { return $null }
    $pythonw = Join-Path (Split-Path $Python -Parent) 'pythonw.exe'
    if (Test-Path $pythonw) { return $pythonw }
    return $null
}

function Ensure-Python {
    Write-Step 'Python, with Tkinter (the bridge and its app window; nothing else is downloaded)'
    $python = Find-Python
    if ($python -and (Test-Tkinter $python)) {
        Write-Note "Found, and its window library with it: $python"
        return $python
    }

    if (-not $python) {
        # winget's Python is python.org's own installer, tcl/tk included.
        [void](Install-WithWinget 'Python.Python.3.12' 'Python 3.12' 'user')
        $python = Find-Python
    }

    while (-not ($python -and (Test-Tkinter $python))) {
        if ($python) {
            # Here, but windowless.  Never install around this quietly:
            # the bridge would run and its app would not open, and the
            # owner would be the one to find out.
            $heading = 'Python আছে, কিন্তু জানালার অংশটা নেই'
            $body = ("এই PC-র Python-এ Tkinter নেই ($python), আর Techseba Bridge-এর app জানালাটাই Tkinter দিয়ে তৈরি। " +
                     "এভাবে বসিয়ে দিলে Bridge চলত, কিন্তু আইকনে চাপ দিলে কিছুই খুলত না — তাই থামছি।`n`n" +
                     "ঠিক করার পথ, দুটোর একটা:`n" +
                     "১। Windows Settings > Apps > Python > Modify > Modify, তারপর 'tcl/tk and IDLE' ঘরে টিক দিয়ে Install।`n" +
                     "২। অথবা খোলা python.org পেজ থেকে Python 3.12 নামিয়ে সাধারণভাবে ইনস্টল করুন (tcl/tk ওতে থাকেই), " +
                     "প্রথম পর্দায় 'Add python.exe to PATH' ঘরে টিক দিয়ে।`n`n" +
                     "হয়ে গেলে নিচের বোতামে চাপ দিন — সেটআপ এখান থেকেই এগোবে।`n`n" +
                     "This Python has no Tkinter, and the app window is Tkinter. Modify the Python install and tick 'tcl/tk and IDLE', or install Python 3.12 from python.org.")
        } else {
            $heading = 'Python ইনস্টল করুন'
            $body = ("Python-এর অফিসিয়াল পেজ খুলেছে। Python 3.12 নামিয়ে সাধারণভাবে ইনস্টল করুন — ইনস্টলের প্রথম পর্দায় " +
                     "'Add python.exe to PATH' ঘরে টিক দিতে ভুলবেন না, আর 'tcl/tk and IDLE' ঘরটা যেমন টিক দেওয়া আছে তেমনই রাখুন " +
                     "(Bridge-এর জানালাটা ওটা দিয়েই তৈরি)। তারপর এখানে ফিরে আসুন।`n`n" +
                     "Install Python 3.12 from the official page (tick 'Add python.exe to PATH', keep 'tcl/tk and IDLE').")
        }
        Start-Process 'https://www.python.org/downloads/'
        $answer = Show-ChoiceWindow -Step 2 -Problem:([bool]$python) `
            -Title 'Techseba Bridge - Python' `
            -Heading $heading -Body $body `
            -Choices @(
                @{ Text = 'হয়ে গেছে — আবার দেখো'; Value = 'ok'; Primary = $true },
                @{ Text = 'এখন থাক / Stop the setup'; Value = 'cancel' }
            )
        if ($answer -ne 'ok') {
            throw 'Setup stopped: Python with Tkinter is not ready yet. Nothing half-installed; run the installer again any time.'
        }
        Update-PathFromRegistry
        $python = Find-Python
    }
    Write-Note "Ready, window and all: $python"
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

function Find-AppSource {
    # The window, found the same three ways as the agent.  Required: an
    # agent without it is the black-window days this version ends.
    $places = @(
        (Join-Path $PSScriptRoot '..\app\techseba_bridge_app.py'),
        (Join-Path $PSScriptRoot 'techseba_bridge_app.py'),
        (Join-Path $PSScriptRoot 'app\techseba_bridge_app.py')
    )
    foreach ($place in $places) {
        if (Test-Path $place) { return (Resolve-Path $place).Path }
    }
    return $null
}

function Get-AppArguments([switch]$Start) {
    # Install folder, state folder and the port the owner actually settled
    # on, written in - so a PC that moved off 8765 opens the app on the
    # port the firewall and the records use.  Quoted, for a user folder
    # with a space in its name.
    $app = Join-Path $InstallDir 'techseba_bridge_app.py'
    $arguments = "`"$app`" --install-dir `"$InstallDir`" --state-dir `"$StateDir`" --port $Port"
    if ($Start) { $arguments += ' --start' }
    return $arguments
}

function New-AppShortcut([string]$Path, [string]$Description, [switch]$Start) {
    # The one shortcut.  pythonw.exe when this Python has it (no console
    # at all); python.exe when it does not, which the final window says
    # out loud.  No icon file is invented: the shortcut carries Python's
    # own until the project ships a real one.
    $folder = Split-Path $Path -Parent
    if ($folder -and -not (Test-Path $folder)) {
        New-Item -ItemType Directory -Force -Path $folder | Out-Null
    }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = $script:AppPython
    $shortcut.Arguments = Get-AppArguments -Start:$Start
    $shortcut.WorkingDirectory = $InstallDir
    $shortcut.Description = $Description
    $shortcut.Save()
}

function Remove-OldTerminalShortcuts {
    # An earlier install's Start / Pair / Pause / Resume, ours by exact
    # name only, on the desktop and in the Start menu - nothing else is
    # touched.  Leaving them would leave two ways in, one of them a
    # PowerShell window, and the owner wondering which is real.
    $removed = @()
    $folders = @([Environment]::GetFolderPath('Desktop'),
                 [Environment]::GetFolderPath('Programs'))
    foreach ($folder in $folders) {
        if (-not $folder) { continue }
        foreach ($name in 'Start', 'Pair', 'Pause', 'Resume') {
            $path = Join-Path $folder "Techseba Bridge - $name.lnk"
            if (Test-Path $path) {
                Remove-Item $path -Force -ErrorAction SilentlyContinue
                if (-not (Test-Path $path)) { $removed += $name }
            }
        }
    }
    if ($removed.Count -gt 0) {
        Write-Note ("Removed the old terminal shortcuts: " +
                    (($removed | Select-Object -Unique) -join ' / ') +
                    '. One app now.')
    }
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
    & powercfg /change monitor-timeout-ac 0 | Out-Host
    & powercfg /change standby-timeout-ac 0 | Out-Host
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
        $rule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
        if ($rule) {
            # And ask which port it really covers, in case an old rule for
            # another port is the one we just found.
            $ports = @($rule | Get-NetFirewallPortFilter -ErrorAction SilentlyContinue |
                       ForEach-Object { [string]$_.LocalPort })
            if ($ports.Count -eq 0 -or $ports -contains "$Port") {
                Write-Note "Rule added: $RuleName (port $Port)"
                return $true
            }
            Write-Note "A firewall rule exists, but for port $($ports -join ', '), not $Port."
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
# Putting the chosen port everywhere, and proving the bridge really started
# --------------------------------------------------------------------------

function Publish-Setup($Setup) {
    <#
        Config, the app shortcut, firewall and the install record - all with the
        port in $Port right now.  Called again if the port has to change on
        a retry, so nothing is ever left pointing at the old one.  The
        firewall is only touched when the port really changed, so Windows
        does not ask permission twice for the same rule.
    #>
    $choices = $Setup.Choices

    # config.json: merge, never clobber.  Device name, username, the
    # assistant's name and the port are plain information; no password
    # was ever asked for, so none can be here.
    $configPath = Join-Path $StateDir 'config.json'
    $config = @{}
    if (Test-Path $configPath) {
        try {
            (Get-Content $configPath -Raw -Encoding UTF8 | ConvertFrom-Json).PSObject.Properties |
                ForEach-Object { $config[$_.Name] = $_.Value }
        } catch { Write-Note 'Old config.json could not be read; writing a fresh one.' }
    }
    $config['allow_commands'] = [bool]$choices.AllowCommands
    $config['device_name']    = $choices.DeviceName
    $config['owner_username'] = $choices.UserName
    $config['port']           = [int]$Port
    if ($choices.AssistantName) {
        $config['assistant_name'] = $choices.AssistantName
    } elseif ($config.ContainsKey('assistant_name')) {
        # Left blank this time means blank: windows say "your AI assistant".
        $config.Remove('assistant_name')
    }
    Write-Utf8NoBom $configPath (($config | ConvertTo-Json) + "`n")
    Write-Note "Config: $configPath (port $Port)"

    Write-Step "One shortcut: the Techseba Bridge app (port $Port)"
    Remove-OldTerminalShortcuts
    $description = 'Techseba Bridge - your own PC, your own assistant. Start, stop, pause, a new code and the log, in one window.'
    New-AppShortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Techseba Bridge.lnk') $description
    # The Start menu too, where people look for a program they installed.
    New-AppShortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'Techseba Bridge.lnk') $description
    if ($script:AppHasConsole) {
        Write-Note 'One "Techseba Bridge" on the desktop and in the Start menu (this Python has no pythonw.exe, so a console will sit behind the app - the last window says so).'
    } else {
        Write-Note 'One "Techseba Bridge" on the desktop and in the Start menu, opened with pythonw.exe: no black window.'
    }

    $startupShortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.lnk'
    if ($choices.AutoStart) {
        # The app itself, with --start: the bridge comes up AND its window
        # is there to be seen, with Stop in it.  Never a silent agent, and
        # never a console.
        New-AppShortcut $startupShortcut 'Techseba Bridge, started with Windows because the owner asked for it' -Start
        # Not both: the app's .cmd fallback would open a second window.
        $startupCmd = Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.cmd'
        if (Test-Path $startupCmd) { Remove-Item $startupCmd -Force -ErrorAction SilentlyContinue }
        Write-Note "It will start with Windows, as its own window: $startupShortcut"
    } else {
        # The shortcut and the app's .cmd fallback both: "you did not tick
        # it" must mean it does not start with Windows.
        $removedStartup = $false
        foreach ($old in @($startupShortcut,
                           (Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.cmd'))) {
            if (Test-Path $old) {
                Remove-Item $old -Force -ErrorAction SilentlyContinue
                $removedStartup = $true
            }
        }
        if ($removedStartup) {
            Write-Note 'Removed the old start-with-Windows entry (you did not tick it).'
        }
    }

    if ($Setup.FirewallPort -ne $Port) {
        $Setup.FirewallAdded = [bool](Ensure-FirewallRule)
        $Setup.FirewallPort = [int]$Port
    }

    # What we did, so Uninstall can undo exactly that.  No secrets in here.
    $installRecord = @{
        installed_at   = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ssK')
        port           = [int]$Port
        device_name    = $choices.DeviceName
        owner_username = $choices.UserName
        assistant_name = $choices.AssistantName
        verified_by    = $choices.VerifiedBy
        allow_commands = [bool]$choices.AllowCommands
        auto_start     = [bool]$choices.AutoStart
        keep_awake     = [bool]$choices.KeepAwake
        power_before   = $Setup.PowerBefore
        firewall_rule  = [bool]$Setup.FirewallAdded
        python         = $Setup.Python
        # One window, not four PowerShell shortcuts (v0.4.0 onwards).
        app            = 'techseba_bridge_app.py'
        app_python     = $script:AppPython
    }
    Write-Utf8NoBom (Join-Path $InstallDir 'install.json') `
        (($installRecord | ConvertTo-Json -Depth 4) + "`n")
}

function Start-BridgeAndProveIt([string]$Ip) {
    <#
        Start the agent directly - no console window, no PowerShell in
        between - and then PROVE it, instead of hoping:

        1. the pairing code arrives in the code file, which the agent
           writes only after it really bound the port (--code-file) - the
           old console-scraping is gone, it was how an empty code got
           through;
        2. GET /health on the Tailscale address answers
           name=techseba-bridge AND pairing_open=true.

        Both, or it did not work, and the caller says so plainly.

        pythonw.exe when this Python has it, so there is no console at all;
        otherwise python.exe hidden.  Either way nothing is redirected to a
        file: the agent's banner carries the pairing code, and a code in a
        log is a code left lying around.  What a failed start loses in
        console words it keeps in its exit code (3 the port was taken, 4
        the code file could not be written, 1 Tailscale or the desktop),
        and the problem window translates that instead of shrugging.

        The app is opened afterwards, by the caller, once the code has been
        shown: only this installer holds the code file, so only it can
        prove the code in that window is real.
    #>
    $codeFile = Join-Path $env:TEMP ("techseba-bridge-code-" + [Guid]::NewGuid().ToString('N') + '.txt')
    $agent = Join-Path $InstallDir 'techseba_bridge_agent.py'
    $arguments = @('-u', "`"$agent`"", '--port', "$Port", '--pair',
                   '--code-file', "`"$codeFile`"")

    Write-Note "Starting the bridge on ${Ip}:${Port} (no console window) and waiting for proof, not promises..."
    if ($script:AppHasConsole) {
        $process = Start-Process $script:AppPython -ArgumentList $arguments `
            -WindowStyle Hidden -PassThru
    } else {
        $process = Start-Process $script:AppPython -ArgumentList $arguments -PassThru
    }

    $code = ''
    $health = $null
    $started = Get-Date
    try {
        while (((Get-Date) - $started).TotalSeconds -lt 35) {
            if (-not $code -and (Test-Path $codeFile)) {
                try {
                    $read = (Get-Content $codeFile -Raw -Encoding UTF8 -ErrorAction Stop).Trim()
                    if ($read -match '^[A-Za-z2-9]{4}-[A-Za-z2-9]{4}$') { $code = $read.ToUpper() }
                } catch { }      # half-written for an instant; look again
            }
            $health = Get-BridgeHealth $Ip $Port 800
            if ($code -and (Test-IsOurBridge $health) -and $health.pairing_open) {
                return @{ Ok = $true; Code = $code; Reason = ''; State = $null; ExitCode = $null }
            }
            # Died already?  A minute of hoping helps nobody, and its exit
            # code is the honest part of the story.
            if ($process -and $process.HasExited) { break }
            # Somebody else grabbed the port while we were installing?
            # No point waiting the whole 35 seconds to say so.
            if (-not $code -and ((Get-Date) - $started).TotalSeconds -gt 8) {
                $state = Get-PortState $Port
                if ($state.State -eq 'other') {
                    return @{ Ok = $false; Code = ''; Reason = 'other'; State = $state; ExitCode = $null }
                }
            }
            Start-Sleep -Milliseconds 400
        }
    } finally {
        # The code file is a hand-off, not a record: it never outlives this.
        if (Test-Path $codeFile) { Remove-Item $codeFile -Force -ErrorAction SilentlyContinue }
    }

    $exitCode = $null
    if ($process -and $process.HasExited) {
        try { $exitCode = [int]$process.ExitCode } catch { }
    }
    $state = Get-PortState $Port
    if ($state.State -eq 'other') {
        return @{ Ok = $false; Code = ''; Reason = 'other'; State = $state; ExitCode = $exitCode }
    }
    if (Test-IsOurBridge $health) {
        if (-not $code) { return @{ Ok = $false; Code = ''; Reason = 'no-code'; State = $state; ExitCode = $exitCode } }
        return @{ Ok = $false; Code = ''; Reason = 'pairing-closed'; State = $state; ExitCode = $exitCode }
    }
    return @{ Ok = $false; Code = ''; Reason = 'not-running'; State = $state; ExitCode = $exitCode }
}

function Open-BridgeApp {
    <#
        The app window, with --start: "make sure the bridge is running, then
        show it".  The agent this installer just proved is recognised
        (runtime.json / /health), not restarted, so the pairing code the
        owner just sent stays alive.  Checked, not hoped: a window that
        died in its first seconds is said plainly - and the bridge being
        proved running is said in the same breath, so nobody panics.
    #>
    try {
        $process = Start-Process $script:AppPython `
            -ArgumentList (Get-AppArguments -Start) `
            -WorkingDirectory $InstallDir -PassThru
    } catch {
        $process = $null
    }
    Start-Sleep -Seconds 2
    if ($process -and -not $process.HasExited) {
        Write-Note 'The Techseba Bridge app is open. Everything lives in that window now.'
        return
    }
    # An app window that was already open may have taken this over and let
    # the new copy go.  Ours by full path, or it does not count.
    $app = Join-Path $InstallDir 'techseba_bridge_app.py'
    $running = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
                 Where-Object { $_.CommandLine -and $_.CommandLine.Contains($app) })
    if ($running.Count -gt 0) {
        Write-Note 'The Techseba Bridge app window is already open.'
        return
    }
    $why = ''
    if ($process -and $process.HasExited) {
        try { $why = "`n`n(App-টা $($process.ExitCode) নম্বর ভুল নিয়ে বন্ধ হয়ে গেছে।)" } catch { }
    }
    [void](Show-ChoiceWindow -Problem `
        -Title 'Techseba Bridge - জানালাটা খুলল না' `
        -Heading 'Bridge চলছে, কিন্তু app-এর জানালাটা খুলল না' `
        -Body ("ভয় নেই: Bridge চালু আছে বলে প্রমাণ পাওয়া গেছে, আর কোডটা আপনি পেয়েছেন — সহকারী জোড়া লাগাতে পারবে। " +
               "শুধু জানালাটা আসেনি।`n`n" +
               "Desktop-এর 'Techseba Bridge' আইকনে আবার ডাবল-ক্লিক করে দেখুন। তবু না খুললে installer-টা আবার চালান; " +
               "কিছু হারাবে না, আর Python-এ Tkinter আছে কিনা ও আবার যাচাই করে নেবে।" + $why + "`n`n" +
               'The bridge is proved running and you have the code; only its window did not open.') `
        -Choices @(@{ Text = 'ঠিক আছে / OK'; Value = 'ok'; Primary = $true }))
    Write-Host '    The app window did not open; the bridge is still running.' -ForegroundColor Yellow
}

function Get-StartProblemText($Result, [string]$Ip) {
    switch ($Result.Reason) {
        'other' {
            $who = 'অন্য একটা প্রোগ্রাম'
            if ($Result.State -and $Result.State.ProcessName) {
                $who = "'$($Result.State.ProcessName)' প্রোগ্রামটা (PID $($Result.State.ProcessId))"
            }
            return ("Bridge চালু হয়নি, কারণ port $Port এখন $who দখল করে আছে। " +
                    'এটা Techseba Bridge নয়, তাই আমরা "হয়ে গেছে" বলিনি।')
        }
        'no-code' {
            return ('Bridge চলছে, কিন্তু pairing code আমাদের হাতে আসেনি। ' +
                    'কোড ছাড়া সহকারী জোড়া লাগাতে পারবে না, তাই এটাকে হয়ে গেছে বলা যাবে না। ' +
                    'App-এর ভেতর থেকে Stop করে আবার চেষ্টা করুন।')
        }
        'pairing-closed' {
            return ('Bridge চলছে, কিন্তু এখন জোড়া লাগানোর দরজা বন্ধ — কোডটা আর কাজ করবে না। ' +
                    'App-এর ভেতর থেকে Stop করে আবার চেষ্টা করলে নতুন কোড আসবে।')
        }
        default {
            # No console any more, so the agent's own exit code carries the
            # reason - translated here, never left as a bare number.
            $why = ''
            switch ($Result.ExitCode) {
                3 { $why = "কারণটা জানা: port $Port এর মধ্যে অন্য কিছু নিয়ে নিয়েছে, তাই Bridge থেমে গেছে। " }
                4 { $why = 'কারণটা জানা: কোডের ফাইলটা লেখা যায়নি, তাই অর্ধেক অবস্থায় না চলে Bridge থেমে গেছে। ' }
                1 { $why = 'কারণটা জানা: Tailscale-এর ঠিকানা পাওয়া যায়নি, অথবা এই session-এ স্ক্রিন পাওয়া যাচ্ছে না। ' }
            }
            return ("Bridge চালু করা হয়েছিল, কিন্তু ${Ip}:${Port} ঠিকানায় ওর সাড়া পাওয়া যায়নি। " + $why +
                    'Tailscale Connected আছে কিনা দেখুন, আর Windows firewall জিজ্ঞেস করলে "Allow access" দিয়েছেন কিনা সেটাও।')
        }
    }
}

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

# English in here on purpose: the classic Windows console cannot shape
# Bengali conjuncts, and broken Bengali helps nobody.  Every window, where
# the owner actually reads, is Bengali first in Nirmala UI.
Write-Host ''
Write-Host '  Techseba Bridge' -ForegroundColor Green
Write-Host '  Step 1 the form, step 2 Tailscale, step 3 the code.'
Write-Host '  No VNC, no SSH key, no proxy, no forwarder.'

if (Test-MarkOfTheWeb $PSCommandPath) {
    # It is running, so Windows did not refuse it.  Say what the mark is,
    # in case a later window is refused, and change nothing ourselves.
    Write-Host '  Note: these files still carry the "downloaded from the internet" mark.' -ForegroundColor Yellow
    Write-Host '  Setup is running, so nothing is blocked right now. If Windows ever' -ForegroundColor Yellow
    Write-Host '  refuses a file, the fix in SETUP.md is: right-click the ZIP,' -ForegroundColor Yellow
    Write-Host '  Properties, tick Unblock, extract again. Never turn Smart App' -ForegroundColor Yellow
    Write-Host '  Control off for this - and we will not unblock anything for you.' -ForegroundColor Yellow
}

# Before the form, not after it: nobody should fill in a form and only
# then be told a file is missing.  The agent AND its app window, both
# required - a ready-made techseba-bridge-agent.exe is deliberately not
# used any more, because the app expects techseba_bridge_agent.py beside
# it and an .exe-only bridge would have no window to control it from.
$agentSource = Find-AgentSource
$appSource = Find-AppSource
if (-not $agentSource -or -not $appSource) {
    $missing = @()
    if (-not $agentSource) { $missing += 'agent\techseba_bridge_agent.py' }
    if (-not $appSource) { $missing += 'app\techseba_bridge_app.py' }
    [void](Show-ChoiceWindow -Problem `
        -Title 'Techseba Bridge - ফাইল পাওয়া যাচ্ছে না' `
        -Heading 'Bridge-এর ফাইল অর্ধেক আছে' `
        -Body (("পাওয়া যাচ্ছে না: " + ($missing -join ', ')) + "`n`n" +
               "জানালা ছাড়া Bridge বসিয়ে দিচ্ছি না — তাহলে চালু-বন্ধের জায়গাই থাকত না। " +
               "পুরো Techseba Bridge ফোল্ডারটা খুলে (extract করে) তার ভেতর থেকে Install.bat চালান, ZIP-এর ভেতর থেকে নয়।`n`n" +
               'Unzip the whole Techseba Bridge folder and run Install.bat from inside it.') `
        -Choices @(@{ Text = 'ঠিক আছে / OK'; Value = 'ok'; Primary = $true }))
    exit 1
}

# Before the form, before installing anything: is the port really ours to
# use?  Finding this out at the end is what spoiled the first real setup.
Write-Step "Checking port $Port first (who is listening, and is it really us?)"
$resolved = Resolve-BridgePort $Port 1
if ($null -eq $resolved) {
    Write-Host 'Cancelled. Nothing was changed on this PC.'
    exit 0
}
if ($resolved -ne $Port) {
    Write-Note "Port $Port was taken by another program; using free port $resolved instead."
    $Port = [int]$resolved
} else {
    Write-Note "Port $Port is free."
}

Write-Step 'Step 1 of 3: the form'
$choices = Show-SetupForm
if (-not $choices) {
    Write-Host 'Cancelled. Nothing was changed on this PC.'
    exit 0
}

$ip = Ensure-Tailscale

$python = Ensure-Python
$script:AppPython = Get-AppPython $python
$script:AppHasConsole = -not $script:AppPython
if ($script:AppHasConsole) {
    $script:AppPython = $python
    Write-Host '    This Python has no pythonw.exe, so the app will have a console' -ForegroundColor Yellow
    Write-Host '    behind it. The last window tells the owner that, plainly.' -ForegroundColor Yellow
} else {
    Write-Note "No console will appear: $($script:AppPython)"
}

# Both files really are Python this PC can read, checked now - not at the
# end, after everything else.  compile() in memory only: nothing is run
# and no __pycache__ is left in the owner's downloaded folder.
# Bytes, and no double quotes inside: Windows PowerShell mangles those on
# the way to a native program, and compile() reads UTF-8 bytes itself.
& $python -c "import pathlib, sys; [compile(pathlib.Path(n).read_bytes(), n, 'exec') for n in sys.argv[1:]]" $agentSource $appSource 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    [void](Show-ChoiceWindow -Step 2 -Problem `
        -Heading 'Bridge-এর ফাইল পড়া যাচ্ছে না' `
        -Body ("ফাইলের একটা এই PC-র Python পড়তে পারছে না — ফোল্ডারটা অর্ধেক নামানো বা পুরোনো হতে পারে।`n`n" +
               "Techseba Bridge আবার নামিয়ে পুরো ফোল্ডারটা খুলে Install.bat চালান। কিছুই বসানো হয়নি।`n`n" +
               'A Bridge file does not parse; download the whole folder again.') `
        -Choices @(@{ Text = 'ঠিক আছে / OK'; Value = 'ok'; Primary = $true }))
    exit 1
}

Write-Step 'Copying the bridge and its app window'
New-Item -ItemType Directory -Force -Path $InstallDir, $StateDir | Out-Null
Copy-Item $agentSource (Join-Path $InstallDir 'techseba_bridge_agent.py') -Force
# Beside the agent, which is where the app looks for it - and the
# uninstaller beside both, which is where the app's Uninstall button
# looks.  The control script stays for anyone who wants a terminal; no
# shortcut points at it any more.
Copy-Item $appSource (Join-Path $InstallDir 'techseba_bridge_app.py') -Force
Write-Utf8NoBom (Join-Path $InstallDir 'python-path.txt') ($python + "`n")
# An earlier .exe install's agent would still be the one the control
# script prefers, a version behind the app's.  Ours by name, so it goes.
$oldExe = Join-Path $InstallDir 'techseba-bridge-agent.exe'
if (Test-Path $oldExe) {
    Remove-Item $oldExe -Force -ErrorAction SilentlyContinue
    Write-Note 'Removed an earlier ready-made .exe agent; the app and the .py agent are the bridge now.'
}
Copy-Item (Join-Path $PSScriptRoot 'TechsebaBridge-Control.ps1') $InstallDir -Force
foreach ($extra in 'Uninstall.ps1', 'Uninstall.bat') {
    $source = Join-Path $PSScriptRoot $extra
    if (Test-Path $source) { Copy-Item $source $InstallDir -Force }
}
Write-Note ("Commands: " + $(if ($choices.AllowCommands) { 'ALLOWED (you ticked it)' } else { 'off' }))

$powerBefore = $null
if ($choices.KeepAwake) {
    Write-Step 'Keeping this PC awake'
    $powerBefore = Set-KeepAwake
}

# Installing Tailscale and Python can take minutes, and a port can be taken
# in minutes.  Look again before anything is written down with it.
$resolved = Resolve-BridgePort $Port 2
if ($null -eq $resolved) {
    Write-Host 'Cancelled before the bridge was started. Run the installer again any time.'
    exit 0
}
$Port = [int]$resolved

$setup = @{
    Choices       = $choices
    Python        = $python
    PowerBefore   = $powerBefore
    FirewallAdded = $false
    FirewallPort  = 0
}
Publish-Setup $setup

# ---- step 3: start it, prove it, only then celebrate -----------------------
Write-Step 'Step 3 of 3: starting the bridge and proving it really runs'

# A PAUSED file from before would let the agent start and even hand us a
# code, while refusing the pairing itself - a "proved" setup whose code
# does not work.  The owner's switch, so the owner decides, in a window.
$pausedFile = Join-Path $StateDir 'PAUSED'
if (Test-Path $pausedFile) {
    $answer = Show-ChoiceWindow -Step 3 -Problem `
        -Heading 'Bridge বন্ধ করা আছে' `
        -Body ("এই PC-তে Bridge আগে থেকে Pause করা আছে।`n`n" +
               "Pause থাকলে নতুন কোড এলেও সহকারী জোড়া লাগাতে পারবে না — তাই চুপিচুপি খুলে দিচ্ছি না, " +
               "আবার কাজ না করা কোডও দিচ্ছি না।`n`n" +
               "Pause তুলে সেটআপ শেষ করব? না বললে ফাইল আর আইকন যেমন বসেছে তেমনই থাকবে, " +
               "পরে app-এর ভেতর থেকে নিজে চালু করতে পারবেন।`n`n" +
               'The bridge is paused from before. Lift the pause and finish?') `
        -Choices @(
            @{ Text = 'Pause তুলে চালু করো'; Value = 'resume'; Primary = $true },
            @{ Text = 'এখন থাক / Stop here'; Value = 'cancel' }
        )
    if ($answer -ne 'resume') {
        Write-Host ''
        Write-Host '  Left paused, as you said. No code was made; the app icon is in'
        Write-Host '  place for when you want it.'
        exit 0
    }
    Remove-Item $pausedFile -Force
    Write-Note 'Pause lifted, at your word.'
}
$attempt = 1
$result = $null
while ($true) {
    $settled = Get-TailscaleIp
    if ($settled) { $ip = $settled }

    $result = Start-BridgeAndProveIt $ip
    if ($result.Ok) { break }

    Write-Host "    Not proved ($($result.Reason)). Setup is NOT finished yet." -ForegroundColor Yellow
    $extra = ''
    if ($attempt -eq 1) {
        $extra = "`n`nআবার চেষ্টা করার আগে port-টা পুরোপুরি আবার যাচাই করা হবে, আর দরকার হলে ফাঁকা port বাছতে দেওয়া হবে।"
    }
    $answer = Show-ChoiceWindow -Step 3 -Problem `
        -Title 'Techseba Bridge - হয়নি / Not yet' `
        -Heading 'এখনো হয়নি — সত্যিটাই বলছি' `
        -Body ((Get-StartProblemText $result $ip) + $extra +
               "`n`nসেটআপের বাকি সব হয়ে আছে (app-এর আইকন, firewall, সেটিংস), তাই আবার চেষ্টা করতে পুরোটা আবার করতে হবে না।" +
               "`n`nThe bridge did not prove itself, so there is no code to give anyone yet.") `
        -Choices @(
            @{ Text = 'আবার চেষ্টা করো'; Value = 'retry'; Primary = $true },
            @{ Text = 'এখন থাক / Stop here'; Value = 'cancel' }
        )
    if ($answer -ne 'retry') {
        Write-Host ''
        Write-Host '  Setup did not finish: the bridge never proved it was running,' -ForegroundColor Yellow
        Write-Host '  so there is no pairing code. The app and its settings are in place;' -ForegroundColor Yellow
        Write-Host "  open 'Techseba Bridge' on the desktop to try again from its window," -ForegroundColor Yellow
        Write-Host '  or run this installer again.'
        exit 1
    }

    $attempt++
    # Whatever went wrong, the port gets the full check again - and if it
    # changes, the app shortcut, firewall and the records change with it.
    $resolved = Resolve-BridgePort $Port 3
    if ($null -eq $resolved) {
        Write-Host 'Cancelled. The bridge is not running and no code was made.'
        exit 1
    }
    if ([int]$resolved -ne $Port) {
        $Port = [int]$resolved
        Write-Note "Now using port $Port; updating the app shortcut, firewall and records."
        Publish-Setup $setup
    }
}

$code = $result.Code
Write-Host ''
Write-Host "  Address      : ${ip}:${Port}" -ForegroundColor Green
Write-Host "  Pairing code : $code   (10 minutes, once)" -ForegroundColor Green
Write-Host '  Proved: the agent wrote that code after binding the port, and'
Write-Host '  /health answered techseba-bridge with pairing open.'
Write-Host '  Give the address and the code to your AI assistant. The app window opens next.'
Write-Host ''

# The code first, in its own big window with Copy - it exists nowhere
# else, so the app must not be a distraction in front of it.  Then the app.
Show-FinalWindow -DeviceName $choices.DeviceName -AssistantName $choices.AssistantName `
    -Ip $ip -PortNumber $Port -Code $code -AppHasConsole:$script:AppHasConsole

Open-BridgeApp
