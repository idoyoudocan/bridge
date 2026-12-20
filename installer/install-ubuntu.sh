#!/usr/bin/env bash
# Techseba Bridge installer for Ubuntu / Linux - one form, then everything
# itself.
#
# For the owner of this PC.  Run this (or double-click the .desktop file),
# fill in ONE form, press "Set up", sign in to Tailscale in your own
# browser, and give the pairing code to your assistant.  Nothing to set up
# by hand: no VNC, no SSH key, no forwarder, no proxy, no port forwarding.
#
# No password in the form, on purpose
# -----------------------------------
# The bridge runs as you, in your own signed-in session, so remote access
# never needed your PC password.  The real locks are your own Tailscale
# network (this PC is never on the public internet) plus the one-time
# pairing code, then a 256-bit token - and the explicit "I own this PC"
# consent box.  An earlier form also collected the sudo password up front;
# it is gone, at the owner's word, after the first real setup.  Now sudo is
# asked for ONLY when something really needs it (a missing package,
# installing or connecting Tailscale, an active ufw rule), and then sudo
# itself asks, in the terminal, with its own prompt - this installer never
# sees, stores or sends a password.  If everything is already installed
# and connected, no password is asked at all.  Tailscale sign-in happens in
# your browser on Tailscale's own page - we never see that password either.
#
# Wayland, honestly: Wayland blocks one program from sending mouse and
# keyboard input to another, on purpose.  On Wayland the assistant can see
# the screen (where a screenshot tool allows it), open things and move
# files, but cannot click or type.  Choosing "Ubuntu on Xorg" at the login
# screen makes everything work.  This installer never switches your session
# for you.
set -u

PORT="${TECHSEBA_BRIDGE_PORT:-8765}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="$HOME/.local/share/techseba-bridge"
STATE_DIR="$HOME/.techseba-bridge"     # the agent's own default

# --------------------------------------------------------------------------
# A terminal to be visible in (double-clicking should still show progress)
# --------------------------------------------------------------------------
if [ ! -t 1 ] && [ -z "${TECHSEBA_BRIDGE_REEXEC:-}" ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    export TECHSEBA_BRIDGE_REEXEC=1
    if command -v gnome-terminal >/dev/null 2>&1; then
        exec gnome-terminal --title="Techseba Bridge - Setup" -- bash "$0" "$@"
    elif command -v x-terminal-emulator >/dev/null 2>&1; then
        exec x-terminal-emulator -e bash "$0" "$@"
    elif command -v xterm >/dev/null 2>&1; then
        exec xterm -T "Techseba Bridge - Setup" -e bash "$0" "$@"
    fi
fi

step() { printf '\n\033[32m==> %s\033[0m\n' "$1"; }
note() { printf '    %s\n' "$1"; }
trim() {
    local value="$1"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    printf '%s' "$value"
}
# Names the owner typed go into one zenity window that uses markup for the
# big code; a name with & or < in it must stay a name, not markup.
markup_escape() {
    local value="$1"
    value="${value//&/&amp;}"; value="${value//</&lt;}"; value="${value//>/&gt;}"
    printf '%s' "$value"
}
die() {
    printf '\n\033[31m%s\033[0m\n' "$1" >&2
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        zenity --error --no-markup --title="Techseba Bridge" --width=460 --text="$1" 2>/dev/null || true
    fi
    printf 'Press Enter to close. '
    read -r _ || true
    exit 1
}

session_type() {
    case "${XDG_SESSION_TYPE:-}" in
        wayland) echo wayland ;;
        x11) echo x11 ;;
        *) if [ -n "${WAYLAND_DISPLAY:-}" ]; then echo wayland
           elif [ -n "${DISPLAY:-}" ]; then echo x11
           else echo none; fi ;;
    esac
}

# --------------------------------------------------------------------------
# The one form: zenity, else tkinter, else the terminal.  Same questions.
# --------------------------------------------------------------------------

DEVICE_NAME=""; USER_NAME=""; ASSISTANT_NAME=""
ALLOW_COMMANDS=no; AUTO_START=no; KEEP_AWAKE=no; CONSENT=no

yes_or_no() {
    case "$1" in *Yes*|*yes*|*হ্যাঁ*) echo yes ;; *) echo no ;; esac
}

