# Techseba Bridge protocol v1

Transport: plain HTTP/1.1 **inside a Tailscale (WireGuard) tailnet only**.
The agent binds only to a Tailscale IPv4 address (100.64.0.0/10), or to
127.0.0.1 when explicitly started with `--localhost` for development.
It never binds 0.0.0.0 and it rejects peers outside 100.64.0.0/10
(loopback allowed only in localhost mode). Encryption, NAT traversal and
device identity are Tailscale's job; this project does not reinvent them.

Default port: **8765**.

## Auth

- Pairing: on first run (no token yet), with `--pair`, or when the owner
  presses "new pairing code" in the desktop app (0.4.0, through the local
  control files below — never over this protocol), the agent opens a
  one-time pairing code like `K7QX-4M2P` (unambiguous alphabet, 10 minute
  expiry, max 5 attempts, then pairing closes). Opening a code changes
  nothing by itself; the old token dies only when somebody actually pairs
  with the new code.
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
| GET | /info | | hostname, os, user, screen size, capabilities, `permissions` (0.4.0), commands_enabled |
| GET | /screenshot | `?max_width=1600` optional | PNG bytes, headers X-Screen-Width/Height, X-Image-Width/Height, X-Screen-X/Y (virtual screen origin), X-Image-Origin-X/Y, plus X-Region-* on a region shot (see below) |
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
| POST | /command | `{"command":"…","timeout":60,"cwd":null}` | `{"exit_code","stdout","stderr"}` — **403 unless the owner's commands switch is on** (see Permissions) |
| GET | /log | `?lines=50` | recent audit entries |

Errors: JSON `{"error":"message"}` with proper status (400/401/403/404/409/413/429/500,
plus 501 when this machine's session honestly cannot do the thing — see Wayland below).
An error may carry extra fields worth acting on (a 409 from `/ui/click`
carries the `candidates`, a permission 403 carries `permission`);
clients should show them, not drop them.

## Permissions — the owner's four switches (0.4.0)

The owner has four switches in the desktop app, and the agent — not the
window — enforces them on every request. `GET /info` reports them as
`"permissions": {"screen": bool, "input": bool, "files": bool,
"commands": bool}` (additive in 0.4.0; `commands_enabled` stays, as it
always was), and `capabilities` stops advertising what a switch turned
off, so a client can be told plainly instead of finding out by failing.
Read `/info` before assuming: a capability that is absent may be the
owner's decision, not the machine's limit.

| Switch | Default | `config.json` | Covers |
|---|---|---|---|
| `screen` | on | `allow_screen` | `/screenshot`, `/ui`, `/text`, `/screen/changes`, `/observe`, `/wait` |
| `input` | on | `allow_input` | `/mouse/*`, `/keyboard/*`, `/open` |
| `files` | on | `allow_files` | `/files`, `/files/download`, `/files/upload` |
| `commands` | **off** | `allow_commands` | `/command` |

Screen, input and files are on unless `config.json` says an explicit
`false`, so a config written by an older version behaves exactly as it
always has; commands keep the opposite, older rule (off unless the
owner said yes, in the app, in `config.json`, or `--allow-commands` for
one run — and a switch flipped in the app wins over how the run was
started). Flipping a switch while the agent runs persists it first,
then applies it at once, mid-batch included.

A refused request is **403** with the switch named twice, once for a
human and once for a program:

```json
{"error": "the owner has turned off screen access in Techseba Bridge",
 "permission": "screen"}
```

(Commands say "commands are off; the owner can enable them…", because
they are off by default and "turned off" would often be a small lie.)
That `permission` field is how a client tells "the owner said no" from
any other 403 without reading English. It is the owner talking, like
PAUSED: do not retry around it, do not look for another endpoint that
does the same thing — there deliberately isn't one. Say which switch
is off and stop.

Details worth knowing:

- **`/ui/click` needs two switches, screen first.** Finding an element
  by name reads the owner's screen, and even an id hands back that
  element's name and place from the stored snapshot, so input alone
  must not become a way to look with the screen switched off. With both
  off, the 403 names `screen`. A click at plain x/y (`/mouse/click`, or
  a batch step without id/name) looks at nothing, so input alone is
  enough there.
- **`/actions` is checked step by step**, not as a whole: input being
  off does not stop a `wait`, `sleep` always runs, an element click
  needs screen + input, and a step the owner has switched off comes
  back as that step's `{"i":…,"ok":false,"status":403,…,
  "permission":…}` — with `stop_on_error`, the batch stops there.
- **`/health`, `/info`, `/pair` and `/log` answer to no switch.** A
  client must always be able to be told what the owner turned off.
  PAUSED is still the bigger switch: while paused everything except
  `/health` and `/info` is 403 whatever the permissions say, and that
  403 carries no `permission` field.
- The check happens after auth and after the route is known to exist,
  so an unpaired caller learns nothing and a typo is still a 404.

### Local control is not part of this protocol

The desktop app (0.4.0) starts and stops the agent, opens and closes
pairing codes, revokes the client, flips these switches and saves the
names through two small files in the state directory
(`control-request.json` / `control-result.json`, plus `runtime.json`
saying which agent is listening, written only after a real bind). That
is deliberately **not** a network protocol and not a new port: nothing
in this document can reach it, the file endpoints refuse the state
directory, and only a program already running as the owner on the
owner's own PC can write there. A client of this protocol sees only
the results — `permissions` in `/info`, a 403, a pairing that no longer
works. (Stale or oversized control requests are answered with an error
and never run, results are written atomically and `0600` where the
system supports it because one can carry a pairing code, and codes and
tokens still never reach the audit log. The agent also gained
`--quiet-banner`, for the app starting it without a terminal: no banner,
so no pairing code in `agent.log`, just one line saying where it
listens; the audit log is unchanged.)

## Token-efficient endpoints (0.3.0)

The client is usually an AI assistant, and an AI pays for every token it
reads. A full screenshot is the most expensive and least exact way to
look at a screen, so since 0.3.0 the agent can describe the screen as
short text (Windows UI Automation / Linux AT-SPI where available), act
on elements by name, wait on the PC instead of being polled, and run
many actions in one call. Screenshots remain for what text cannot
describe — see the honest limits at the end of this section, and
`docs/AI-GUIDE.md` for the order to use these in.

All of these need auth and are audit-logged like the rest (typed text
still only as a character count; screen text and element names stay
out of the log).

`PAUSED` blocks the reading endpoints too, not only the acting ones:
while paused everything except `GET /health` and `GET /info` (the
latter still with auth, so a client can be told plainly that it is
paused) answers 403. A screenshot was always refused while paused,
and the text of the owner's screen *is* the owner's screen — pausing
means stop looking as well as stop touching. A wait or batch already
in progress stops at once too; the owner reaching for the off switch
should not have to wait out somebody's timeout.

`GET /info` `capabilities` names only what this machine can really do
right now. Beside the base `screenshot` / `mouse` / `keyboard` /
`open` / `files` (and `command` only when the owner enabled it), the
0.3.0 names are: `ui` and `text` where an accessibility tree can be
read, `observe` and `wait` wherever there is a tree or a screenshot
to observe with, `screen-changes` where screenshots work, `actions`
where input is available, and `ui-click` where input and a tree both
are. No `ui` on a Wayland session without AT-SPI, no `actions` where
input itself is unavailable.

### `GET /observe?max_chars=3000` — start here

One call that decides how this screen can be looked at. The default
answer is plain text (`text/plain`), first line the mode:

```
mode: ui
# ui a1b2c3d4e5f6 3 elements source=uia
w1 "Save changes?" app=notepad [400,300,480,200] active
  e2 button "Yes" @640,450 [580,430,120,40]
