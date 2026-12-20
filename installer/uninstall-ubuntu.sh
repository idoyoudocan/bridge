#!/usr/bin/env bash
# Remove Techseba Bridge from this PC - everything install-ubuntu.sh added.
#
# Complete removal: the app window and the agent stopped first (only ours,
# matched by their full paths in the install folder and the PID in
# runtime.json when that really is our agent), the one "Techseba Bridge"
# icon on the desktop and in the app list, an earlier install's four
# terminal shortcuts if any are still there, the autostart entry, the
# ufw rule (Tailscale interface only), the keep-awake settings put back as
# they were, the program files - agent, app, control script, this script -
# and by default the state folder too -
# config, the pairing token hash, PAUSED and the audit log - because
# deleting that is what truly revokes a paired assistant.  Keeping the
# state is the explicit choice (--keep-state, or "n" at the question),
# never the quiet default: an owner who uninstalls should not be left with
# a live pairing they do not know about.
#
# Tailscale, xdotool, scrot and Python are left alone - ordinary packages
# the owner may want.  The last lines say how to remove them too.
#
# Started from the app's Uninstall button, the app itself is still open.
# That is expected and handled: the agent is stopped first, then the app
# window, and only then are files touched - an app left running could
# write its settings back on the way out and leave half a bridge behind.
set -u

PORT="${TECHSEBA_BRIDGE_PORT:-8765}"
INSTALL_DIR="$HOME/.local/share/techseba-bridge"
STATE_DIR="$HOME/.techseba-bridge"
REMOVE_STATE=""; [ "${1:-}" = "--remove-state" ] && REMOVE_STATE=yes
[ "${1:-}" = "--keep-state" ] && REMOVE_STATE=no

# A terminal to be visible in: the app's button may launch this with none,
# and questions nobody can see are questions nobody answered.
if [ ! -t 0 ] && [ -z "${TECHSEBA_BRIDGE_REEXEC:-}" ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    export TECHSEBA_BRIDGE_REEXEC=1
    if command -v gnome-terminal >/dev/null 2>&1; then
        exec gnome-terminal --title="Techseba Bridge - Uninstall" -- bash "$0" "$@"
    elif command -v x-terminal-emulator >/dev/null 2>&1; then
        exec x-terminal-emulator -e bash "$0" "$@"
    elif command -v xterm >/dev/null 2>&1; then
        exec xterm -T "Techseba Bridge - Uninstall" -e bash "$0" "$@"
    fi
fi

echo
echo "  Techseba Bridge - uninstall"
echo "  Tailscale আর প্যাকেজগুলো থাকবে; শুধু bridge যাবে।"
echo

record() {   # $1 dotted key -> value from install.json, or nothing
    [ -f "$INSTALL_DIR/install.json" ] || return 0
    KEY="$1" INSTALL_DIR="$INSTALL_DIR" python3 <<'PY' 2>/dev/null
import json, os, pathlib
try:
    data = json.loads((pathlib.Path(os.environ["INSTALL_DIR"]) / "install.json")
                      .read_text(encoding="utf-8-sig"))
except Exception:
    raise SystemExit
for part in os.environ["KEY"].split("."):
    data = data.get(part) if isinstance(data, dict) else None
if data is not None:
    print("yes" if data is True else "no" if data is False else data)
PY
}

SAVED_PORT="$(record port)"; [ -n "$SAVED_PORT" ] && PORT="$SAVED_PORT"
KEEP_AWAKE="$(record keep_awake)"
IDLE_BEFORE="$(record power_before.idle_delay)"
SLEEP_BEFORE="$(record power_before.sleep_ac)"

# ---- stop it first, and only it --------------------------------------------
# Ours by full path in the install folder, plus the PID runtime.json names
# when that process really is running our agent (a stale file naming a
# reused PID must never get a stranger killed).  Never whoever holds the
# port, never "python3" in general.
our_pids() {   # $1 file name in the install folder
    pgrep -f "$INSTALL_DIR/$1" 2>/dev/null || true
}

runtime_agent_pid() {
    [ -f "$STATE_DIR/runtime.json" ] || return 0
    local pid
    pid="$(STATE_DIR="$STATE_DIR" python3 <<'PY' 2>/dev/null
import json, os, pathlib
try:
    data = json.loads((pathlib.Path(os.environ["STATE_DIR"]) / "runtime.json")
                      .read_text(encoding="utf-8-sig"))
except Exception:
    raise SystemExit
for key in ("pid", "agent_pid"):
    value = data.get(key) if isinstance(data, dict) else None
    if isinstance(value, int) and value > 1:
        print(value)
        break
PY
)"
    [ -n "$pid" ] || return 0
    # Only if it is still, plainly, our agent.
    if [ -r "/proc/$pid/cmdline" ] \
       && tr '\0' ' ' < "/proc/$pid/cmdline" | grep -qF "$INSTALL_DIR/techseba_bridge_agent.py"; then
        echo "$pid"
    fi
}

