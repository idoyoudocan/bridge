<#
.SYNOPSIS
    Remove Techseba Bridge from this PC completely - and show what went.

.DESCRIPTION
    Everything the installer added, checked one by one:

    * the running bridge and its app window first (nothing is killed
      behind your back, and a stranger holding the port is never touched -
      /health has to answer {"name":"techseba-bridge"}, or the process has
      to plainly be ours by its full path in the install folder, or the PID
      in runtime.json still running our agent, before it counts as us).
      Started from the app's own Uninstall button the app is still open,
      which is expected: the agent is stopped first, then the window, and
      only then are files touched - a window left running could write its
      settings back on the way out;
    * the one "Techseba Bridge" shortcut on the desktop and in the Start
      menu, an earlier install's four terminal shortcuts if any are still
      there, and the start-with-Windows shortcut;
    * the Windows Firewall rule, whatever port was chosen at setup;
    * the keep-awake power settings, put back as they were when we recorded
      them;
    * the settings folder: config, the token hash (deleting it is what
      truly revokes a paired assistant) and the audit log;
    * the program files themselves.

    There is nothing else to find: the installer made no registry entries,
    no scheduled tasks, no services and no hidden folders.

    At the end a window lists, in Bengali, exactly what was removed - and
    says so plainly if anything could not be.

    Tailscale is NOT removed.  It is a separate program, with your own
    account and possibly your other devices on it, and a bridge uninstaller
    has no business deleting it.  The same goes for Python.  Both go from
    Windows Settings > Apps if you want them gone, and the device itself
    can be removed in Tailscale's own admin page.  The final window says
    this too, so nobody is left wondering.

    -KeepState exists for the one case where you are about to reinstall and
    want the same pairing and log back; the ordinary double-click removes
    the lot, after one clear window saying what "the lot" means.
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
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

if ($FirewallOnly) {
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue |
        Remove-NetFirewallRule -ErrorAction SilentlyContinue
    exit 0
}

# The same Techseba windows as the installer (kept here too, because this
# file is copied and run on its own).  English in the console, Bengali in
# the windows: the classic console cannot shape Bengali conjuncts.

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

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

Write-Host ''
Write-Host '  Techseba Bridge - uninstall' -ForegroundColor Green
Write-Host '  Everything the installer added. Tailscale and Python stay -'
Write-Host '  they are separate programs, and the last window explains that.'
Write-Host ''

$record = $null
$recordPath = Join-Path $InstallDir 'install.json'
if (Test-Path $recordPath) {
    try { $record = Get-Content $recordPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { }
    if ($record -and $record.port) { $Port = [int]$record.port }
}
Write-Host "    Port from the install record: $Port"

$done = @()       # what really went, for the final window
$left = @()       # what could not go, said plainly rather than hidden

# ---- one clear window before anything is deleted ---------------------------
if (-not $RemoveState -and -not $KeepState) {
    $answer = Show-ChoiceWindow -Problem `
        -Title 'Techseba Bridge - মুছে ফেলা / Uninstall' `
        -Heading 'এই PC থেকে সম্পূর্ণ মুছে ফেলব?' `
        -Body ("যা যা যাবে:`n" +
               "•  Bridge-এর প্রোগ্রাম ফাইল আর app জানালাটা`n" +
               "•  সেটিংস, জোড়া লাগানোর চাবির ছাপ (token hash) আর লগ — মানে জোড়া লাগানো সহকারী পুরোপুরি বাতিল`n" +
               "•  Desktop আর Start menu-র 'Techseba Bridge' আইকন, আর Windows চালু হলে শুরুর shortcut`n" +
               "•  Windows Firewall-এর নিয়মটা (port $Port)`n" +
               "•  PC জাগিয়ে রাখার সেটিং আগের মতো করে দেওয়া হবে`n`n" +
               "আর কিছু কোথাও রাখা হয়নি — registry, scheduled task, service, লুকানো ফোল্ডার, কিছুই না।`n`n" +
               "Tailscale মুছব না। ওটা আলাদা প্রোগ্রাম, আপনার নিজের অ্যাকাউন্ট আর হয়তো অন্য ডিভাইসও ওতে আছে। " +
               "Python-ও থাকবে। দুটোই চাইলে Windows Settings > Apps থেকে মোছা যায়।`n`n" +
               'Remove Techseba Bridge completely? Tailscale and Python stay; they are separate programs.') `
        -Choices @(
            @{ Text = 'হ্যাঁ, সম্পূর্ণ মুছে ফেলো'; Value = 'remove'; Primary = $true },
            @{ Text = 'বাতিল / Cancel'; Value = 'cancel' }
        )
    if ($answer -ne 'remove') {
        Write-Host 'Cancelled. Nothing was removed.'
        exit 0
    }
    $RemoveState = $true
}

# ---- the running bridge first, and only it ----------------------------------
function Get-RunningBridge {
    # Ours by proof (/health says our name), or ours by plain sight (the
    # process on that port is running our agent, in case it is paused or
    # wedged and not answering).  A stranger is never either.
    $state = Get-PortState $Port
    if ($state.State -eq 'ours') { return $state }
    if ($state.State -eq 'other' -and $state.ProcessId) {
        $process = Get-CimInstance Win32_Process `
            -Filter "ProcessId = $($state.ProcessId)" -ErrorAction SilentlyContinue
        if ($process -and $process.CommandLine -like '*techseba*bridge*') {
            $state.State = 'ours'
            return $state
        }
    }
    return $state
}