```

```
mode: screenshot-needed
reason: the window exposes almost no accessibility elements …
w1 "Game" app=game [0,0,1920,1080] active
hint: GET /screenshot?preview=1 first, then /screenshot?region=x,y,w,h …
```

`ui` means the text below is a real description; `screenshot-needed`
means it would not be, so take a picture (`?preview=1` or a region
first) instead of trusting an empty tree. A machine that cannot read
elements at all is `screenshot-needed` here, not an error — that is
exactly the case this endpoint routes around. `max_chars` caps the
text (default 3000, truncated at a line boundary with a marker);
`scope` and `max` work as on `/ui`.

`?format=json` returns `{"mode":"ui","hash":…,"source":…,"count":…,
"ui":"# ui …"}` — the tree is the same short text, in the `ui` field,
without the `mode:` line — or `{"mode":"screenshot-needed","reason":…,
"windows":[{"id","title","app","rect","active"}],"hint":…}`.

### `GET /ui` — windows and elements as short text

Query: `scope=active|all` (default `active`), `max=200` elements,
`interactive=0|1` (1 = only things that can be clicked or typed into),
`format=text|json`, `since=<hash>`.

Text format, one element per line — id, role, name, `@x,y` centre to
click, `[x,y,w,h]` rectangle, all in absolute screen pixels:

```
# ui a1b2c3d4e5f6 3 elements source=uia
w1 "Save changes?" app=notepad [400,300,480,200] active
  e1 text "Save changes to note.txt?" @630,360 [430,340,400,40]
  e2 button "Yes" @640,450 [580,430,120,40]
  e3 button "No" @770,450 [710,430,120,40]
