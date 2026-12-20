# Techseba Bridge 🌉

**তোমার AI সহকারীর জন্য তোমার নিজের PC-র দরজা — চাবি তোমার হাতেই।**
*Your own PC's door for your AI assistant — and you hold the key.*

Techseba Bridge lets an AI assistant you trust work on **your own** Windows or
Ubuntu computer: see the screen, click, type (Bengali included), open the
browser, handle files, and — only if you allow it — run commands.

It was born from a real annoyance: setting up Tailscale + VNC + SSH keys +
forwarders by hand, again, for a second PC. Here you double-click one file,
fill in one form, and give your assistant a pairing code. That's it.

বাংলায় সহজ করে: একটা ফাইলে ডাবল-ক্লিক, একটা ফর্ম, একটা code। VNC, SSH চাবি,
forwarder — কিছুই হাতে সাজাতে হবে না।

---

## একটা জানালা, একটা আইকন / One window, one icon (0.4.0)

Ordinary people are afraid of terminals, and nobody should need one to
control their own PC. So since **0.4.0** the bridge is a proper windowed
app, and setup leaves **one icon** — "Techseba Bridge", on the desktop
and in the Start menu / app list. The four old terminal shortcuts
(Start / Pair / Pause / Resume) are not made any more, and an earlier
install's are removed by name. Everyday use never opens a terminal.
Bengali first, English one click away, and the choice is remembered.

What the owner actually sees — four pages:

- **অবস্থা / Status.** Running, paused or off, in words and colour, and
  what that means; the address (IP:port) with Copy; who is paired and
  since when; the last thing that happened; the version. Buttons for
  **Start, Stop, Pause, Resume**, a **new pairing code** (big, with a
  live countdown, a Copy button for address + code, and a button to
  close the code early), and **cancelling the pairing** altogether.
  "Running" is only ever said after the agent really answered
  `/health` — a start that cannot be proved is reported as not proved,
  with the agent's own reason, never a cheerful guess.
- **অনুমতি / Permissions.** Four separate switches — **see the screen,
  mouse and keyboard, files, run commands**. Commands are off by
  default and ask for confirmation before they go on; the other three
  are on unless the owner turned them off. A switch flipped while the
  bridge runs takes effect at once (the assistant gets a plain 403
  naming the switch); flipped while it is off, the window says it
  applies at the next start. Clicking an element by name needs screen
  *and* input, because finding it reads the screen — input alone must
  not become a way to look.
- **লগ / Log.** Everything the assistant did on this PC, in plain
  human words ("স্ক্রিনের ছবি নেওয়া হয়েছে"), newest first. Typed text,
  tokens and codes were never in the log, and still are not.
- **সেটিংস / Settings.** Start-at-login switch, this PC's name, the
  assistant's name (optional, as always), বাংলা/English, an **update
  check that only looks** — it reads one version number from GitHub
  and tells you; it never downloads or installs anything — and an
  **Uninstall** button.

Closing the window while the bridge runs **always asks first**: keep it
running in the background, stop the bridge too, or cancel. Nothing
keeps running because a window was closed by accident, and nothing
stops by accident either.

Two honest limits of this design. **There is no tray / menu-bar icon.**
If you choose "keep it running", no little icon sits there reminding
you — you reopen the one app icon to see the state and stop it. And an
agent started from the app has **no black console window** any more:
the visibility is this window and its log, which is the trade the
owner asked for, said plainly rather than hidden. (Started by hand
from a terminal, the agent still prints its old banner and console;
the app starts it with `--quiet-banner`, so no pairing code ever lands
in a log file.) Setup and uninstall still show their own progress
window — the moments when you should see every line of what is being
done to your PC.

Under the hood, boring on purpose: the window and the agent talk
through two small files in the state folder
(`control-request.json` / `control-result.json`, plus `runtime.json`
saying which agent is listening). **No new network port.** The paired
assistant cannot reach the state folder through the file endpoints, so
only a program already running as you, on your own PC, can ask for a
code, flip a switch, revoke, or stop the agent. Windows gets a
Tkinter window, opened with `pythonw.exe` so no console sits behind it
(if that Python has no `pythonw.exe`, setup says so in its last
window). Ubuntu gets **GTK3**, because Tk 8.6 there has no
complex-text shaping and Bengali falls apart in it ("করো" draws
broken, conjuncts break) — GTK/Pango shapes it properly; the Tk window
stays as a fallback, with an honest note, if PyGObject is missing.
One controller, one set of words, two windows.