form_zenity() {
    # zenity cannot pre-fill an entry, so the labels carry the defaults and
    # an empty box means "that one".  It has no checkbox in a form either,
    # so the yes/no choices are drop-downs that start at No.
    zenity --help-forms 2>/dev/null | grep -q -- '--add-combo' || return 1
    local sep='|TB|' out status rest field
    local -a fields=()
    out="$(zenity --forms --title="Techseba Bridge - সেটআপ / Set up" --width=680 \
        --separator="$sep" \
        --ok-label="সেটআপ করো / Set up" --cancel-label="বাতিল / Cancel" \
        --text="Techseba Bridge — আপনার নিজের PC, আপনার নিজের সহকারী, চাবি আপনার হাতেই।

ধাপ ১  এই ফর্ম        ধাপ ২  Tailscale-এ লগইন        ধাপ ৩  কোডটা সহকারীকে দিন

এই একটা ফর্মই সব। VNC, SSH key, proxy — কিছুই হাতে সাজাতে হবে না।
নাম খালি রাখলে পাশে লেখা নামটাই বসবে। সহকারীর নাম না দিলে জানালায়
শুধু \"আপনার AI সহকারী\" লেখা থাকবে।

এই ফর্মে PC-র পাসওয়ার্ডের ঘর নেই — আসল তালা আপনার নিজের Tailscale আর
একবারের pairing code। প্যাকেজ বসাতে sudo লাগলে Ubuntu নিজেই terminal-এ
চাইবে, শুধু তখনই; সব বসানো থাকলে পাসওয়ার্ডই লাগবে না।
Tailscale-এর লগইন হবে আপনার browser-এ, Tailscale-এর নিজের পেজে।

নিচে ৪টা পছন্দ, সব default \"না\"। Command বন্ধ থাকাই নিরাপদ —
স্ক্রিন, মাউস, কিবোর্ড, ফাইলের জন্য ওটা লাগে না। শেষেরটায় হ্যাঁ না বললে
সেটআপ এগোবে না।" \
        --add-entry="PC-র নাম (খালি = $(hostname))" \
        --add-entry="Username (খালি = ${USER:-})" \
        --add-entry="সহকারীর নাম, ঐচ্ছিক (যেমন Ido)" \
        --add-combo="১। সহকারীকে command চালাতে দেওয়া?" --combo-values="না / No|হ্যাঁ / Yes" \
        --add-combo="২। লগইন করলে নিজে শুরু হবে?" --combo-values="না / No|হ্যাঁ / Yes" \
        --add-combo="৩। PC-কে ঘুমাতে না দেওয়া?" --combo-values="না / No|হ্যাঁ / Yes" \
        --add-combo="৪। আমি এই PC-র মালিক, নিজে সেটআপ করছি" --combo-values="না / No|হ্যাঁ / Yes" \
        2>/dev/null)"
    status=$?
    [ $status -eq 0 ] || return 2          # cancelled
    rest="$out"
    while [ "${rest#*"$sep"}" != "$rest" ]; do
        field="${rest%%"$sep"*}"
        fields+=("$field")
        rest="${rest#*"$sep"}"
    done
    fields+=("$rest")
    DEVICE_NAME="${fields[0]:-}"; USER_NAME="${fields[1]:-}"
    ASSISTANT_NAME="${fields[2]:-}"
    ALLOW_COMMANDS="$(yes_or_no "${fields[3]:-}")"
    AUTO_START="$(yes_or_no "${fields[4]:-}")"
    KEEP_AWAKE="$(yes_or_no "${fields[5]:-}")"
    CONSENT="$(yes_or_no "${fields[6]:-}")"
    out=""; fields=()
    return 0
}

form_tkinter() {
    [ -f "$SCRIPT_DIR/setup-form.py" ] || return 1
    command -v python3 >/dev/null 2>&1 || return 1
    python3 -c 'import tkinter' >/dev/null 2>&1 || return 1
    local out status line key value
    out="$(python3 "$SCRIPT_DIR/setup-form.py")"
    status=$?
    [ $status -eq 0 ] || return 2
    while IFS= read -r line; do
        key="${line%%=*}"; value="${line#*=}"
        case "$key" in
            device_name) DEVICE_NAME="$value" ;;
            username) USER_NAME="$value" ;;
            assistant_name) ASSISTANT_NAME="$value" ;;
            allow_commands) ALLOW_COMMANDS="$value" ;;
            auto_start) AUTO_START="$value" ;;
            keep_awake) KEEP_AWAKE="$value" ;;
            consent) CONSENT="$value" ;;
        esac
    done <<EOF
$out
EOF
    out=""
    return 0
}

ask_yes_no() {   # $1 question -> yes/no, No unless clearly yes
    local answer=""
    # The prompt must go to stderr: stdout is the answer itself, captured
    # by the caller.  (Found by actually running the terminal form.)
    printf '%s [y/N] ' "$1" >&2
    read -r answer || true
    case "$answer" in y|Y|yes|Yes|YES|হ্যাঁ) echo yes ;; *) echo no ;; esac
}

form_terminal() {
    echo
    echo "  Techseba Bridge - সেটআপ / Set up"
    echo "  আপনার নিজের PC, আপনার নিজের সহকারী — চাবি আপনার হাতেই।"
    echo "  PC-র পাসওয়ার্ড চাওয়া হবে না — তালা Tailscale আর একবারের কোড। sudo লাগলে Ubuntu নিজেই চাইবে।"
    echo "  ধাপ ১ এই ফর্ম  ->  ধাপ ২ Tailscale লগইন  ->  ধাপ ৩ কোড সহকারীকে দিন"
    echo
    printf 'PC-র নাম [%s]: ' "$(hostname)"; read -r DEVICE_NAME || true
    printf 'Username [%s]: ' "${USER:-}"; read -r USER_NAME || true
    printf 'সহকারীর নাম, ঐচ্ছিক (যেমন Ido; খালি = আপনার AI সহকারী): '
    read -r ASSISTANT_NAME || true
    ALLOW_COMMANDS="$(ask_yes_no 'সহকারীকে command চালাতে দেওয়া? (বন্ধ থাকাই নিরাপদ)')"
    AUTO_START="$(ask_yes_no 'লগইন করলে নিজে শুরু হবে?')"
    KEEP_AWAKE="$(ask_yes_no 'PC-কে ঘুমাতে না দেওয়া?')"
    CONSENT="$(ask_yes_no 'আমি এই PC-র মালিক, আর আমি নিজে এই সেটআপ করছি?')"
    return 0
}