```

A line may end with a state word, `disabled`, and/or `value="…"`
(password fields show `[password]`, never the value). Truncation and
collection limits are said in `#` lines, never silent.

The hash identifies this exact view (same scope/limits, same elements).
Send it back as `since=` and, if nothing moved, the whole answer is:

```
unchanged a1b2c3d4e5f6
```

`format=json` returns `{"changed":true,"hash":…,"source":…,"scope":…,
"count":…,"windows":[{"id","title","app","rect","active","elements":
[{"id","role","name","rect","center","enabled", …}]}]}` (an unchanged
`since=` is `{"changed":false,"hash":…}`) — more tokens than the text,
for programs that would rather not parse lines.

Element ids (`e2`) belong to the last snapshot the agent took, held in
memory only, and stay clickable for **120 seconds**. After that — or
with no snapshot yet, or a `hash` that is not the stored snapshot's —
an id click is a 409 telling the caller to look again: clicking where
a button was five minutes ago is how an assistant clicks the wrong
thing confidently. Restarting the agent forgets the snapshot.

### `POST /ui/click` — click by name or id, no coordinates

```json
{"name":"Yes"}                          {"name":"Save","role":"button","scope":"all"}
{"id":"e2"}
→ {"ok":true,"clicked":{"id":"e2","role":"button","name":"Yes","center":[640,450]},"hash":"a1b2c3d4e5f6"}
```

- **404** — no such element now. The screen moved on; observe again.
- **409** — several elements match a name. The error carries
  `candidates` (up to 10, each `{"id","role","name","center","window"}`,
  plus `"enabled":false` when disabled) and the snapshot `hash`, so the
  caller can narrow with `role` or click a candidate id without looking
  at the screen again — those ids work, because the fresh tree the name
  was looked up in is now the stored snapshot. The agent never guesses
  which "Save" was meant. Exact names (case-insensitive) win over
  partial ones, so "Save" beside "Save as…" is not ambiguous.
- **409** — the element is **disabled**. The agent says so instead of
  clicking a greyed-out button and reporting success.
- **409** — an id with no snapshot, a snapshot older than 120 seconds,
  or a mismatched `hash` (above).

A name is always looked up in a fresh tree; optional fields are `role`,
`scope`, `exact`, `button` and `count`, as on `/mouse/click`. Give `id`
or `name`, not both.

### `GET /text?scope=active&max_chars=4000`

The readable text on screen, plain `text/plain` — for reading a dialog,
a document or an error, when positions and ids do not matter.

### `GET /screen/changes` — did anything move, and where?

```json
{"changed":false}
{"changed":true,"percent":2.3,"regions":[[400,300,480,200]],"bounds":[400,300,480,200]}
{"changed":false,"baseline_set":true,"note":"no earlier frame to compare with; …"}
```

Compared with the previous frame the agent kept for this purpose
(tile hashes only, never the frame; every screenshot also becomes the
baseline, being the last frame the client has seen), and the frame
just captured then becomes the new baseline — so a second call after a
change says unchanged instead of reporting the same dialog for ever.
With no earlier frame at all the answer is `baseline_set`, honestly:
nothing can be said about change yet, and the next call can. This answers "is it done yet?" and
"which corner is worth a picture?" (`regions`/`bounds` feed straight
into `?region=`) for a handful of tokens instead of a screenshot.

### `GET /screenshot` — smaller pictures

- `?region=x,y,w,h` — only that rectangle of the virtual screen.
- `?preview=1` — the whole screen, downscaled small: enough to see
  where you are, not to read fine print.
- `?max_width=1600` — as before.

Headers, exactly: `X-Screen-Width/Height/X/Y` always describe **the
whole virtual screen**, region or not. `X-Image-Width/Height` is the
PNG, and `X-Image-Origin-X/Y` is where the image's top-left corner
sits on the virtual screen (the screen origin normally, the region's
clipped corner for a region shot). A region shot additionally carries
`X-Region-X/Y/Width/Height`: the rectangle actually sent, after
clipping at the screen edge (a region wholly outside the screen is a
400). That is what lets a client turn a pixel seen in a region image
back into the exact screen pixel, with no arithmetic for the AI —
origin plus pixel × (region size ÷ image size). `preview=1` is about
640 pixels wide; `max_width` combines with either.

### `POST /wait` — the PC waits, the AI does not poll

```json
{"text":"Done","timeout":60}     {"window":"Installer","timeout":30}
{"element":"Finish","timeout":30}  {"changed":true,"timeout":30}
→ {"found":true,"waited_ms":1200, …}   or   {"found":false,"waited_ms":30000,"timeout":30}
```