while ($true) {
    $state = Get-RunningBridge
    if ($state.State -eq 'free') { break }
    if ($state.State -eq 'other') {
        $who = 'another program'
        if ($state.ProcessName) { $who = "$($state.ProcessName) (PID $($state.ProcessId))" }
        Write-Host "    Port $Port is held by $who, not by the bridge. Leaving it alone." -ForegroundColor Yellow
        $done += "Port $Port-এ অন্য প্রোগ্রাম ছিল, ওতে হাত দিইনি"
        break
    }

    $answer = Show-ChoiceWindow -Problem `
        -Heading 'Bridge এখনো চলছে' `
        -Body ("চলমান অবস্থায় ফাইল মোছা ঠিক হবে না — অর্ধেক মুছে ঝুলে থাকতে পারে।`n`n" +
               "আগে Techseba Bridge app-এর ভেতর থেকে Stop করুন, তারপর নিচের প্রথম বোতামে চাপ দিন। " +
               "না পারলে দ্বিতীয়টা — আমরা শুধু Bridge-টাই বন্ধ করব, অন্য কিছু নয়।`n`n" +
               "The bridge is still running on port $Port. Stop it in the app first.") `
        -Choices @(
            @{ Text = 'App থেকে Stop করেছি — আবার দেখো'; Value = 'retry'; Primary = $true },
            @{ Text = 'Bridge-টা বন্ধ করে এগিয়ে যাও'; Value = 'stop' },
            @{ Text = 'বাতিল / Cancel'; Value = 'cancel' }
        )
    if ($answer -eq 'retry') { continue }
    if ($answer -ne 'stop') {
        Write-Host 'Cancelled. Nothing was removed.'
        exit 0
    }
    Stop-Process -Id $state.ProcessId -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 600
    $done += 'চলমান Bridge বন্ধ করা হয়েছে'
    Write-Host '    Stopped the bridge (you asked for it).'
    break
}

# ---- the app window, and any agent the port did not show --------------------
function Get-OurProcesses([string]$FileName) {
    # Ours by full path in the install folder - never "python" in general,
    # never whoever holds the port.  For the agent, the PID runtime.json
    # names counts too, but only while that process really is running our
    # agent: a stale file naming a reused PID must never get a stranger
    # killed.
    $path = Join-Path $InstallDir $FileName
    $found = @()
    foreach ($process in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
        if ($process.CommandLine -and $process.CommandLine.Contains($path)) {
            $found += [int]$process.ProcessId
        }
    }
    if ($FileName -eq 'techseba_bridge_agent.py') {
        $runtimePath = Join-Path $StateDir 'runtime.json'
        if (Test-Path $runtimePath) {
            try {
                $runtime = Get-Content $runtimePath -Raw -Encoding UTF8 | ConvertFrom-Json
                foreach ($key in 'pid', 'agent_pid') {
                    $value = $runtime.$key
                    if ($value -and [int]$value -gt 1) {
                        $process = Get-CimInstance Win32_Process `
                            -Filter "ProcessId = $([int]$value)" -ErrorAction SilentlyContinue
                        if ($process -and $process.CommandLine -and
                            $process.CommandLine.Contains($path)) {
                            $found += [int]$value
                        }
                        break
                    }
                }
            } catch { }
        }
    }
    return @($found | Select-Object -Unique)
}

