#!/usr/bin/env bash
# Remove Techseba Bridge from this PC - everything install-ubuntu.sh added.
#
# Shortcuts, the autostart entry, the ufw rule (Tailscale interface only),
# the keep-awake settings put back as they were, and the program files.  It
# asks separately about the state folder (config, token hash, audit log),
# because deleting that is what truly revokes a paired assistant, and the
# log is the owner's record.
#
# Tailscale, xdotool, scrot and Python are left alone - ordinary packages
# the owner may want.  The last lines say how to remove them too.
set -u

PORT="${TECHSEBA_BRIDGE_PORT:-8765}"
INSTALL_DIR="$HOME/.local/share/techseba-bridge"
STATE_DIR="$HOME/.techseba-bridge"
REMOVE_STATE=""; [ "${1:-}" = "--remove-state" ] && REMOVE_STATE=yes
[ "${1:-}" = "--keep-state" ] && REMOVE_STATE=no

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
                      .read_text(encoding="utf-8"))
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
# Match our own agent by its full path; never kill a stranger on the port.
PIDS="$(pgrep -f "$INSTALL_DIR/techseba_bridge_agent.py" 2>/dev/null || true)"
if [ -n "$PIDS" ]; then
    printf 'Bridge-টা এখনো চলছে। বন্ধ করে মুছব? [y/N] '
    read -r answer || true
    case "${answer:-}" in
        y|Y|yes|Yes|হ্যাঁ) ;;
        *) echo "বাতিল। কিছুই মোছা হয়নি।"; exit 0 ;;
    esac
    # shellcheck disable=SC2086
    kill $PIDS 2>/dev/null || true
    sleep 1
    echo "    Bridge বন্ধ হলো।"
fi

# ---- shortcuts --------------------------------------------------------------
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
for action in start pair pause resume; do
    rm -f "$DESKTOP_DIR/techseba-bridge-$action.desktop" \
          "$HOME/.local/share/applications/techseba-bridge-$action.desktop"
done
echo "    Desktop shortcut সরানো হলো।"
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
        echo "    সেটিংস আর লগও মুছে ফেলব?"
        echo "    মুছলে: জোড়া লাগানো সহকারী পুরোপুরি বাতিল, লগটাও যাবে।"
        echo "    রাখলে: পরে আবার ইনস্টল করলে আগের জোড়াটাই চলবে।"
        printf '    মুছব? [y/N] '
        read -r answer || true
        case "${answer:-}" in y|Y|yes|Yes|হ্যাঁ) REMOVE_STATE=yes ;; *) REMOVE_STATE=no ;; esac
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
# removing the directory under a running script is fine on Linux.
rm -rf "$INSTALL_DIR"
echo "    প্রোগ্রামের ফাইল সরানো হলো।"

echo
echo "  হয়ে গেছে। এই PC-তে Techseba Bridge-এর কিছুই চলছে না।"
echo "  Tailscale, xdotool, scrot রয়ে গেছে। ওগুলোও চাইলে:"
echo "      sudo apt remove tailscale xdotool scrot gnome-screenshot"
echo "      sudo rm -f /etc/apt/sources.list.d/tailscale.list"
