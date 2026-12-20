# Techseba Bridge protocol v1

Transport: plain HTTP/1.1 **inside a Tailscale (WireGuard) tailnet only**.
The agent binds only to a Tailscale IPv4 address (100.64.0.0/10), or to
127.0.0.1 when explicitly started with `--localhost` for development.
It never binds 0.0.0.0 and it rejects peers outside 100.64.0.0/10
(loopback allowed only in localhost mode). Encryption, NAT traversal and
device identity are Tailscale's job; this project does not reinvent them.

Default port: **8765**.

## Auth

- Pairing: on first run (no token yet) or with `--pair`, the agent prints a
  one-time pairing code like `K7QX-4M2P` (unambiguous alphabet, 10 minute
  expiry, max 5 attempts, then pairing closes).
- `POST /pair` `{"code": "K7QX-4M2P", "client_name": "Ido"}` →
  `{"token": "<64 hex chars>", "device": {...}}`. The agent stores only the
  SHA-256 hash of the token. Pairing again replaces the old token
  (old client is revoked).
- Every other endpoint except `GET /health` requires
  `Authorization: Bearer <token>`, compared in constant time.
- `GET /health` → `{"name":"techseba-bridge","version":"...","paired":bool,
  "pairing_open":bool}` — no device details before auth.

## Endpoints (auth required)

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | /info | | hostname, os, user, screen size, capabilities, commands_enabled |
| GET | /screenshot | `?max_width=1600` optional | PNG bytes, headers X-Screen-Width/Height, X-Image-Width/Height, X-Screen-X/Y (virtual screen origin) |
| POST | /mouse/move | `{"x":int,"y":int}` | `{"ok":true}` |
| POST | /mouse/click | `{"x":int,"y":int,"button":"left\|right\|middle","count":1}` | ok |
| POST | /mouse/scroll | `{"x":int,"y":int,"amount":int}` (positive = down, in wheel notches) | ok |
| POST | /mouse/drag | `{"x1","y1","x2","y2","button":"left"}` | ok |
| POST | /keyboard/type | `{"text":"..."}` Unicode, incl. Bengali | ok (text never logged) |
| POST | /keyboard/key | `{"key":"enter","modifiers":["ctrl","shift"]}` | ok |
| POST | /open | `{"target":"https://… \| C:\\path \| notepad"}` | ok |
| GET | /files | `?path=C:\Users\…` (default: home) | `{"path":…,"entries":[{"name","is_dir","size","modified"}]}` |
| GET | /files/download | `?path=…` max 100 MB | raw bytes |
| POST | /files/upload | `?path=…` raw body, max 100 MB, never overwrites unless `&overwrite=1` | ok |
| POST | /command | `{"command":"…","timeout":60,"cwd":null}` | `{"exit_code","stdout","stderr"}` — **403 unless owner enabled commands in config** |
| GET | /log | `?lines=50` | recent audit entries |

Errors: JSON `{"error":"message"}` with proper status (400/401/403/404/409/413/429/500,
plus 501 when this machine's session honestly cannot do the thing — see Wayland below).

## Platforms

- **Windows**: full (GDI screenshot, SendInput Unicode typing, mouse, open).
- **Linux X11** ("Ubuntu on Xorg"): full, through the ordinary desktop tools —
  scrot/maim/ImageMagick `import`, xdotool, xdg-open. Missing tools are a clear
  start-up error naming the packages (`sudo apt install xdotool scrot x11-utils`),
  never a silent fake desktop.
- **Linux Wayland**: partial, and it says so. Wayland blocks synthetic input
  between programs; the workarounds need a root input daemon, which this
  project will not install. Mouse/keyboard endpoints answer **501** with the
  reason and the fix (log in with "Ubuntu on Xorg"); screenshots are attempted
  via grim/gnome-screenshot where present; files, open and (if enabled)
  commands still work. `/info` reports `session_type`, `input_available`,
  real `capabilities` and `limitations`, and `screen: null` until the first
  screenshot makes the size known.
- State directory (config, token hash, audit log, PAUSED): Windows
  `%APPDATA%\TechsebaBridge`, Linux `~/.techseba-bridge` — one folder the
  owner can find and delete. Tailscale-only binding is the same everywhere.

## Safety rules baked in

- Visible console window with a clear banner; Ctrl+C or closing it stops
  access immediately. A `PAUSED` file in the state directory makes every
  action endpoint return 403 until removed (health/info still answer).
- Audit log (JSON lines) of every action: time, peer IP, action, outcome.
  Typed text is logged only as a character count. Tokens/codes never logged.
- Commands are **off by default**; the owner enables them during install or
  in `config.json` (`"allow_commands": true`).
- The agent's own state directory (token hash, config) cannot be read or
  written through the file endpoints.
- No hidden persistence: auto-start only if the owner answers yes in the
  installer, as a normal visible Startup shortcut they can delete.
- Coordinates are absolute virtual-screen pixels. If a screenshot was
  downscaled, the client must scale click coordinates back using the
  X-Screen-* / X-Image-* headers.