show_form() {
    local status=1
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        form_zenity; status=$?
    fi
    if [ $status -eq 1 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        form_tkinter; status=$?
    fi
    if [ $status -eq 1 ]; then
        form_terminal; status=$?
    fi
    return $status
}

# --------------------------------------------------------------------------
# sudo: only when something really needs it, and only sudo's own prompt
# --------------------------------------------------------------------------

SUDO_READY=""
ensure_sudo() {
    # Called lazily - a missing package, Tailscale to install or connect,
    # an active ufw.  Never from the form, never with a password of ours:
    # sudo asks in this terminal itself, checks it itself, and remembers
    # it for a few minutes itself.  All talk goes to stderr, because
    # connect_tailscale runs inside $(...) and its stdout is the IP.
    [ -n "$SUDO_READY" ] && return 0
    command -v sudo >/dev/null 2>&1 || die "এই PC-তে sudo নেই, তাই প্যাকেজ বসানো যাচ্ছে না।
Admin user দিয়ে লগইন করে আবার চালান। / No sudo on this machine."
    if sudo -n true 2>/dev/null; then
        SUDO_READY=1
        note "sudo আগে থেকেই খোলা আছে; পাসওয়ার্ড লাগল না।" >&2
        return 0
    fi
    note "এবার Ubuntu নিজেই sudo পাসওয়ার্ড চাইবে, এই terminal-এই —" >&2
    note "শুধু প্যাকেজ/Tailscale-এর কাজটার জন্য। আমরা ওটা দেখি না।" >&2
    if sudo -v; then
        SUDO_READY=1
        return 0
    fi
    die "sudo হচ্ছে না। হয় পাসওয়ার্ড মেলেনি, নয় এই user-এর sudo-র অনুমতি নেই,
নয় terminal ছাড়া চালানো হয়েছে।

Ubuntu-তে প্রথম user-টাই admin। সেই user দিয়ে terminal থেকে আবার চালান:
  bash installer/install-ubuntu.sh
/ sudo failed: wrong password, this user is not an administrator, or no
terminal to ask in."
}

install_packages() {
    # Already-installed means no sudo at all: a second PC that is ready
    # should not be asked for a password just to prove a point.
    # xdotool and scrot go in even on Wayland, so logging in on Xorg later
    # just works, with no second setup.
    local want="python3 xdotool scrot gnome-screenshot xdg-utils
                x11-xserver-utils curl ca-certificates xclip wl-clipboard"
    local missing="" pkg
    for pkg in $want; do
        dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null \
            | grep -q 'install ok installed' || missing="$missing $pkg"
    done
    if [ -z "$missing" ]; then
        note "দরকারি প্যাকেজ সব আগেই বসানো আছে — sudo লাগল না।"
        return 0
    fi
    note "বসাতে হবে:$missing"
    ensure_sudo
    sudo apt-get update
    # shellcheck disable=SC2086  # $missing is a plain package list we built
    apt_install $missing \
        || die "প্যাকেজ বসাতে গিয়ে apt আটকে গেল। উপরের বার্তাটা দেখুন; Internet ঠিক থাকলে আবার চালান।"
}

apt_install() {
    sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
}

# --------------------------------------------------------------------------
# Tailscale: official apt repository, sign-in in the owner's own browser
# --------------------------------------------------------------------------

tailscale_ip() {
    command -v tailscale >/dev/null 2>&1 || return 1
    local ip
    ip="$(tailscale ip -4 2>/dev/null | head -n 1)"
    case "$ip" in
        100.*) printf '%s' "$ip"; return 0 ;;
        *) return 1 ;;
    esac
}

install_tailscale() {
    command -v tailscale >/dev/null 2>&1 && { note "Tailscale আগে থেকেই আছে।"; return 0; }
    ensure_sudo

    local distro=ubuntu codename=""
    if [ -r /etc/os-release ]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        codename="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"
        [ "${ID:-}" = debian ] && distro=debian
    fi

    if [ -n "$codename" ]; then
        note "Tailscale-এর অফিসিয়াল apt repository থেকে বসাচ্ছি ($distro/$codename)..."
        sudo mkdir -p --mode=0755 /usr/share/keyrings
        if curl -fsSL "https://pkgs.tailscale.com/stable/$distro/$codename.noarmor.gpg" \
                | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null \
           && curl -fsSL "https://pkgs.tailscale.com/stable/$distro/$codename.tailscale-keyring.list" \
                | sudo tee /etc/apt/sources.list.d/tailscale.list >/dev/null; then
            sudo apt-get update
            apt_install tailscale && return 0
        fi
        note "ওই repository-টা কাজ করল না; Ubuntu-র নিজের প্যাকেজ দেখছি।"
    fi

    apt_install tailscale && return 0
    die "Tailscale বসানো গেল না। Internet আছে কিনা দেখুন, তারপর আবার চালান।
নিজে বসাতে চাইলে: https://tailscale.com/download/linux
/ Could not install Tailscale."
}

