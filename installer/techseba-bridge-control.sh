#!/usr/bin/env bash
# Techseba Bridge - start / pair / pause / resume, from a terminal.
#
# The app window (techseba_bridge_app.py) is the ordinary way to do all of
# this, and the only icon setup leaves.  This script stays for anyone who
# prefers a terminal, and for old habits; no shortcut points at it.
#
# Copied next to the agent by install-ubuntu.sh.  Everything is visible:
# start and pair run the agent in this terminal window (close it and access
# ends at once), pause writes the PAUSED file the agent checks, resume
# removes it.  No service, nothing hidden, no passwords anywhere here.
#
# The port comes from --port if given, else
# the environment, else what the installer recorded - so a PC that had to
# move off 8765 keeps working from here too.  A port held by some
# other program is said plainly, with its name when we can see it; this
# script never quietly opens a different port, because the app icon and
# the firewall would no longer match.  The installer is the one place that
# changes ports, and it changes everything together.
set -u

ACTION="${1:-start}"; [ $# -gt 0 ] && shift
PORT=""; CODE_FILE=""
while [ $# -gt 0 ]; do
    case "$1" in
        --port) PORT="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        # First run only: the agent writes the pairing code here itself,
        # after it is really listening, so the installer can show it big.
        # Nobody scrapes this window's text any more.
        --code-file) CODE_FILE="${2:-}"; shift; [ $# -gt 0 ] && shift ;;
        *) [ -z "$CODE_FILE" ] && CODE_FILE="$1"; shift ;;
    esac
done

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The agent's own default state directory (default_state_dir() in the agent).
STATE_DIR="$HOME/.techseba-bridge"
PAUSED_FILE="$STATE_DIR/PAUSED"
AGENT="$INSTALL_DIR/techseba_bridge_agent.py"

saved_setting() {   # $1 key -> install.json first, then config.json
    python3 - "$1" "$INSTALL_DIR/install.json" "$STATE_DIR/config.json" <<'PY' 2>/dev/null
import json, pathlib, sys
for name in sys.argv[2:]:
    try:
        value = json.loads(pathlib.Path(name).read_text(encoding="utf-8-sig"))[sys.argv[1]]
    except Exception:
        continue
    if value:
        print(value)
        break
PY
}

[ -n "$PORT" ] || PORT="${TECHSEBA_BRIDGE_PORT:-}"
[ -n "$PORT" ] || PORT="$(saved_setting port)"
PORT="${PORT:-8765}"
# No assistant is built in: only a name the owner typed at setup, else plain
# "আপনার AI সহকারী" (your AI assistant).
ASSISTANT="$(saved_setting assistant_name)"
ASSISTANT="${ASSISTANT:-আপনার AI সহকারী}"

say() {
    # A window if we can, a notification if not, the terminal always.
    printf '%s\n' "$1"
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        zenity --info --no-markup --title="Techseba Bridge" --width=460 --text="$1" 2>/dev/null || true
    elif command -v notify-send >/dev/null 2>&1; then
        notify-send "Techseba Bridge" "$1" 2>/dev/null || true
    fi
}

tailscale_ip() {
    command -v tailscale >/dev/null 2>&1 || return 1
    local ip
    ip="$(tailscale ip -4 2>/dev/null | head -n 1)"
    case "$ip" in 100.*) printf '%s' "$ip" ;; *) return 1 ;; esac
}

# --------------------------------------------------------------------------
# The port: checked for real, never assumed
#
# Learned the hard way on the first real setup: another agent already held
# 8765, the bridge never started, and the installer still said "done" with
# a blank code.  So now: a port is free only if we can actually bind the
# Tailscale address on it, a running bridge is one whose /health says
# "techseba-bridge" (a stranger on the port is not us), and success is
# claimed only after the code file AND /health both prove it.
# --------------------------------------------------------------------------

port_free() {   # $1 ip  $2 port - can we really bind there?
    python3 - "$1" "$2" <<'PY' 2>/dev/null
import socket, sys
sock = socket.socket()
# The agent's server sets allow_reuse_address, so mirror it: a just-closed
# window in TIME_WAIT is not "someone is using the port".
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind((sys.argv[1], int(sys.argv[2])))
except OSError:
    raise SystemExit(1)
finally:
    sock.close()
PY
}

