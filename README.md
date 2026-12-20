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

## নিরাপত্তা আগে / Security first

- **Never on the public internet.** The agent listens only on your Tailscale
  address (100.64.0.0/10). Encryption, NAT traversal and device identity are
  Tailscale's (WireGuard) job — we don't reinvent cryptography.
- **Pairing, then a token.** A one-time code (10 minutes, 5 attempts), then a
  256-bit token. The PC stores only its hash. Pair again and the old client
  is revoked.
- **Visible, always.** A console window stays open and shows every action.
  Close it and access ends. No hidden service, no antivirus evasion.
- **You can stop it any time.** Pause shortcut, uninstaller, auto-start only
  if you said yes (a visible shortcut you can delete).
- **Commands are a separate permission**, off by default.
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
   Send the copied text to your assistant.

Tailscale, Python, firewall rule (tailnet only), shortcuts — all automatic.

### Ubuntu
1. Double-click `installer/Techseba-Bridge-Setup.desktop`, or run
   `bash installer/install-ubuntu.sh`.
2. Same one form, same four boxes, no password. Sudo is asked for only if
   a package or Tailscale really needs it, by sudo itself in the terminal.
   The Tailscale login link opens in your browser.
3. **Address (IP:port)** + pairing code at the end, with Copy — a taken
   port is caught the same way, and every shortcut and rule carries the
   port that was actually chosen.

**Wayland, honestly:** Wayland deliberately blocks other apps from clicking
and typing. On Wayland you get screen/files/open, not input — we won't install
a root daemon to break that protection. Choose **"Ubuntu on Xorg"** at login
and everything works; no re-setup needed.

### Assistant side (Linux)
```bash
python3 client/bridge.py pair pc2 100.101.102.103:8765 K7QX-4M2P
python3 client/bridge.py screenshot -o shot.png --max-width 1600
python3 client/bridge.py click --from-image shot.png 412 288
python3 client/bridge.py type "হ্যালো বন্ধু"
python3 client/bridge.py key enter
python3 client/bridge.py open https://example.com
python3 client/bridge.py ls
python3 client/bridge.py download "C:\Users\me\report.pdf" ./report.pdf
python3 client/bridge.py log
```
Direct tailnet or CONNECT proxy is figured out automatically — no forwarder
process to keep alive. Screenshot coordinates convert themselves via a
sidecar file, multi-monitor origins included.

## কী আছে, কী নেই / What it is and isn't

Is: on-demand PNG screenshots, mouse, keyboard (Unicode), files, optional
commands, Windows + Ubuntu X11, zero Python dependencies.

Isn't: smooth video, sound, lock-screen access (the agent runs in your own
signed-in session, on purpose), or a cloud service. PC off or asleep = no
access. There is no relay server of ours, deliberately.

## অবস্থা / Status

MVP, built 2026-12-20. Protocol, agent and client are tested end-to-end with
a fake backend (77 tests). **The Windows and Ubuntu installers and the real
screen/input backends still need their first run on a real machine** — that
test is next, with the owner watching. See `docs/DESIGN.md` and
`docs/PROTOCOL.md`.

## License

MIT — see `LICENSE`. Built by **Techseba** (Md Imran Hossain) with Ido.