connect_tailscale() {
    local ip
    if ip="$(tailscale_ip)"; then note "আগে থেকেই connected: $ip" >&2; printf '%s' "$ip"; return 0; fi

    ensure_sudo
    sudo systemctl enable --now tailscaled >/dev/null 2>&1 || true

    # `tailscale up` prints a sign-in link and waits.  We open that link in
    # the owner's browser - the sign-in is Tailscale's, on Tailscale's page,
    # with the owner's own account.  We never see it.
    local log
    log="$(mktemp)"
    note "Tailscale-এর লগইন পেজ browser-এ খুলবে — একই অ্যাকাউন্টে লগইন করুন," >&2
    note "যেটাতে আপনার সহকারী আছে। অন্য অ্যাকাউন্ট হলে সহকারী এই PC দেখতেই পাবে না।" >&2
    sudo tailscale up >"$log" 2>&1 &
    local up_pid=$! url="" opened=0 attempt
    for attempt in $(seq 1 150); do          # about five minutes
        if [ "$opened" = 0 ]; then
            url="$(grep -o 'https://login\.tailscale\.com/[^[:space:]]*' "$log" | head -n 1)"
            if [ -n "$url" ]; then
                opened=1
                note "লগইনের লিংক: $url" >&2
                xdg-open "$url" >/dev/null 2>&1 || true
            fi
        fi
        if ip="$(tailscale_ip)"; then
            rm -f "$log"
            note "Connected: $ip" >&2
            printf '%s' "$ip"
            return 0
        fi
        kill -0 "$up_pid" 2>/dev/null || break
        sleep 2
    done
    cat "$log" >&2; rm -f "$log"
    return 1
}

# --------------------------------------------------------------------------
# Shortcuts, power, firewall
# --------------------------------------------------------------------------

make_desktop_file() {   # $1 path  $2 name  $3 comment  $4 action  $5 terminal
    cat > "$1" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=$2
Comment=$3
Exec=$INSTALL_DIR/techseba-bridge-control.sh $4 --port $PORT
Icon=network-workgroup
Terminal=$5
Categories=Network;Utility;
EOF
    chmod +x "$1"
    # GNOME wants a desktop file trusted before it will run on double-click.
    gio set "$1" metadata::trusted true >/dev/null 2>&1 || true
}

keep_awake() {
    # Prints the previous values as JSON-ish key=value, so uninstall can
    # put them back.  GNOME only; elsewhere we say so plainly.
    if ! command -v gsettings >/dev/null 2>&1 \
       || ! gsettings list-schemas 2>/dev/null | grep -qx 'org.gnome.desktop.session'; then
        note "GNOME নয় বলে ঘুমের সেটিং নিজে বদলাতে পারলাম না।" >&2
        note "Settings থেকে Power > Screen Blank আর Automatic Suspend বন্ধ করে দিন।" >&2
        return 0
    fi
    printf 'idle_delay=%s\n' "$(gsettings get org.gnome.desktop.session idle-delay)"
    printf 'sleep_ac=%s\n' "$(gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 2>/dev/null || echo '')"
    gsettings set org.gnome.desktop.session idle-delay 0
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing' 2>/dev/null || true
    note "চার্জে থাকা অবস্থায় PC ঘুমাবে না, স্ক্রিনও বন্ধ হবে না।" >&2
    note "নিজে লক করলে (Super+L) সব লুকানোই থাকবে — সেটাই ঠিক।" >&2
}

firewall() {
    if ! command -v ufw >/dev/null 2>&1; then
        note "ufw নেই; দরকারও নেই — bridge শুধু Tailscale-এর ঠিকানাতেই শোনে।"
        return 0
    fi
    if ! grep -qi '^ENABLED=yes' /etc/ufw/ufw.conf 2>/dev/null; then
        note "ufw বন্ধ আছে, আমি চালু করছি না (ওটা আপনার সিদ্ধান্ত)।"
        note "Bridge এমনিতেই শুধু Tailscale-এর ঠিকানাতে শোনে, বাকি সবাইকে ফেরায়।"
        return 0
    fi
    ensure_sudo
    sudo ufw status 2>/dev/null | grep -qi 'Status: active' || return 0
    # A re-run that had to move ports must not leave the old door open.
    local old_port
    old_port="$(python3 - "$INSTALL_DIR/install.json" <<'PY' 2>/dev/null
import json, pathlib, sys
try:
    print(int(json.loads(pathlib.Path(sys.argv[1]).read_text())["port"]))
except Exception:
    pass
PY
)"
    if [ -n "$old_port" ] && [ "$old_port" != "$PORT" ]; then
        sudo ufw delete allow in on tailscale0 to any port "$old_port" proto tcp >/dev/null 2>&1 || true
        note "ufw: আগের port $old_port-এর নিয়ম সরানো হলো।"
    fi
    # The Tailscale interface only - never a public opening.
    sudo ufw allow in on tailscale0 to any port "$PORT" proto tcp \
        comment 'Techseba Bridge (Tailscale only)' >/dev/null
    note "ufw: শুধু tailscale0 দিয়ে $PORT পোর্ট খোলা। বাইরে থেকে নয়।"
}