বাংলায় সহজ করে: এখন এটা একটা আসল জানালা-অ্যাপ। একটাই আইকন, ভেতরে
চারটা পাতা — অবস্থা (চালু/বন্ধ/Pause, নতুন কোড সময় গোনাসহ, জোড়া
বাতিল), অনুমতি (স্ক্রিন, মাউস-কিবোর্ড, ফাইল, command — চারটা আলাদা
সুইচ), লগ (মানুষের ভাষায়, কী কী হয়েছে), আর সেটিংস (লগইনে চালু, নাম,
ভাষা, আপডেট আছে কিনা দেখা, সরিয়ে ফেলা)। রোজকার কাজে Terminal লাগে না।
জানালা বন্ধ করতে গেলে জিজ্ঞেস করবে — পেছনে চলতে থাকবে, নাকি Bridge-ও
বন্ধ হবে। সৎ কথা: tray-তে ছোট আইকন নেই, তাই পেছনে চালু রাখলে মনে
করানোর কেউ থাকে না; ওই একটা আইকন আবার খুললেই অবস্থা দেখা যাবে।

---

## নিরাপত্তা আগে / Security first

- **Never on the public internet.** The agent listens only on your Tailscale
  address (100.64.0.0/10). Encryption, NAT traversal and device identity are
  Tailscale's (WireGuard) job — we don't reinvent cryptography.
- **Pairing, then a token.** A one-time code (10 minutes, 5 attempts), then a
  256-bit token. The PC stores only its hash. Pair again and the old client
  is revoked.
- **Visible, in a window.** Since 0.4.0 that is the app window above —
  state, who is paired, and every action in its log — not a console.
  No service, no hidden persistence, no antivirus evasion; and no tray
  icon either, so "keep it running in the background" is a choice the
  window makes you say out loud, and reopening the icon is how you
  check on it.
- **You can stop it any time.** Pause or Stop in the app, cancel the
  pairing, uninstall from the same window. Auto-start only if you said
  yes, and then the window itself opens at login, in plain sight —
  never a silent agent. The switch in Settings removes it.
- **Four separate permissions** (screen, input, files, commands),
  enforced by the agent on every endpoint, not just drawn in the
  window. Commands are off by default.
- **Audit log on your PC.** Every action is logged; typed text never is
  (only a character count), tokens and codes never are.
- **No PC password, ever.** The form has no password box: the bridge runs
  in your own signed-in session, so access never needed one (an earlier
  proof-of-owner box was removed after Windows rejected the owner's
  correct password on the first real setup). The locks are your Tailscale
  network plus the one-time pairing code, then the token. If Ubuntu needs
  sudo to install a package, sudo itself asks in the terminal, only then;
  Windows asks in its own window. Tailscale login happens only in
  Tailscale's own window. We never see a password.
> ⚠️ This is remote-access software. Install it only on computers you own,
> for an assistant you trust, and read the code — it's small on purpose.

## সেটআপ / Setup

**Full step-by-step guide, Bengali first, no technical knowledge needed:
[SETUP.md](SETUP.md)** — Tailscale account, the assistant's side, every box
on the form, a taken port, pairing, Pause, and removing everything.

No assistant is built into the app: the form asks, optionally, what yours is
called (like Ido), and blank stays "your AI assistant" on every PC.

### Windows
1. **Unblock the downloaded ZIP first** (right-click → Properties → tick
   **Unblock** → OK), then extract it. Without this, Smart App Control may
   block `Install.bat` — do not turn Smart App Control off. See SETUP.md.
2. Double-click `installer/Install.bat`.
3. One form (বাংলা + English): PC name, username, your assistant's name
   (optional), and four boxes — commands, auto-start, keep awake (all off
   by default), and "I own this PC". **No password box** — PIN, Microsoft
   account or no password, it works the same.
4. Log in to Tailscale in Tailscale's own window, with the **same account**
   as your assistant's machine.
5. The final window shows your **Address (IP:port)** and a pairing code,
   with a Copy button — only once the bridge is proven running. If another
   program holds the usual port, setup says who and offers a free one.
   Send the copied text to your assistant, close that window, and the
   **Techseba Bridge app opens** — everything from then on is in there.

Tailscale, Python, firewall rule (tailnet only), and the one icon — all
automatic. Python is no longer optional on Windows, because the window
is Python; a Python without Tkinter is said plainly, with the
python.org fix, never installed around.

### Ubuntu
1. Double-click `installer/Techseba-Bridge-Setup.desktop`, or run
   `bash installer/install-ubuntu.sh`.
2. Same one form, same four boxes, no password. Sudo is asked for only if
   a package or Tailscale really needs it, by sudo itself in the terminal.
   The window's own packages come with the rest (`python3-gi` and
   `gir1.2-gtk-3.0` for GTK, `python3-tk` for the fallback and the setup
   form), and if GTK still is not there afterwards, setup stops and says
   so instead of leaving a half setup with broken Bengali. The Tailscale
   login link opens in your browser.
