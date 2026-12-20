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
- **Your password stays yours.** The setup form's password is checked on the
  PC itself (Windows: proof the owner is sitting there; Ubuntu: `sudo` to
  install packages), then discarded. It is never written to a file or log,
  never sent to the assistant. Tailscale login happens only in Tailscale's
  own window.

> ⚠️ This is remote-access software. Install it only on computers you own,
> for an assistant you trust, and read the code — it's small on purpose.

## সেটআপ / Setup

### Windows
1. Double-click `installer/Install.bat`.
2. One form (বাংলা + English): PC name, username, password, and your choices
   (commands? auto-start? keep awake? — all off by default).
3. Log in to Tailscale in Tailscale's own window, with the **same account**
   as your assistant's machine.
4. The setup shows your Tailscale IP and a pairing code, with a Copy button.
   Send those to your assistant.

Tailscale, Python, firewall rule (tailnet only), shortcuts — all automatic.

### Ubuntu
1. Double-click `installer/Techseba-Bridge-Setup.desktop`, or run
   `bash installer/install-ubuntu.sh`.
2. Same one form. Tailscale login link opens in your browser.
3. IP + pairing code at the end, with Copy.

**Wayland, honestly:** Wayland deliberately blocks other apps from clicking
and typing. On Wayland you get screen/files/open, not input — we won't install
a root daemon to break that protection. Choose **"Ubuntu on Xorg"** at login
and everything works; no re-setup needed.

### Assistant side (Linux)
```bash
python3 client/bridge.py pair pc2 100.101.102.103 K7QX-4M2P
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