open_terminal() {   # runs a command in a new, visible terminal window
    if command -v gnome-terminal >/dev/null 2>&1; then
        gnome-terminal --title="Techseba Bridge" -- "$@" &
    elif command -v x-terminal-emulator >/dev/null 2>&1; then
        x-terminal-emulator -e "$@" &
    elif command -v xterm >/dev/null 2>&1; then
        xterm -T "Techseba Bridge" -e "$@" &
    else
        return 1
    fi
    return 0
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

find_free_port() {   # $1 ip  $2 taken port -> the next port we can bind
    python3 - "$1" "$2" <<'PY' 2>/dev/null
import socket, sys
ip, taken = sys.argv[1], int(sys.argv[2])
candidates = list(range(taken + 1, min(65535, taken + 100) + 1)) \
    + list(range(8765, 8865))
for port in candidates:
    if port == taken:
        continue
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((ip, port))
    except OSError:
        continue
    finally:
        sock.close()
    print(port)
    break
PY
}

resolve_port() {   # uses $IP, may change $PORT; 1 = the owner cancelled
    local owner free who choice message
    while true; do
        port_free "$IP" "$PORT" && return 0
        if bridge_health "$IP" "$PORT"; then
            # Ours, already running.  A second bridge on another port would
            # share the same state folder and pairing - never offer that.
            free=""
            message="Techseba Bridge আগে থেকেই চলছে (port $PORT)।

নতুন করে সেটআপ করতে হলে আগে bridge-এর খোলা জানালাটা বন্ধ করুন,
তারপর \"আবার চেষ্টা\" চাপুন। একই PC-তে দুটো Bridge একসাথে চালানো
নিরাপদ নয়, তাই অন্য port-এ দ্বিতীয়টা খুলছি না।

Bridge যেমন চলছে তেমনই রাখতে চাইলে বাতিল করুন — কিছুই বদলাবে না।"
        else
            owner="$(port_owner "$PORT")"
            free="$(find_free_port "$IP" "$PORT")"
            if [ -n "$owner" ]; then who="দখল করে আছে: $owner"
            else who="কোন প্রোগ্রাম দখল করে আছে, তা জানা যাচ্ছে না।"; fi
            message="Port $PORT অন্য একটা প্রোগ্রাম ব্যবহার করছে, তাই Bridge ওখানে চালু হতে পারবে না।

$who

আমি ওই প্রোগ্রামটা বন্ধ করব না — ওটা আপনার সিদ্ধান্ত। বেছে নিন:

- ওই প্রোগ্রামটা নিজে বন্ধ করে \"আবার চেষ্টা\"
- অথবা অন্য ফাঁকা port${free:+ ($free)} — shortcut, firewall, সব জায়গায় ওই port-ই
  বসবে, আর কোডের সঙ্গে পুরো ঠিকানাটা (IP:port) সহকারীকে পাঠাতে হবে
- অথবা বাতিল"
        fi
        choice="$(ask_port_choice "$message" "$free")"
        case "$choice" in
            retry) ;;
            other)
                [ -n "$free" ] || return 1
                PORT="$free"
                note "ঠিক আছে, port $PORT-এ হবে। সব জায়গায় এই port-ই বসবে।"
                ;;
            *) return 1 ;;
        esac
    done
}