bridge_health() {   # $1 ip  $2 port  [$3=pairing] - is OUR bridge answering?
    python3 - "$1" "$2" "${3:-}" <<'PY' 2>/dev/null
import http.client, json, sys
# http.client, not urllib: a proxy in the environment must never get
# between us and this PC's own Tailscale address.
conn = http.client.HTTPConnection(sys.argv[1], int(sys.argv[2]), timeout=2)
try:
    conn.request("GET", "/health")
    reply = conn.getresponse()
    body = reply.read(65536)
    if reply.status != 200:
        raise SystemExit(1)
    data = json.loads(body)
except SystemExit:
    raise
except Exception:
    raise SystemExit(1)
finally:
    conn.close()
if not isinstance(data, dict) or data.get("name") != "techseba-bridge":
    raise SystemExit(1)
if sys.argv[3] == "pairing" and data.get("pairing_open") is not True:
    raise SystemExit(1)
PY
}

port_owner() {   # $1 port -> "name (PID 123)", or nothing if we cannot tell
    python3 - "$1" <<'PY' 2>/dev/null
import re, shutil, subprocess, sys
port = sys.argv[1]

def run(command):
    try:
        return subprocess.run(command, capture_output=True, text=True,
                              timeout=5).stdout
    except Exception:
        return ""

if shutil.which("ss"):
    # Plain ss hides other users' processes; sudo -n never prompts, it
    # only works if sudo is already open (as it is during setup).
    for command in (["ss", "-ltnp"], ["sudo", "-n", "ss", "-ltnp"]):
        for line in run(command).splitlines():
            if not re.search(rf":{port}\s", line):
                continue
            found = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
            if found:
                print(f"{found.group(1)} (PID {found.group(2)})")
                raise SystemExit
if shutil.which("lsof"):
    name = pid = ""
    for line in run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN",
                     "-Fcp"]).splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("c"):
            name = line[1:]
    if name and pid:
        print(f"{name} (PID {pid})")
PY
}

ask_port_choice() {   # $1 message  $2 free port (may be empty) -> retry/other/cancel
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        local -a args=(--question --no-markup --width=560
            --title="Techseba Bridge - port দখল / Port in use"
            --ok-label="আবার চেষ্টা / Retry" --cancel-label="বাতিল / Cancel"
            --text="$1")
        [ -n "$2" ] && args+=(--extra-button="অন্য ফাঁকা port $2 / Use port $2")
        local pressed status
        pressed="$(zenity "${args[@]}" 2>/dev/null)"; status=$?
        # An extra button prints its label; OK prints nothing and exits 0.
        if [ -n "$pressed" ]; then echo other
        elif [ $status -eq 0 ]; then echo retry
        else echo cancel; fi
        return 0
    fi
    local answer=""
    printf '\n%s\n\n' "$1" >&2
    echo "  ১ / 1) আবার চেষ্টা (Retry)" >&2
    [ -n "$2" ] && echo "  ২ / 2) অন্য ফাঁকা port $2 (Use port $2)" >&2
    echo "  ৩ / 3) বাতিল (Cancel)" >&2
    printf 'কোনটা? [1/2/3] ' >&2
    read -r answer || answer=""
    case "$answer" in
        1|১) echo retry ;;
        2|২) [ -n "$2" ] && echo other || echo cancel ;;
        *) echo cancel ;;
    esac
}

ensure_port_ready() {   # $1 ip; 0 ready, 1 cancelled, 2 already running
    local owner who message choice
    while true; do
        port_free "$1" "$PORT" && return 0
        if bridge_health "$1" "$PORT"; then
            if [ "$ACTION" = start ]; then
                say "Techseba Bridge আগে থেকেই চলছে (port $PORT)।

নতুন করে চালু করার দরকার নেই। অবস্থা দেখতে Techseba Bridge app খুলুন;
নতুন কোডও ওখান থেকেই আসে।"
                return 2
            fi
            message="Techseba Bridge আগে থেকেই চলছে (port $PORT)।

নতুন কোডের জন্য আগে Techseba Bridge app থেকে Stop করুন,
তারপর \"আবার চেষ্টা\" চাপুন। একই PC-তে দুটো Bridge একসাথে
চালানো নিরাপদ নয়।"
        else
            owner="$(port_owner "$PORT")"
            if [ -n "$owner" ]; then who="দখল করে আছে: $owner"
            else who="কোন প্রোগ্রাম দখল করে আছে, তা জানা যাচ্ছে না।"; fi
            message="Port $PORT অন্য একটা প্রোগ্রাম ব্যবহার করছে, তাই Bridge চালু হতে পারবে না।

$who

আমি ওই প্রোগ্রামটা বন্ধ করব না — ওটা আপনার সিদ্ধান্ত।
ওটা নিজে বন্ধ করে \"আবার চেষ্টা\" চাপুন।

অন্য port-এ যেতে চাইলে installer-টা আবার চালান: ওটা ফাঁকা port
বাছতে দেবে আর আইকন, firewall, সব একসাথে বদলে দেবে।
এখান থেকে চুপিচুপি অন্য port খুললে ওগুলো আর মিলত না।"
        fi
        choice="$(ask_port_choice "$message" "")"
        [ "$choice" = retry ] || return 1
    done
}