The agent checks on the PC and answers once, when the thing appears or
the timeout runs out. `found:false` is a normal answer, not an error.
This replaces the screenshot-every-few-seconds loop, which was the
single most expensive habit this protocol allowed. Exactly one
condition per call; `timeout` defaults to 30 seconds and is capped at
**120** (a client that wants longer asks again, visibly), `poll`
0.05–5 s, default 0.5. A found element/window comes back small
(`element` as on `/ui/click`, plus `hash`; `matches` counts extra
matches when there were several), `changed` carries the
`/screen/changes` answer. Window waits look at all windows, text and
element waits at the active one unless `scope` says otherwise.

### `POST /actions` — many actions, one call, one look

```json
{"actions":[
   {"do":"click","name":"Yes"},
   {"do":"wait","text":"Done","timeout":60},
   {"do":"type","text":"হ্যালো"},
   {"do":"key","key":"enter"}],
 "return":"ui", "stop_on_error":true}
→ {"ok":true,"results":[{"i":0,"ok":true,"clicked":{…}},{"i":1,"ok":true,"waited_ms":1200,…}, …],"ui":"# ui …","hash":"…"}
```

`do` is one of `click` (`name`/`id`, or `x`,`y`; optional `button`,
`count`, `role`, `scope`), `type` (`text`), `key` (`key`, `modifiers`),
`scroll` (`x`,`y`,`amount`), `move` (`x`,`y`), `drag`
(`x1`,`y1`,`x2`,`y2`), `open` (`target`), `wait` (as `/wait`), `sleep`
(`ms`, at most 10000; `seconds` is accepted too under the same cap,
because half the world writes it that way) — otherwise the same fields
as the single-action endpoints. `command` and `screenshot` are refused
in a batch: commands keep their own door, with the owner's own switch
and audit line, and a base64 picture costs more than it saves.
`return` is `ui` (the tree after the actions, with its `hash`),
`changes`, or `none` (the default); a failed final look is
`ui_error`/`changes_error`, not a lost batch.

Limits a client cannot talk its way past: at most **50 actions**, and
**180 seconds** of wall clock for the whole batch (waits and sleeps are
cut at the deadline). The answer is 200 even when a step failed,
because the batch is what was asked for: each result is
`{"i":<index>,"ok":true, …}` — a click adds `clicked`, a type `chars`
(never the text), a wait `waited_ms` and what it found — or
`{"i":…,"ok":false,"status":…,"error":…, …}`, extra error fields like
`candidates` included. A timed-out wait is a failed step (408), so with
`stop_on_error` (the default) "wait for the dialog, then click Yes"
does the obvious thing; `results` says exactly how far it got, and a
batch is never silently replayed, here or by the client.

### Honest limits

- **Canvas, games, video, and text inside an image** are not in any
  accessibility tree. `/observe` says `screenshot-needed` rather than
  pretending; a region screenshot is the answer, and there is no OCR
  in this project.
- **Some apps expose a partial tree** — parts of Chrome and other
  Electron/custom-drawn apps, older programs, anything that draws its
  own widgets. Names can be missing or unhelpful. Text first is a
  default, not a promise.
- **Wayland** keeps its limits below: no synthetic input, and screen
  description only as far as the session honestly allows.
- A hash says the *tree* is unchanged, not that every pixel is (a
  video playing inside an unchanged window is still `unchanged`).
  `/screen/changes` is the pixel question.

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

- Visible to the owner: since 0.4.0 the desktop app window (state, who
  is paired, the log in plain words, Pause/Stop), which starts the agent
  without a console; run by hand, the agent still shows its banner and
  Ctrl+C or closing that console stops access immediately. There is no
  tray icon, so an agent the owner chose to keep running in the
  background is checked on by reopening the app. A `PAUSED` file in the
  state directory makes every endpoint except health/info return 403
  until removed — reading the screen included, for the reason given
  above.
- Audit log (JSON lines) of every action: time, peer IP, action, outcome.
  Typed text is logged only as a character count. Tokens/codes never logged.
- Four permission switches, enforced here (see Permissions above).
  Commands are **off by default**; the owner enables them in the app,
  during install, or in `config.json` (`"allow_commands": true`).
- The agent's own state directory (token hash, config) cannot be read or
  written through the file endpoints.
- No hidden persistence: auto-start only if the owner said yes in the
  installer or flipped the switch in the app, as a normal visible
  Startup shortcut / autostart entry that opens the app window itself
  (`--start`) — never a silent agent — and that the same switch removes.
- Coordinates are absolute virtual-screen pixels. If a screenshot was
  downscaled, the client must scale click coordinates back using the
  headers: X-Image-Origin-* plus pixel x (captured size / image size),
  where the captured size is X-Region-* for a region shot and
  X-Screen-* otherwise.