show_final() {   # $1 name  $2 ip  $3 code - only ever called once both are proven
    local address="$2:$PORT"
    echo
    echo "  ============================================================"
    echo "    ধাপ ৩ / ৩ — হয়ে গেছে!"
    echo "    $ASSISTANT_TO এই লেখাটা পাঠিয়ে দিন — আর কিছু লাগবে না।"
    echo
    echo "    Address      : $address"
    echo "    Pairing code : $3      (১০ মিনিট, একবারই কাজ করবে)"
    echo
    echo "    Bridge-এর জানালাটা খোলা রাখুন — বন্ধ করলেই ঢোকা বন্ধ।"
    echo "  ============================================================"
    echo

    local text="Techseba Bridge
PC: $1
Address: $address
Pairing code: $3"
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        local pressed
        pressed="$(zenity --info --title="Techseba Bridge - হয়ে গেছে" --width=540 \
            --ok-label="বন্ধ করো / Close" --extra-button="Copy করো / Copy" \
            --text="ধাপ ৩ / ৩ — হয়ে গেছে!

$(markup_escape "$ASSISTANT_TO") এই লেখাটা পাঠিয়ে দিন — আর কিছু লাগবে না।
Copy বোতামে চাপলেই পুরোটা copy হয়ে যাবে।

Address (IP আর port, দুটোই লাগবে)
<span size='x-large'><b>$address</b></span>

Pairing code (১০ মিনিট, একবারই কাজ করবে)
<span size='xx-large'><b>$3</b></span>

Bridge-এর জানালাটা খোলা রাখুন — ওটা বন্ধ করলেই সহকারীর ঢোকা বন্ধ।" 2>/dev/null)"
        if [ -n "$pressed" ]; then
            if command -v wl-copy >/dev/null 2>&1 && [ -n "${WAYLAND_DISPLAY:-}" ]; then
                printf '%s' "$text" | wl-copy
                note "Copy হয়ে গেছে। $ASSISTANT_TO পাঠিয়ে দিন।"
            elif command -v xclip >/dev/null 2>&1; then
                printf '%s' "$text" | xclip -selection clipboard
                note "Copy হয়ে গেছে। $ASSISTANT_TO পাঠিয়ে দিন।"
            else
                note "Copy করার জিনিস পেলাম না; উপরের Address আর কোডটা হাতে লিখে পাঠান।"
            fi
        fi
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && [ -f "$SCRIPT_DIR/setup-form.py" ] \
         && python3 -c 'import tkinter' >/dev/null 2>&1; then
        python3 "$SCRIPT_DIR/setup-form.py" --final "$1" "$address" "$3" "$ASSISTANT_NAME" || true
    fi
}

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

echo
echo "  Techseba Bridge"
echo "  একটা ফর্ম, তারপর সব নিজে নিজে। No VNC, no SSH key, no proxy, no forwarder."
echo "  ধাপ ১ ফর্ম  ->  ধাপ ২ Tailscale লগইন  ->  ধাপ ৩ কোড সহকারীকে দিন"

SESSION="$(session_type)"
if [ "$SESSION" = wayland ]; then
    echo
    echo "  সৎ কথা আগে: এই session-টা Wayland।"
    echo "  Wayland-এ একটা প্রোগ্রাম আরেকটাতে মাউস-কিবোর্ড পাঠাতে পারে না —"
    echo "  ওটা ইচ্ছে করেই এমন। তাই সহকারী স্ক্রিন দেখতে, ফাইল নিতে-দিতে আর"
    echo "  জিনিস খুলতে পারবে, কিন্তু ক্লিক বা টাইপ করতে পারবে না।"
    echo "  পুরোটা চাইলে: লগআউট করে লগইনের পর্দায় গিয়ার আইকনে চেপে"
    echo "  \"Ubuntu on Xorg\" বেছে লগইন করুন। আমি জোর করে বদলাব না।"
    echo "  সেটআপটা এখনই করে রাখা যায়; Xorg-এ গেলেই পুরোটা চলবে।"
fi

if ! show_form; then
    echo "বাতিল। এই PC-তে কিছুই বদলানো হয়নি। / Cancelled, nothing changed."
    exit 0
fi

DEVICE_NAME="${DEVICE_NAME:-$(hostname)}"
USER_NAME="${USER_NAME:-${USER:-}}"
# No assistant is built into this app: it is open source, and other people's
# PCs must not greet them with somebody else's assistant.  The owner may
# name theirs in the form; blank stays "আপনার AI সহকারী" everywhere.
ASSISTANT_NAME="$(trim "$ASSISTANT_NAME")"
if [ -n "$ASSISTANT_NAME" ]; then
    ASSISTANT_TO="$ASSISTANT_NAME-কে"
else
    ASSISTANT_TO="আপনার AI সহকারীকে"
fi
if [ "$CONSENT" != yes ]; then
    die "সম্মতির ঘরে হ্যাঁ বলা হয়নি, তাই সেটআপ এগোল না। কিছুই বদলানো হয়নি।
আবার চালিয়ে \"আমি এই PC-র মালিক\" ঘরে হ্যাঁ দিন।"
fi
if [ "$USER_NAME" != "${USER:-}" ]; then
    note "লক্ষ করুন: আপনি লগইন করে আছেন ${USER:-} হিসেবে, আর bridge সেই"
    note "session-এই চলবে। sudo লাগলে Ubuntu ${USER:-}-এর পাসওয়ার্ডই চাইবে।"
fi

AGENT_SOURCE=""
for place in "$SCRIPT_DIR/../agent/techseba_bridge_agent.py" \
             "$SCRIPT_DIR/techseba_bridge_agent.py" \
             "$SCRIPT_DIR/agent/techseba_bridge_agent.py"; do
    [ -f "$place" ] && { AGENT_SOURCE="$place"; break; }
done
[ -n "$AGENT_SOURCE" ] || die "Agent পাওয়া যাচ্ছে না (agent/techseba_bridge_agent.py)।
পুরো Techseba Bridge ফোল্ডারটা খুলে তার ভেতর থেকে installer চালান।"