$stoppedOurs = $false
while ($true) {
    $agentPids = @(Get-OurProcesses 'techseba_bridge_agent.py')
    $appPids = @(Get-OurProcesses 'techseba_bridge_app.py')
    if ($agentPids.Count -eq 0 -and $appPids.Count -eq 0) { break }

    $answer = Show-ChoiceWindow -Problem `
        -Heading 'Bridge-এর জানালা এখনো খোলা' `
        -Body ("App থেকে uninstall চালালে জানালাটা খোলা থাকাই স্বাভাবিক — এবার ওটা বন্ধ হবে, সেটাই ঠিক।`n`n" +
               "চলমান অবস্থায় ফাইল মুছলে জানালাটা বেরোনোর সময় সেটিংস আবার লিখে রাখতে পারে, " +
               "আর অর্ধেক Bridge রয়ে যেত। তাই আগে Bridge, তারপর জানালা, তারপর ফাইল। " +
               "শুধু আমাদের নিজের দুটোই বন্ধ হবে, অন্য কোনো প্রোগ্রাম নয়।`n`n" +
               'The app window is still open, which is expected when uninstall starts from it. It closes now, then the files go.') `
        -Choices @(
            @{ Text = 'Bridge আর জানালা বন্ধ করে মুছো'; Value = 'stop'; Primary = $true },
            @{ Text = 'নিজে বন্ধ করেছি — আবার দেখো'; Value = 'retry' },
            @{ Text = 'বাতিল / Cancel'; Value = 'cancel' }
        )
    if ($answer -eq 'retry') { continue }
    if ($answer -ne 'stop') {
        Write-Host 'Cancelled. Nothing was removed.'
        exit 0
    }
    # Agent first, so access ends before anything else; then the window.
    foreach ($id in $agentPids) {
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Milliseconds 600
    foreach ($id in $appPids) {
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Milliseconds 600
    if (-not $stoppedOurs) {
        $done += 'চলমান Bridge আর app-এর জানালা বন্ধ করা হয়েছে'
        $stoppedOurs = $true
    }
    Write-Host '    Stopped the bridge and its app window (you asked for it).'
    # Round again: what is still running is asked about, never deleted under.
}

# ---- shortcuts ---------------------------------------------------------------
$removedShortcuts = @()
# The one app shortcut, and an earlier install's four terminal ones if
# this PC ever had them - desktop and Start menu both, exact names of
# ours, nothing else.
$shortcutNames = @('Techseba Bridge.lnk',
                   'Techseba Bridge - Start.lnk', 'Techseba Bridge - Pair.lnk',
                   'Techseba Bridge - Pause.lnk', 'Techseba Bridge - Resume.lnk')
foreach ($folder in @([Environment]::GetFolderPath('Desktop'),
                      [Environment]::GetFolderPath('Programs'))) {
    if (-not $folder) { continue }
    foreach ($name in $shortcutNames) {
        $path = Join-Path $folder $name
        if (Test-Path $path) {
            Remove-Item $path -Force -ErrorAction SilentlyContinue
            if (Test-Path $path) { $left += "Shortcut '$name' মোছা যায়নি ($folder)" }
            else { $removedShortcuts += $name }
        }
    }
}
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.lnk'
$startupGone = $false
if (Test-Path $startup) {
    Remove-Item $startup -Force -ErrorAction SilentlyContinue
    if (Test-Path $startup) { $left += 'Windows চালু হলে শুরুর shortcut মোছা যায়নি' }
    else { $startupGone = $true }
}
# The app's own autostart switch falls back to a plain .cmd when
# PowerShell will not make a shortcut for it.  Ours by name, so it goes
# too - a bridge that starts itself after uninstall would be a lie.
$startupCmd = Join-Path ([Environment]::GetFolderPath('Startup')) 'Techseba Bridge.cmd'
if (Test-Path $startupCmd) {
    Remove-Item $startupCmd -Force -ErrorAction SilentlyContinue
    if (Test-Path $startupCmd) { $left += 'Windows চালু হলে শুরুর .cmd ফাইলটা মোছা যায়নি' }
    else { $startupGone = $true }
}
if ($removedShortcuts.Count -gt 0) {
    $done += "Desktop আর Start menu থেকে Bridge-এর আইকন মুছেছে"
    Write-Host "    Removed shortcuts: $(($removedShortcuts | Select-Object -Unique) -join ', ')"
} else {
    $done += 'Desktop বা Start menu-তে Bridge-এর কোনো আইকন ছিল না'
}
if ($startupGone) {
    $done += 'Windows চালু হলে নিজে শুরুর shortcut মুছেছে'
    Write-Host '    Removed the start-with-Windows shortcut.'
}

# ---- firewall, whatever port was chosen --------------------------------------
$rule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if (-not $rule) {
    $done += 'Firewall-এ Bridge-এর কোনো নিয়ম ছিল না'
} else {
    try {
        $rule | Remove-NetFirewallRule -ErrorAction Stop
    } catch {
        Write-Host '    Windows will ask permission once, to remove the firewall rule.'
        try {
            Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList @(
                '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
                '-FirewallOnly', '-Port', "$Port") | Out-Null
        } catch { }
    }
    # Ask Windows again rather than believing ourselves.
    if (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue) {
        $left += "Firewall-এর নিয়মটা রয়ে গেছে ('$RuleName', port $Port)। ওটা শুধু আপনার Tailscale ডিভাইসকেই ঢুকতে দিত, আর এখন শোনার কেউ নেই — তবু চাইলে Windows Defender Firewall থেকে মুছে দিন"
        Write-Host '    The firewall rule is still there.' -ForegroundColor Yellow
    } else {
        $done += "Firewall-এর নিয়ম মুছেছে (port $Port)"
        Write-Host '    Removed the firewall rule.'
    }
}

# ---- power settings back as they were ----------------------------------------
if ($record -and $record.keep_awake) {
    $monitor = $null; $sleep = $null
    if ($record.power_before) {
        $monitor = $record.power_before.monitor_seconds
        $sleep   = $record.power_before.sleep_seconds
    }
    if ($null -ne $monitor -or $null -ne $sleep) {
        if ($null -ne $monitor) { & powercfg /change monitor-timeout-ac ([int]($monitor / 60)) | Out-Host }
        if ($null -ne $sleep)   { & powercfg /change standby-timeout-ac ([int]($sleep / 60)) | Out-Host }
        $done += 'স্ক্রিন আর ঘুমের সময় সেটআপের আগের মতো করে দেওয়া হয়েছে'
        Write-Host '    Screen and sleep timings put back as they were before setup.'
    } else {
        $answer = Show-ChoiceWindow `
            -Heading 'PC-র ঘুমের সময়' `
            -Body ("সেটআপের সময় PC-র ঘুম বন্ধ করা হয়েছিল, কিন্তু আগের সময়টা তখন পড়া যায়নি, তাই হুবহু ফিরিয়ে দেওয়া যাচ্ছে না।`n`n" +
                   "সাধারণ মানে ফিরিয়ে দেব — স্ক্রিন ১০ মিনিট, ঘুম ৩০ মিনিট (চার্জে থাকলে)?`n`n" +
                   'Restore ordinary timings: screen 10 minutes, sleep 30 minutes on mains power?') `
            -Choices @(
                @{ Text = 'হ্যাঁ, স্ক্রিন ১০ মিনিট আর ঘুম ৩০ মিনিট'; Value = 'restore'; Primary = $true },
                @{ Text = 'যেমন আছে থাক'; Value = 'keep' }
            )
        if ($answer -eq 'restore') {
            & powercfg /change monitor-timeout-ac 10 | Out-Host
            & powercfg /change standby-timeout-ac 30 | Out-Host
            $done += 'স্ক্রিন ১০ মিনিট, ঘুম ৩০ মিনিট করে দেওয়া হয়েছে'
            Write-Host '    Screen 10 minutes, sleep 30 minutes.'
        } else {
            $left += 'PC জাগিয়ে রাখার সেটিং যেমন ছিল তেমনই আছে (চার্জে থাকলে ঘুমাবে না) — আপনি তাই চাইলেন'
            Write-Host '    Left as it is: this PC will not sleep on mains power.'
        }
    }
}