stop_pids() {   # $1 what, rest = PIDs (may repeat, may already be gone)
    local what="$1"; shift
    [ $# -gt 0 ] || return 0
    kill "$@" 2>/dev/null || true
    local attempt pid alive
    for attempt in 1 2 3 4 5 6 7 8 9 10; do
        alive=""
        for pid in "$@"; do kill -0 "$pid" 2>/dev/null && alive="$alive $pid"; done
        [ -z "$alive" ] && break
        sleep 0.5
    done
    if [ -n "${alive:-}" ]; then
        # The owner said uninstall, and these are provably ours.  Leaving
        # one running over deleted files is the worse outcome.
        # shellcheck disable=SC2086
        kill -9 $alive 2>/dev/null || true
        sleep 0.5
    fi
    echo "    $what বন্ধ হলো।"
}

AGENT_PIDS="$( { our_pids techseba_bridge_agent.py; runtime_agent_pid; } | sort -u )"
APP_PIDS="$(our_pids techseba_bridge_app.py)"
if [ -n "$AGENT_PIDS$APP_PIDS" ]; then
    echo "    Bridge এখনো চলছে${APP_PIDS:+ (app-এর জানালাটাও খোলা)}।"
    echo "    App থেকে uninstall চালালে জানালাটা বন্ধ হয়ে যাবে — সেটাই ঠিক।"
    printf 'আগে বন্ধ করে তারপর মুছব? [y/N] '
    read -r answer || true
    case "${answer:-}" in
        y|Y|yes|Yes|হ্যাঁ) ;;
        *) echo "বাতিল। কিছুই মোছা হয়নি।"; exit 0 ;;
    esac
    # Agent first, so access ends before anything else happens; then the
    # window, so it cannot write settings back while we delete them.
    # shellcheck disable=SC2086
    [ -n "$AGENT_PIDS" ] && stop_pids "Bridge" $AGENT_PIDS
    # shellcheck disable=SC2086
    [ -n "$APP_PIDS" ] && stop_pids "App-এর জানালা" $APP_PIDS
    if [ -n "$(our_pids techseba_bridge_agent.py)$(our_pids techseba_bridge_app.py)" ]; then
        echo "  Bridge বা তার জানালা এখনো বন্ধ হয়নি, তাই কিছুই মুছলাম না —"
        echo "  অর্ধেক মুছে ঝুলে থাকার চেয়ে সেটা ভালো। জানালাটা নিজে বন্ধ"
        echo "  করে, app থেকে Stop করে, তারপর আবার চালান।"
        exit 1
    fi
fi

# ---- shortcuts --------------------------------------------------------------
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
# The one app icon, and an earlier install's four terminal shortcuts if
# this PC ever had them.  Exact names of ours, nothing else.
rm -f "$DESKTOP_DIR/techseba-bridge.desktop" \
      "$HOME/.local/share/applications/techseba-bridge.desktop"
for action in start pair pause resume; do
    rm -f "$DESKTOP_DIR/techseba-bridge-$action.desktop" \
          "$HOME/.local/share/applications/techseba-bridge-$action.desktop"
done
echo "    \"Techseba Bridge\" আইকন সরানো হলো (desktop আর app তালিকা, দুই জায়গা থেকেই)।"
if [ -f "$HOME/.config/autostart/techseba-bridge.desktop" ]; then
    rm -f "$HOME/.config/autostart/techseba-bridge.desktop"
    echo "    Autostart সরানো হলো।"
fi

# ---- firewall ---------------------------------------------------------------
if command -v ufw >/dev/null 2>&1 && sudo -n ufw status >/dev/null 2>&1; then
    SUDO=sudo
elif command -v ufw >/dev/null 2>&1; then
    echo "    ufw-র নিয়মটা সরাতে sudo পাসওয়ার্ড লাগতে পারে (terminal-এই চাইবে)।"
    SUDO=sudo
else
    SUDO=""
fi
if [ -n "$SUDO" ]; then
    if $SUDO ufw delete allow in on tailscale0 to any port "$PORT" proto tcp >/dev/null 2>&1; then
        echo "    ufw-র নিয়ম সরানো হলো।"
    else
        echo "    ufw-তে আমাদের কোনো নিয়ম ছিল না (বা সরানো যায়নি)।"
        echo "    ওটা শুধু Tailscale-এর দিকেই খোলা ছিল, আর এখন কেউ শুনছেও না।"
        echo "    নিজে দেখতে বা সরাতে চাইলে:"
        echo "        sudo ufw status numbered"
        echo "        sudo ufw delete allow in on tailscale0 to any port $PORT proto tcp"
    fi
fi