case "$ACTION" in
pause)
    mkdir -p "$STATE_DIR"
    printf 'Paused by the owner. Delete this file, or use Resume, to allow access again.\n' > "$PAUSED_FILE"
    say "Techseba Bridge বন্ধ করা হয়েছে (paused).

$ASSISTANT এখন স্ক্রিন দেখতে, ক্লিক করতে বা ফাইল নিতে পারবে না।
আবার চালু করতে Techseba Bridge app খুলুন।"
    exit 0
    ;;
resume)
    rm -f "$PAUSED_FILE"
    IP="$(tailscale_ip || true)"
    if [ -n "$IP" ] && bridge_health "$IP" "$PORT"; then
        say "Techseba Bridge আবার চালু হলো। / Running again."
    elif [ -n "$IP" ] && ! port_free "$IP" "$PORT"; then
        OWNER="$(port_owner "$PORT")"
        say "Pause উঠে গেছে, কিন্তু port $PORT অন্য প্রোগ্রাম দখল করে আছে${OWNER:+: $OWNER}।

ওটা বন্ধ করে আবার চালান, অথবা অন্য port-এর জন্য installer আবার চালান।"
    else
        say "Pause উঠে গেছে, কিন্তু Bridge চলছে না।
Techseba Bridge app খুলে চালু করুন। / Pause removed; open the app to start it."
    fi
    exit 0
    ;;
start|pair) ;;
*)
    echo "Usage: $0 start|pair|pause|resume [--port N] [--code-file PATH]" >&2
    exit 2
    ;;
esac

if [ ! -f "$AGENT" ]; then
    say "Agent file পাওয়া যাচ্ছে না: $AGENT
Installer-টা আবার চালান।"
    exit 1
fi

IP="$(tailscale_ip || true)"
if [ -z "$IP" ]; then
    say "Tailscale connected নেই, তাই Bridge চালু করা যাচ্ছে না।

Tailscale চালু করে নিজের অ্যাকাউন্টে লগইন করুন (Connected দেখাবে),
তারপর আবার চেষ্টা করুন। Bridge কখনোই সরাসরি internet-এ খোলে না।"
    exit 1
fi

ensure_port_ready "$IP"
case $? in
    0) ;;
    2) exit 0 ;;
    *) echo "বাতিল। Bridge চালু করা হয়নি। / Cancelled."; exit 0 ;;
esac

if [ "$ACTION" = start ] && [ -f "$PAUSED_FILE" ]; then
    echo "লক্ষ করুন: Bridge এখন PAUSED। ঢুকতে দিতে Resume চালান।"
    echo "Note: the bridge is PAUSED. Use Resume to allow access."
fi

printf '\033]0;Techseba Bridge - close this window to stop access\007'

ARGS=(--port "$PORT")
[ "$ACTION" = pair ] && ARGS+=(--pair)
[ -n "$CODE_FILE" ] && ARGS+=(--code-file "$CODE_FILE")

python3 -u "$AGENT" "${ARGS[@]}"
STATUS=$?

echo
case $STATUS in
    0)
        echo "Techseba Bridge বন্ধ হলো। এই PC-তে আর কেউ ঢুকতে পারবে না।"
        echo "Techseba Bridge has stopped. Access to this PC has ended."
        ;;
    3)
        # The agent's stable "could not bind" code: the port was taken in
        # the moment between our check and its start.  It did NOT run, and
        # no code file was written.
        OWNER="$(port_owner "$PORT")"
        echo "Bridge চালু হতে পারেনি: port $PORT এইমাত্র অন্য কিছু নিয়ে নিয়েছে${OWNER:+ ($OWNER)}।"
        echo "কোনো কোড তৈরি হয়নি। ওই প্রোগ্রামটা বন্ধ করে আবার চালান,"
        echo "অথবা অন্য ফাঁকা port-এর জন্য installer-টা আবার চালান।"
        ;;
    4)
        echo "Bridge কোডের ফাইলটা লিখতে পারেনি, তাই অর্ধেক অবস্থায় না চলে থেমে গেছে।"
        echo "Installer-টা আবার চালান।"
        ;;
    *)
        echo "Bridge চালু হতে পারেনি বা মাঝপথে থেমে গেছে। উপরের বার্তাটা দেখুন —"
        echo "কারণটা ওখানেই বলা আছে। ঠিক করে আবার চালান।"
        ;;
esac
if [ -t 0 ]; then
    printf 'Press Enter to close this window. '
    read -r _ || true
fi
exit $STATUS