# ---- settings, token hash, log: the real revoke ------------------------------
if (Test-Path $StateDir) {
    if ($KeepState -and -not $RemoveState) {
        $left += "সেটিংস আর লগ রাখা হয়েছে ($StateDir) — -KeepState দেওয়া ছিল, তাই জোড়াটা এখনো বাতিল হয়নি"
        Write-Host "    Kept settings and log, as asked: $StateDir"
    } else {
        Remove-Item $StateDir -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path $StateDir) {
            $left += "সেটিংসের ফোল্ডারটা পুরো মোছা যায়নি ($StateDir) — কোনো ফাইল খোলা থাকতে পারে। জানালা বন্ধ করে আবার চালান"
            Write-Host '    The settings folder would not go completely.' -ForegroundColor Yellow
        } else {
            $done += 'সেটিংস, চাবির ছাপ (token hash) আর লগ মুছেছে — জোড়া লাগানো সহকারী পুরোপুরি বাতিল'
            Write-Host '    Deleted settings, token hash and audit log. The pairing is revoked.'
        }
    }
} else {
    $done += 'সেটিংসের ফোল্ডার আগেই ছিল না'
}

# ---- program files ------------------------------------------------------------
# This script may itself be running from the install folder, so it deletes
# its neighbours now and leaves its own last folder to a detached sweep
# after the final window closes.
$sweepLater = $false
if (Test-Path $InstallDir) {
    if ($PSCommandPath -like "$InstallDir*") {
        Get-ChildItem $InstallDir -Force |
            Where-Object { $_.FullName -ne $PSCommandPath } |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        $sweepLater = $true
        # Checked, not assumed: a file some window still holds open is
        # named in the receipt, and the sweep after this closes is a
        # second try, not a promise.
        $remaining = @(Get-ChildItem $InstallDir -Force -ErrorAction SilentlyContinue |
                       Where-Object { $_.FullName -ne $PSCommandPath } |
                       ForEach-Object { $_.Name })
        if ($remaining.Count -gt 0) {
            $left += ("প্রোগ্রামের কিছু ফাইল এখনো আটকে আছে (" + ($remaining -join ', ') +
                      ")। এই জানালা বন্ধের পর আবার মোছার চেষ্টা হবে; তবু থাকলে ফোল্ডারটা হাতে মুছে দিন: $InstallDir")
            Write-Host "    Some program files are still held open: $($remaining -join ', ')" -ForegroundColor Yellow
        } else {
            $done += 'প্রোগ্রাম ফাইল আর app মুছেছে (এই জানালা বন্ধের দুই সেকেন্ড পর শেষ খালি ফোল্ডারটাও যাবে)'
            Write-Host '    Program files and the app removed; the last folder goes when this closes.'
        }
    } else {
        Remove-Item $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path $InstallDir) {
            $left += "প্রোগ্রামের ফোল্ডারটা পুরো মোছা যায়নি ($InstallDir)"
            Write-Host '    The program folder would not go completely.' -ForegroundColor Yellow
        } else {
            $done += 'প্রোগ্রাম ফাইল আর ফোল্ডার মুছেছে'
            Write-Host '    Program files removed.'
        }
    }
} else {
    $done += 'প্রোগ্রামের ফোল্ডার আগেই ছিল না'
}