# No pretend features: an agent without a Linux backend would show a test
# screen and quietly do nothing, and the owner would be the last to know.
if ! grep -q 'xdotool' "$AGENT_SOURCE"; then
    die "এই agent-টাতে Linux-এর স্ক্রিন-মাউস-কিবোর্ড এখনো নেই, তাই আমি বসাচ্ছি না।
ভুয়া জিনিস বসিয়ে \"হয়ে গেছে\" বলা যাবে না। নতুন সংস্করণ নিয়ে আবার চালান।
/ This agent build has no Linux backend yet; refusing to install a pretend one."
fi

step "দরকারি প্যাকেজ (python3, xdotool, scrot...)"
install_packages

step "ধাপ ২ / ৩ — Tailscale (আপনার নিজের নেটওয়ার্ক — PC-টা internet-এ খোলা নয়)"
install_tailscale
IP="$(connect_tailscale)" || die "Tailscale-এ লগইনটা শেষ হলো না।
আবার চালান; লগইনের পেজটা আবার খুলবে। কিছু ভাঙেনি।"
note "Tailscale IP: $IP"

# Before any file, shortcut or firewall rule exists: the port they will all
# carry has to be one the bridge can really listen on.
step "Bridge-এর port যাচাই"
if ! resolve_port; then
    echo
    echo "  বাতিল। Bridge বসানো বা চালু করা হয়নি; port-এ যা চলছিল তাই চলছে।"
    echo "  Tailscale আর প্যাকেজগুলো বসে গেছে, ওগুলো সাধারণ জিনিস।"
    echo "  পরে আবার চালালেই সেটআপ আবার শুরু হবে।"
    exit 0
fi
note "Port $PORT ফাঁকা আছে।"

step "Bridge কপি আর আপনার পছন্দগুলো"
mkdir -p "$INSTALL_DIR" "$STATE_DIR"
cp "$AGENT_SOURCE" "$INSTALL_DIR/techseba_bridge_agent.py"
cp "$SCRIPT_DIR/techseba-bridge-control.sh" "$INSTALL_DIR/"
chmod +x "$INSTALL_DIR/techseba-bridge-control.sh"
for extra in uninstall-ubuntu.sh setup-form.py; do
    [ -f "$SCRIPT_DIR/$extra" ] && cp "$SCRIPT_DIR/$extra" "$INSTALL_DIR/"
done
chmod +x "$INSTALL_DIR/uninstall-ubuntu.sh" 2>/dev/null || true

# config.json: merge, never clobber.  Name and username are plain
# information; no password was ever asked for, so none can be here.
ALLOW_COMMANDS="$ALLOW_COMMANDS" DEVICE_NAME="$DEVICE_NAME" USER_NAME="$USER_NAME" \
ASSISTANT_NAME="$ASSISTANT_NAME" PORT="$PORT" \
STATE_DIR="$STATE_DIR" python3 <<'PY'
import json, os, pathlib
path = pathlib.Path(os.environ["STATE_DIR"]) / "config.json"
try:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        config = {}
except Exception:
    config = {}
config.update({
    "allow_commands": os.environ["ALLOW_COMMANDS"] == "yes",
    "device_name": os.environ["DEVICE_NAME"],
    "owner_username": os.environ["USER_NAME"],
    "port": int(os.environ["PORT"]),
})
# Only a name the owner actually typed; blank removes an old one, so the
# windows go back to plain "your AI assistant".
assistant = "".join(c for c in os.environ["ASSISTANT_NAME"] if c.isprintable()).strip()[:80]
if assistant:
    config["assistant_name"] = assistant
else:
    config.pop("assistant_name", None)
path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PY
if [ "$ALLOW_COMMANDS" = yes ]; then note "Command: চালু (আপনি হ্যাঁ বলেছেন)"
else note "Command: বন্ধ"; fi

POWER_BEFORE=""
if [ "$KEEP_AWAKE" = yes ]; then
    step "PC-কে জাগিয়ে রাখা"
    POWER_BEFORE="$(keep_awake)"
fi

step "Desktop shortcut"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
mkdir -p "$DESKTOP_DIR" "$HOME/.local/share/applications"
for spec in \
    "start|Techseba Bridge - Start|Bridge চালু করুন (জানালা বন্ধ করলেই বন্ধ)|true" \
    "pair|Techseba Bridge - Pair|নতুন pairing code (আগেরটা বাতিল)|true" \
    "pause|Techseba Bridge - Pause|সঙ্গে সঙ্গে বন্ধ করুন|false" \
    "resume|Techseba Bridge - Resume|আবার চালু করুন|false"
do
    action="${spec%%|*}"; rest="${spec#*|}"
    name="${rest%%|*}"; rest="${rest#*|}"
    comment="${rest%%|*}"; terminal="${rest#*|}"
    make_desktop_file "$DESKTOP_DIR/techseba-bridge-$action.desktop" \
        "$name" "$comment" "$action" "$terminal"
    cp "$DESKTOP_DIR/techseba-bridge-$action.desktop" "$HOME/.local/share/applications/"