3. **Address (IP:port)** + pairing code at the end, with Copy — a taken
   port is caught the same way, and the icon, the firewall rule and the
   config all carry the port that was actually chosen. Then the app opens.

**Wayland, honestly:** Wayland deliberately blocks other apps from clicking
and typing. On Wayland you get screen/files/open, not input — we won't install
a root daemon to break that protection. Choose **"Ubuntu on Xorg"** at login
and everything works; no re-setup needed.

### Assistant side (Linux)
```bash
python3 client/bridge.py pair pc2 100.101.102.103:8765 K7QX-4M2P
python3 client/bridge.py observe              # the screen as short text
python3 client/bridge.py click-name "Yes"     # by name, no coordinates
python3 client/bridge.py wait --text "Done"   # the PC waits, not the AI
python3 client/bridge.py batch steps.json --return ui
python3 client/bridge.py screenshot --region 400,300,480,200 -o part.png
python3 client/bridge.py click --from-image part.png 120 75
python3 client/bridge.py type "হ্যালো বন্ধু"
python3 client/bridge.py open https://example.com
python3 client/bridge.py ls
python3 client/bridge.py download "C:\Users\me\report.pdf" ./report.pdf
python3 client/bridge.py log
```
Direct tailnet or CONNECT proxy is figured out automatically — no forwarder
process to keep alive. Screenshot coordinates convert themselves via a
sidecar file, multi-monitor origins and region shots included.

## টোকেন-সাশ্রয়ী / Token-efficient by design

The client here is an AI, and an AI pays for every token it reads. The
obvious way to drive a PC — screenshot, guess where the button is,
click, screenshot again to check, screenshot every few seconds while
something installs — is also the most expensive and the least exact.
Since 0.3.0 the PC describes itself in short text (Windows UI
Automation / Linux AT-SPI), acts on elements by name, does the waiting
itself, and runs many actions in one call:

```
# ui a1b2c3d4e5f6 3 elements source=uia
w1 "Save changes?" app=notepad [400,300,480,200] active
  e2 button "Yes" @640,450 [580,430,120,40]
  e3 button "No" @770,450 [710,430,120,40]
```

**The numbers, honestly.** Image tokens depend on the model and the
size it is fed: a full desktop screenshot is commonly **~1,000–2,000+
image tokens** on models that charge by size, and a flat few hundred
on a few that don't — so treat this table as ranges under those
assumptions, not a promise. Text is counted from the actual format
above (~12–18 tokens per element line, plus tool-call overhead).
Screenshots also stay in the conversation, filling context long after
they were useful; prompt caching may make them cheaper to re-read, not
smaller.

| Looking / acting | Rough cost |
|---|---|
| Full screenshot, every time | ~1,000–2,000+ tokens each, and it stays in context |
| `observe` / `ui`, a dialog | ~60–100 |
| `ui`, a busy window (~30 elements) | a few hundred (~300–600); `--interactive` less |
| `ui --since`, nothing moved | `unchanged a1b2c3d4e5f6` — ~10 |
| `changes` | ~10–40, with the rectangle worth picturing |
| `wait` for a 2-minute installer | **one** call, ~20 — polling every 5 s is 24 screenshots |
| `batch`, 5 known steps | **one** call and one final look, no looks in between |
| `screenshot --preview` / `--region` | a fraction of full size, when a picture is really needed |

A real example — *click "Yes" on a dialog*:

- **Before:** screenshot (~1,000–2,000+) + working out coordinates +
  click + screenshot to verify (~1,000–2,000+) ≈ **2,500–4,500 tokens**,
  and a mis-click starts it again.
- **Now:** `observe` (~60–100) + `click-name "Yes"` (~20) + `ui --since`
  or `changes` (~10–40) ≈ **100–200 tokens** — and the PC clicked the
  element itself, so there was no coordinate to get wrong. On a busy
  screen the same job is a few hundred, still several times less; on a
  model with flat, cheap images the gap is smaller and the exactness
  and speed are the win.

The endpoints alone save nothing; the order of using them does.
[docs/AI-GUIDE.md](docs/AI-GUIDE.md) is that order, written for the
assistant: observe first, click by name, wait instead of polling,
batch known steps, smallest picture last.

**Limits, plainly:** canvas, games, video and text inside an image are
not in any accessibility tree (no OCR here) — `observe` says
`screenshot-needed` instead of pretending. Parts of Chrome and other
Electron or custom-drawn apps expose only a partial tree. Wayland
still blocks synthetic input. A hash means the *tree* is unchanged,
not every pixel.

