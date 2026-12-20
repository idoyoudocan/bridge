#!/usr/bin/env bash
# Techseba Bridge - start / pair / pause / resume, for the desktop shortcuts.
#
# Copied next to the agent by install-ubuntu.sh.  Everything is visible:
# start and pair run the agent in this terminal window (close it and access
# ends at once), pause writes the PAUSED file the agent checks, resume
# removes it.  No service, nothing hidden, no passwords anywhere here.
set -u

ACTION="${1:-start}"
PORT="${TECHSEBA_BRIDGE_PORT:-8765}"
# First run only: the installer asks for the pairing code through this one
# temporary file so it can show it big.  It deletes the file as soon as it
# has read it.
CODE_FILE="${2:-}"

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The agent's own default state directory (default_state_dir() in the agent).
STATE_DIR="$HOME/.techseba-bridge"
PAUSED_FILE="$STATE_DIR/PAUSED"
AGENT="$INSTALL_DIR/techseba_bridge_agent.py"

say() {
    # A window if we can, a notification if not, the terminal always.
    printf '%s\n' "$1"
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        zenity --info --title="Techseba Bridge" --width=420 --text="$1" 2>/dev/null || true
    elif command -v notify-send >/dev/null 2>&1; then
        notify-send "Techseba Bridge" "$1" 2>/dev/null || true
    fi
}

listening() {
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | grep -q "[:.]$PORT[[:space:]]"
    else
        python3 - "$PORT" <<'PY' 2>/dev/null
import socket, sys
sock = socket.socket()
sock.settimeout(0.3)
# The agent binds the Tailscale address, not localhost, so this only
# proves "something is there" when it happens to be reachable locally.
raise SystemExit(0 if sock.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
PY
    fi
}

case "$ACTION" in
pause)
    mkdir -p "$STATE_DIR"
    printf 'Paused by the owner. Delete this file, or use Resume, to allow access again.\n' > "$PAUSED_FILE"
    say "Techseba Bridge বন্ধ করা হয়েছে (paused).

সহকারী এখন স্ক্রিন দেখতে, ক্লিক করতে বা ফাইল নিতে পারবে না।
আবার চালু করতে Resume-এ ডাবল-ক্লিক করুন।"
    exit 0
    ;;
resume)
    rm -f "$PAUSED_FILE"
    if listening; then
        say "Techseba Bridge আবার চালু হলো। / Running again."
    else
        say "Pause উঠে গেছে, কিন্তু জানালাটা খোলা নেই।
Start-এ ডাবল-ক্লিক করুন। / Pause removed; double-click Start."
    fi
    exit 0
    ;;
start|pair) ;;
*)
    echo "Usage: $0 start|pair|pause|resume" >&2
    exit 2
    ;;
esac

if listening; then
    say "Techseba Bridge আগে থেকেই চলছে (port $PORT).

নতুন কোড চাইলে আগে bridge-এর জানালাটা বন্ধ করুন, তারপর Pair চালান।"
    exit 0
fi

if [ ! -f "$AGENT" ]; then
    say "Agent file পাওয়া যাচ্ছে না: $AGENT
Installer-টা আবার চালান।"
    exit 1
fi

if [ "$ACTION" = start ] && [ -f "$PAUSED_FILE" ]; then
    echo "Note: the bridge is PAUSED. Use Resume to allow access."
fi

printf '\033]0;Techseba Bridge - close this window to stop access\007'

ARGS=(--port "$PORT")
[ "$ACTION" = pair ] && ARGS+=(--pair)

if [ -n "$CODE_FILE" ]; then
    # Same visible terminal as normal; we only also watch the lines go past
    # so the installer can show the code big, with a Copy button.
    handed=0
    python3 -u "$AGENT" "${ARGS[@]}" | while IFS= read -r line; do
        printf '%s\n' "$line"
        if [ "$handed" = 0 ]; then
            trimmed="$(printf '%s' "$line" | tr -d '[:space:]')"
            case "$trimmed" in
            [A-Z2-9][A-Z2-9][A-Z2-9][A-Z2-9]-[A-Z2-9][A-Z2-9][A-Z2-9][A-Z2-9])
                handed=1
                printf '%s' "$trimmed" > "$CODE_FILE"
                ;;
            esac
        fi
    done
else
    python3 -u "$AGENT" "${ARGS[@]}"
fi

echo
echo "Techseba Bridge has stopped. Access to this PC has ended. / বন্ধ হলো।"
printf 'Press Enter to close this window. '
read -r _ || true