# ---- power settings back as they were ---------------------------------------
if [ "$KEEP_AWAKE" = yes ] && command -v gsettings >/dev/null 2>&1; then
    if [ -n "$IDLE_BEFORE" ]; then
        # gsettings prints e.g. "uint32 300"; it accepts that back as-is.
        # shellcheck disable=SC2086
        gsettings set org.gnome.desktop.session idle-delay $IDLE_BEFORE 2>/dev/null || true
    fi
    if [ -n "$SLEEP_BEFORE" ]; then
        gsettings set org.gnome.settings-daemon.plugins.power \
            sleep-inactive-ac-type "$SLEEP_BEFORE" 2>/dev/null || true
    fi
    if [ -n "$IDLE_BEFORE$SLEEP_BEFORE" ]; then
        echo "    স্ক্রিন আর ঘুমের সময় আগের মতো করে দেওয়া হলো।"
    else
        printf 'ঘুম বন্ধ করা হয়েছিল, আগের সময়টা জানা নেই। সাধারণ মানে ফিরিয়ে দেব (স্ক্রিন ৫ মিনিট)? [y/N] '
        read -r answer || true
        case "${answer:-}" in
            y|Y|yes|Yes|হ্যাঁ)
                gsettings set org.gnome.desktop.session idle-delay 300
                gsettings set org.gnome.settings-daemon.plugins.power \
                    sleep-inactive-ac-type 'suspend' 2>/dev/null || true
                echo "    সাধারণ মানে ফিরিয়ে দেওয়া হলো।" ;;
            *) echo "    যেমন ছিল তেমনই থাকল: PC ঘুমাবে না।" ;;
        esac
    fi
fi

# ---- state: the owner's record, and the real revoke -------------------------
if [ -d "$STATE_DIR" ]; then
    if [ -z "$REMOVE_STATE" ]; then
        echo
        echo "    সম্পূর্ণ মোছা মানে সেটিংস (config), জোড়ার token, PAUSED আর"
        echo "    লগও মুছে যাবে — তাতেই সহকারীর জোড়াটা সত্যি বাতিল হয়।"
        echo "    শুধু পরে আবার ইনস্টল করে আগের জোড়াটাই চালাতে চাইলে n বলুন।"
        printf '    সব মুছব? [Y/n] '
        read -r answer || true
        case "${answer:-}" in n|N|no|No|না) REMOVE_STATE=no ;; *) REMOVE_STATE=yes ;; esac
    fi
    if [ "$REMOVE_STATE" = yes ]; then
        rm -rf "$STATE_DIR"
        echo "    সেটিংস, token hash আর লগ মোছা হলো। জোড়াটা বাতিল।"
    else
        echo "    সেটিংস আর লগ থাকল: $STATE_DIR"
    fi
fi

# ---- program files ----------------------------------------------------------
# This script may be running from the install folder; bash has it open, and
# removing the directory under a running script is fine on Linux.  The
# whole folder goes, so the agent, the app and its GTK window
# (techseba_bridge_gtk.py) go together -- no window left pointing at a
# bridge that is not there.  The GTK window runs inside the app process,
# which is why the running-process check above names only the app.
rm -rf "$INSTALL_DIR"
echo "    প্রোগ্রামের ফাইল সরানো হলো।"

# Say only what we checked.
LEFT=""
[ -d "$INSTALL_DIR" ] && LEFT="$LEFT $INSTALL_DIR"
[ "$REMOVE_STATE" = yes ] && [ -d "$STATE_DIR" ] && LEFT="$LEFT $STATE_DIR"
[ -f "$HOME/.config/autostart/techseba-bridge.desktop" ] && LEFT="$LEFT autostart"
[ -f "$DESKTOP_DIR/techseba-bridge.desktop" ] && LEFT="$LEFT desktop-icon"
[ -f "$HOME/.local/share/applications/techseba-bridge.desktop" ] && LEFT="$LEFT app-list-icon"
[ -n "$(our_pids techseba_bridge_agent.py)$(our_pids techseba_bridge_app.py)" ] \
    && LEFT="$LEFT এখনো-চলছে"
echo
if [ -n "$LEFT" ]; then
    echo "  কিছু রয়ে গেছে:$LEFT"
    echo "  ওগুলো হাতে মুছে দিন, নইলে সম্পূর্ণ মোছা হয়নি।"
elif [ "$REMOVE_STATE" = yes ]; then
    echo "  হয়ে গেছে — যাচাই করাও হলো। আইকন, autostart, app, প্রোগ্রাম,"
    echo "  config, token, লগ: Techseba Bridge-এর কিছুই এই PC-তে নেই,"
    echo "  আর সহকারীর জোড়াটাও বাতিল।"
else
    echo "  হয়ে গেছে। প্রোগ্রাম, app আর আইকন নেই; শুধু আপনার কথায়"
    echo "  সেটিংস আর লগ রয়ে গেছে: $STATE_DIR"
fi
echo
echo "  Tailscale আলাদা জিনিস, ওটা আমি মুছিনি — অন্য কাজেও লাগতে পারে।"
echo "  ওটাও সরাতে চাইলে, এই ক্রমে:"
echo "      sudo tailscale logout"
echo "      sudo apt remove tailscale"
echo "      sudo rm -f /etc/apt/sources.list.d/tailscale.list"
echo "  তারপর tailscale.com-এ লগইন করে Admin console > Machines থেকে"
echo "  এই PC-টা সরিয়ে দিন, নইলে অ্যাকাউন্টে ওর নামটা রয়েই যাবে।"
echo "  xdotool, scrot-ও সাধারণ প্যাকেজ; চাইলে:"
echo "      sudo apt remove xdotool scrot gnome-screenshot"