বাংলায় সহজ করে: আগে AI প্রতিবার পুরো স্ক্রিনের ছবি নিত, আন্দাজে ক্লিক করত,
আবার ছবি নিয়ে দেখত — দামিও, ভুলও হতো। এখন PC নিজেই ছোট লেখায় বলে দেয়
স্ক্রিনে কী কী আছে, নাম ধরে ক্লিক হয়, অপেক্ষাটা PC-ই করে, আর অনেক কাজ
এক ডাকে যায়। ছবি লাগে শুধু তখনই, যখন লেখায় বোঝা যায় না — তাও ছোট করে,
দরকারি কোণাটুকু।

## কী আছে, কী নেই / What it is and isn't

Is: a windowed app for the owner (status, four permissions, plain-words
log, settings) with one icon and no terminal in everyday use; the screen
as short text (observe / ui / text), clicking by name, waiting on the PC,
batched actions, on-demand PNG screenshots (preview, region or full),
mouse, keyboard (Unicode), files, optional commands, Windows + Ubuntu
X11, and no pip dependencies at all — the Ubuntu window uses the
system's GTK packages, which the installer installs and names.

Isn't: a tray icon (above), an auto-updater (the update check only
looks; taking a new version is download + installer again, by your
decision — SETUP.md says exactly what that keeps and what it asks
again), smooth video, sound, OCR, lock-screen access (the agent runs in
your own signed-in session, on purpose), or a cloud service. PC off or
asleep = no access. There is no relay server of ours, deliberately.

## অবস্থা / Status

Built 2026-12-20, and no longer only on paper: **the first real run
happened that same day, 2026-12-20, on the owner's own Windows 11 PC**
— install, pairing, screenshot and mouse all worked live (the v0.2.1
re-check paired again and drove the PC without VNC), and everything
that first setup taught us became the v0.2.0/v0.2.1 fixes: Unblock the
ZIP first, an honest success check, a taken port explained in Bengali
with a free one offered, the pairing code big in a proper window with
a real Copy button, no "Ido" name on other people's PCs, a full
uninstaller, and no PC-password box at all.

0.3.0 adds the token-efficient protocol above (observe, ui, click by
name, wait, batch, region/preview screenshots). Honestly, what is and
is not proven: the protocol, agent and client are tested end-to-end
against fake/mock backends. The first real Windows PC then caught a
real bug the same day (2026-12-20): UI Automation never ran, because
`powershell.exe -Command -` reads stdin like an interactive prompt and
quietly drops multi-line blocks, exiting 0 with no output — the Win32
fallback answered instead and said so. **0.3.1** runs the script from a
temporary .ps1 with `-File`, so the whole script is parsed as one
script and real errors surface; **that fix still needs its first run on
the real PC to be proven**, and how complete a real tree is, app by
app, only a real desktop can say. The Ubuntu agent has since run for
real too — the owner's own Ubuntu PC, 2026-12-20, driven through the
bridge. A full clean second-PC test is still owed.

**0.4.0 is the window** described at the top: the app on both systems,
the four permission switches enforced in the agent, local control
through the state folder instead of a new port, one icon, and the old
terminal shortcuts gone. Honestly: the logic, the control channel, the
permissions and both windows' behaviour are covered by the test suite
(fake/mock backends, no display needed). That first real Windows run
happened the same evening (2026-12-20): the owner installed it himself,
pairing worked, and UI Automation answered for real (`source=uia`,
Bengali and all) — so the 0.3.1 PowerShell fix is proven too. It also
taught **0.4.1**: the window checks the state every 3 seconds by running
`tailscale.exe`, and under `pythonw.exe` (no console of its own) Windows
gave that console program a brand-new black window every time, opening
and closing by itself. Every background child now gets
`CREATE_NO_WINDOW` — the status check, shortcut PowerShell, the agent's
own Tailscale lookup and the `/command` shell.

The same PC taught **0.4.2** later that evening, and it is worth saying
plainly because the switches are the owner's main control: none of them
worked on Windows. Windows PowerShell 5.1's `Set-Content -Encoding
UTF8` writes a byte-order mark, so the installer's own `config.json`
and `install.json` carried a BOM that Python's `json.loads` refuses —
the agent silently ignored the owner's chosen commands, name and port
at startup, and every permission switch and settings save then failed
with "config.json is not valid JSON" (the audit log said exactly that).
0.4.2 fixes both ends: the installer writes UTF-8 without a BOM, and
the agent, window and client read JSON as `utf-8-sig`, so an existing
BOM file is read correctly and heals itself on the first save — pairing
and settings are kept. The `.ps1` scripts keep their own BOM on
purpose; without it PowerShell 5.1 would mangle their Bengali. Linux
was never affected. Regression tests reproduce the exact real-PC file;
the fix itself still needs its first run on that PC to be called proven.
See `docs/DESIGN.md`, `docs/PROTOCOL.md` and `docs/AI-GUIDE.md`.

## License

MIT — see `LICENSE`. Built by **Techseba** (Md Imran Hossain) with Ido.