# ---- the receipt: what went, what did not, and what was never ours ----------
$body = ($done | ForEach-Object { "✓  $_" }) -join "`n"
if ($left.Count -gt 0) {
    $body += "`n`nযা রয়ে গেল:`n" + (($left | ForEach-Object { "•  $_" }) -join "`n")
}
$body += ("`n`nTailscale মুছিনি — ওটা আলাদা প্রোগ্রাম, আপনার নিজের অ্যাকাউন্ট আর হয়তো অন্য ডিভাইসও ওতে আছে। " +
          "চাইলে Windows Settings > Apps থেকে মুছুন, আর Tailscale-এর নিজের admin পেজ থেকে এই ডিভাইসটা সরিয়ে দিন। " +
          "Python-ও একইভাবে থাকল।`n`n" +
          'Tailscale and Python were left alone on purpose: Windows Settings > Apps removes them.')

if ($left.Count -gt 0) {
    [void](Show-ChoiceWindow -Problem `
        -Title 'Techseba Bridge - মুছে ফেলা / Uninstall' `
        -Heading 'মোছা হয়েছে, তবে কিছু বাকি আছে' -Body $body `
        -Choices @(@{ Text = 'ঠিক আছে / OK'; Value = 'ok'; Primary = $true }))
} else {
    [void](Show-ChoiceWindow `
        -Title 'Techseba Bridge - মুছে ফেলা / Uninstall' `
        -Heading 'সম্পূর্ণ মুছে ফেলা হয়েছে' -Body $body `
        -Choices @(@{ Text = 'ঠিক আছে / OK'; Value = 'ok'; Primary = $true }))
}

if ($sweepLater) {
    Start-Process cmd.exe -WindowStyle Minimized -ArgumentList @(
        '/c', "timeout /t 2 /nobreak >nul & rmdir /s /q `"$InstallDir`"")
}

Write-Host ''
Write-Host '  Done. Nothing of Techseba Bridge is running on this PC.' -ForegroundColor Green
Write-Host '  Tailscale and Python were left alone - Windows Settings > Apps removes them.'