done
note "Start / Pair / Pause / Resume desktop-এ আছে।"

AUTOSTART_FILE="$HOME/.config/autostart/techseba-bridge.desktop"
if [ "$AUTO_START" = yes ]; then
    mkdir -p "$HOME/.config/autostart"
    make_desktop_file "$AUTOSTART_FILE" "Techseba Bridge" \
        "লগইন করলে নিজে শুরু হয়, কারণ মালিক চেয়েছেন" start true
    note "লগইন করলে নিজে শুরু হবে, চোখের সামনেই: $AUTOSTART_FILE"
elif [ -f "$AUTOSTART_FILE" ]; then
    rm -f "$AUTOSTART_FILE"
    note "আগের autostart সরিয়ে দেওয়া হলো (আপনি হ্যাঁ বলেননি)।"
fi

step "Firewall"
firewall

# What we did, so uninstall can undo exactly that.  No secrets in here.
PORT="$PORT" DEVICE_NAME="$DEVICE_NAME" USER_NAME="$USER_NAME" \
ASSISTANT_NAME="$ASSISTANT_NAME" \
ALLOW_COMMANDS="$ALLOW_COMMANDS" AUTO_START="$AUTO_START" KEEP_AWAKE="$KEEP_AWAKE" \
SESSION="$SESSION" POWER_BEFORE="$POWER_BEFORE" INSTALL_DIR="$INSTALL_DIR" python3 <<'PY'
import json, os, pathlib, time
power = {}
for line in os.environ.get("POWER_BEFORE", "").splitlines():
    if "=" in line:
        key, value = line.split("=", 1)
        power[key.strip()] = value.strip()
record = {
    "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "port": int(os.environ["PORT"]),
    "device_name": os.environ["DEVICE_NAME"],
    "owner_username": os.environ["USER_NAME"],
    "assistant_name": os.environ["ASSISTANT_NAME"] or None,
    "allow_commands": os.environ["ALLOW_COMMANDS"] == "yes",
    "auto_start": os.environ["AUTO_START"] == "yes",
    "keep_awake": os.environ["KEEP_AWAKE"] == "yes",
    "power_before": power,
    "session_at_install": os.environ["SESSION"],
}
path = pathlib.Path(os.environ["INSTALL_DIR"]) / "install.json"
path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PY

step "ধাপ ৩ / ৩ — Bridge চালু করে pairing code আনা"
# The agent writes this file itself, only after it is really listening -
# never scraped from its window, which is how a failed start once turned
# into a blank code and a cheerful "done".
CODE_FILE="$(mktemp "${TMPDIR:-/tmp}/techseba-bridge-code-XXXXXX")"
BRIDGE_PID=""
if ! open_terminal "$INSTALL_DIR/techseba-bridge-control.sh" pair \
        --port "$PORT" --code-file "$CODE_FILE"; then
    note "নতুন terminal খুলতে পারলাম না; bridge এই জানালাতেই চলবে।"
    "$INSTALL_DIR/techseba-bridge-control.sh" pair \
        --port "$PORT" --code-file "$CODE_FILE" &
    BRIDGE_PID=$!
fi

CODE=""; PROVEN=no
for attempt in $(seq 1 120); do          # about a minute
    if [ -s "$CODE_FILE" ]; then
        CODE="$(tr -d '[:space:]' < "$CODE_FILE")"
        # Both proofs, or it did not happen: a code the agent wrote after
        # binding, and our own bridge answering /health with pairing open.
        if [ -n "$CODE" ] && bridge_health "$IP" "$PORT" pairing; then
            PROVEN=yes
            break
        fi
    fi
    sleep 0.5
done
rm -f "$CODE_FILE"

if [ "$PROVEN" != yes ]; then
    die "সেটআপ শেষ হয়নি — Bridge চালু হয়েছে বলে প্রমাণ পাইনি, তাই কোনো কোডও দেখাচ্ছি না।

Bridge-এর জানালাটায় কী লেখা আছে দেখুন: port অন্য কেউ নিয়ে নিয়েছে,
নাকি Tailscale ছুটে গেছে, ওখানেই বলা থাকবে।
ফাইল আর shortcut বসানো আছে, installer আবার চালানো নিরাপদ —
port দখল থাকলে এবার অন্য ফাঁকা port বাছতে দেবে।
/ Setup did not finish: the bridge could not be proven running, so no code."
fi

show_final "$DEVICE_NAME" "$IP" "$CODE"

if [ "$SESSION" = wayland ]; then
    echo "  মনে রাখবেন: এখন Wayland, তাই ক্লিক-টাইপ চলবে না।"
    echo "  লগআউট করে \"Ubuntu on Xorg\" বেছে ঢুকলেই পুরোটা চলবে, সেটআপ আবার লাগবে না।"
    echo
fi

# Same-window fallback: the bridge is a child of this installer, so stay
# with it.  Closing this window still ends access, exactly as promised.
if [ -n "$BRIDGE_PID" ]; then
    wait "$BRIDGE_PID" || true
fi
