#!/usr/bin/env bash
# Techseba Bridge installer for Ubuntu / Linux - one form, then everything
# itself.
#
# For the owner of this PC.  Run this (or double-click the .desktop file),
# fill in ONE form, press "Set up", sign in to Tailscale in your own
# browser, and give the pairing code to your assistant.  Nothing to set up
# by hand: no VNC, no SSH key, no forwarder, no proxy, no port forwarding.
#
# One app afterwards, not a terminal
# -----------------------------------
# Setup leaves ONE icon, "Techseba Bridge" (the app in app/, copied
# next to the agent): start, stop, pause, a new pairing code, permissions,
# the log, autostart, updates and uninstall all live in that one window.
# On Ubuntu that window is GTK (app/techseba_bridge_gtk.py), because
# Tk 8.6 here cannot shape Bengali -- "করো" draws broken -- while
# GTK/Pango can.  The Tk window stays as the fallback, and as the
# setup form's when zenity is missing.
# The old Start / Pair / Pause / Resume terminal shortcuts are not made any
# more, and an earlier install's are removed by name - a black terminal is
# no place to send an ordinary person.  The control script itself stays in
# the install folder for anyone who wants it; nothing points at it.
#
# Who starts the agent at the end, and why it is this installer: success
# here means PROVED - the agent wrote a pairing code after really binding
# the port, and /health answered with our name and pairing open.  Only the
# installer holds that code file, so only it can prove the code in the big
# final window is real.  It starts the agent directly (no terminal window;
# the agent's banner carries the code, so its output is never written to a
# log), proves it, shows the code big with a Copy button, and when that
# window closes it opens the app with --start.  The app recognises the
# already-running agent (runtime.json / /health) and simply shows it -
# --start means "make sure it is running", never "restart it", so the code
# the owner just sent stays alive.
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
# --------------------------------------------------------------------------
# Windows, not terminal reading
#
# A terminal may sit behind this setup (sudo asks there, apt shows its
# progress there), but every decision and every problem reaches the owner
# in a window: zenity first (GTK, shapes Bengali properly), then the
# tkinter windows in setup-form.py, and only with no display at all does
# anything fall back to the terminal.
# --------------------------------------------------------------------------

has_display() { [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; }

tk_windows_ready() {
    has_display && [ -f "$SCRIPT_DIR/setup-form.py" ] \
        && command -v python3 >/dev/null 2>&1 \
        && python3 -c 'import tkinter' >/dev/null 2>&1
}

show_window() {   # $1 text  [$2=error] - one plain window, or nothing
    has_display || return 1
    if command -v zenity >/dev/null 2>&1; then
        if [ "${2:-}" = error ]; then
            zenity --error --no-markup --title="Techseba Bridge" --width=520 \
                --text="$1" 2>/dev/null
        else
            zenity --info --no-markup --title="Techseba Bridge" --width=520 \
                --ok-label="ঠিক আছে / OK" --text="$1" 2>/dev/null
        fi
        return 0
    fi
    if tk_windows_ready; then
        if [ "${2:-}" = error ]; then
            python3 "$SCRIPT_DIR/setup-form.py" --error "$1" 2>/dev/null
        else
            python3 "$SCRIPT_DIR/setup-form.py" --message "$1" 2>/dev/null
        fi
        return 0
    fi
    return 1
}

window_choice() {
    # $1 title  $2 text  then VALUE LABEL pairs (2 or 3 choices, the
    # cancel/stop one LAST) -> prints the chosen value; 1 = no window here.
    # Zenity has OK, an optional extra button and Cancel, which is exactly
    # that shape; the tkinter window takes the pairs as they are.
    has_display || return 1
    local title="$1" text="$2"; shift 2
    local -a values=() labels=()
    while [ $# -ge 2 ]; do values+=("$1"); labels+=("$2"); shift 2; done
    [ "${#values[@]}" -ge 2 ] || return 1
    if command -v zenity >/dev/null 2>&1; then
        local last=$(( ${#values[@]} - 1 ))
        local -a args=(--question --no-markup --width=560 --title="$title"
            --ok-label="${labels[0]}" --cancel-label="${labels[$last]}"
            --text="$text")
        [ "${#values[@]}" -ge 3 ] && args+=(--extra-button="${labels[1]}")
        local pressed status
        pressed="$(zenity "${args[@]}" 2>/dev/null)"; status=$?
        # An extra button prints its label; OK prints nothing and exits 0.
        if [ -n "$pressed" ] && [ "${#values[@]}" -ge 3 ]; then echo "${values[1]}"
        elif [ $status -eq 0 ]; then echo "${values[0]}"
        else echo "${values[$last]}"; fi
        return 0
    fi
    if tk_windows_ready; then
        local -a pairs=() i
        for i in "${!values[@]}"; do pairs+=("${values[$i]}" "${labels[$i]}"); done
        python3 "$SCRIPT_DIR/setup-form.py" --question "$title" "$text" \
            "${pairs[@]}" 2>/dev/null
        return $?
    fi
    return 1
}

die() {
    printf '\n\033[31m%s\033[0m\n' "$1" >&2
    show_window "$1" error || true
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

bengali_font_present() {
    # Any font that can actually draw Bengali counts - the app window must
    # never be a row of boxes.  Without fontconfig we cannot tell, and the
    # light Noto package is a harmless thing to add.
    command -v fc-list >/dev/null 2>&1 || return 1
    [ -n "$(fc-list :lang=bn 2>/dev/null | head -n 1)" ]
}

gtk_window_present() {
    # The real test, not a package name: can this python3 load GTK 3?
    # No display is needed to ask, and nothing is opened.
    python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' \
        >/dev/null 2>&1
}

install_packages() {
    # Already-installed means no sudo at all: a second PC that is ready
    # should not be asked for a password just to prove a point.
    # xdotool and scrot go in even on Wayland, so logging in on Xorg later
    # just works, with no second setup.
    # The window libraries are required, not niceties: an install
    # without them would leave an icon that opens nothing.
    # python3-gi + gir1.2-gtk-3.0 are the Ubuntu window itself (GTK,
    # the one that shapes Bengali properly -- Tk 8.6 on Linux draws
    # "করো" broken, and broken Bengali in a Bengali-first window is
    # not acceptable).  python3-tk stays too, on purpose: the setup
    # form falls back to tkinter when zenity is missing, and the app
    # falls back to its Tk window if GTK ever breaks.  If this PC's
    # python3 can already import a library, whatever provided it is
    # fine and its package is not demanded.
    local want="python3 xdotool scrot gnome-screenshot xdg-utils
                x11-xserver-utils curl ca-certificates xclip wl-clipboard"
    if ! gtk_window_present; then
        want="$want python3-gi gir1.2-gtk-3.0"
    fi
    if ! python3 -c 'import tkinter' >/dev/null 2>&1; then
        want="$want python3-tk"
    fi
    local missing="" pkg
    for pkg in $want; do
        dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null \
            | grep -q 'install ok installed' || missing="$missing $pkg"
    done
    # fonts-noto-core, the light one (fonts-noto is the whole shelf), and
    # only when no Bengali font is here at all.  Optional on purpose: a
    # font must never be the thing that stops a setup.
    local font_missing=""
    bengali_font_present || font_missing="fonts-noto-core"

    if [ -z "$missing" ] && [ -z "$font_missing" ]; then
        note "দরকারি প্যাকেজ সব আগেই বসানো আছে — sudo লাগল না।"
        return 0
    fi
    note "বসাতে হবে:${missing:- (কিছু না)}${font_missing:+ আর বাংলা ফন্ট ($font_missing)}"

    # Said in a window before any password is asked, so the terminal
    # behind this is never a surprise: what will be installed, and that
    # Ubuntu itself will ask, there, for this one job.
    local choice
    if choice="$(window_choice "Techseba Bridge - দরকারি জিনিস" \
"Bridge-এর app জানালাটার জন্য এই জিনিসগুলো বসাতে হবে:
${missing:-  (মূল প্যাকেজ সব আগেই আছে)}${font_missing:+
  $font_missing — বাংলা লেখা যেন বাক্স বাক্স না দেখায়}

এর মধ্যে GTK (python3-gi) হলো জানালাটা নিজে — ওতেই বাংলা অক্ষর
ঠিকমতো জোড়া লাগে, ভাঙা দেখায় না। সবই Ubuntu-র নিজের সাধারণ প্যাকেজ। বসানোর সময় Ubuntu নিজেই
পেছনের terminal জানালায় sudo পাসওয়ার্ড চাইবে — শুধু এই কাজটার
জন্য, আর আমরা ওটা দেখি না, রাখিও না। কয়েক মিনিট লাগতে পারে।

Ubuntu will ask for your sudo password in the terminal behind this,
for these packages only." \
            ok "বসাও / Install" cancel "বাতিল / Cancel")"; then
        if [ "$choice" != ok ]; then
            if [ -z "$missing" ]; then
                # Only the font was missing: saying no to a font is not
                # saying no to the bridge.
                note "ফন্ট ছাড়াই এগোচ্ছি — আপনার সিদ্ধান্ত।"
                return 0
            fi
            die "বাতিল। কিছুই বসানো হয়নি, Bridge-ও নয়।
পরে আবার চালালেই সেটআপ আবার শুরু হবে। / Cancelled, nothing installed."
        fi
    fi

    ensure_sudo
    sudo apt-get update
    if [ -n "$missing" ]; then
        # shellcheck disable=SC2086  # $missing is a plain package list we built
        apt_install $missing \
            || die "প্যাকেজ বসাতে গিয়ে apt আটকে গেল। পেছনের terminal-এর বার্তাটা দেখুন; Internet ঠিক থাকলে আবার চালান।
/ apt could not install the packages. Check the internet and run this again."
    fi
    if [ -n "$font_missing" ]; then
        if apt_install "$font_missing"; then
            note "বাংলা ফন্ট বসেছে ($font_missing)।"
        else
            # Not fatal, and said plainly rather than hidden.
            note "বাংলা ফন্টটা বসানো গেল না — সেটআপ তবু চলবে।"
            show_window "বাংলা ফন্ট ($font_missing) বসানো গেল না, তবে সেটআপ আটকাচ্ছে না।

App-এর জানালায় বাংলা লেখা বাক্স বাক্স দেখালে পরে নিজে বসিয়ে নিন:
  sudo apt install fonts-noto-core
ইংরেজিতে সবই চলবে। / The Bengali font could not be installed; setup continues." || true
        fi
    fi
    # The app IS the product now, so prove its window libraries are
    # really here instead of leaving an icon that opens nothing -- or,
    # worse, one that opens with broken Bengali because GTK quietly
    # never arrived and the Tk fallback took over.
    gtk_window_present \
        || die "python3-gi বসার পরও GTK জানালা পাওয়া যাচ্ছে না। GTK ছাড়া Ubuntu-তে বাংলা ভাঙা দেখাত, তাই অর্ধেক সেটআপ রেখে যাচ্ছি না।

Terminal-এ নিজে দেখুন:  sudo apt install python3-gi gir1.2-gtk-3.0
তারপর installer আবার চালান। / GTK is still missing after installing python3-gi."
    python3 -c 'import tkinter' >/dev/null 2>&1 \
        || die "python3-tk বসার পরও Tkinter পাওয়া যাচ্ছে না, তাই Bridge-এর app জানালা খুলত না — অর্ধেক সেটআপ রেখে যাচ্ছি না।

Terminal-এ নিজে দেখুন:  sudo apt install python3-tk
তারপর installer আবার চালান। / Tkinter is still missing after installing python3-tk."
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

    # Said in a window first (this function's stdout is the IP, and the
    # window prints nothing), so a browser opening by itself is expected,
    # not alarming - and the same-account point is read before it matters.
    show_window "ধাপ ২ / ৩ — Tailscale

এবার Tailscale-এর লগইন পেজ আপনার browser-এ খুলবে। একই অ্যাকাউন্টে
লগইন করুন, যেটাতে আপনার সহকারী আছে — অন্য অ্যাকাউন্ট হলে সহকারী
এই PC দেখতেই পাবে না।

লগইনটা Tailscale-এর নিজের পেজে; ওই পাসওয়ার্ড আমরা দেখি না।
Ubuntu sudo পাসওয়ার্ড চাইলে পেছনের terminal-এ চাইবে।

Sign in to Tailscale in your browser, with the SAME account your
assistant is on." || true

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

make_app_desktop_file() {   # $1 path  $2 comment  [$3=--start]
    # The one icon.  Terminal=false, because the app is a real window and
    # a black terminal behind it only frightens people; the icon is a
    # system icon name (network-workgroup, in every freedesktop theme),
    # never a file we pretend to ship.  Install folder, state folder and
    # port are written in, so a PC that moved off 8765 opens the app on
    # the port everything else uses.  Paths are quoted for a home folder
    # with a space in it.
    cat > "$1" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Techseba Bridge
Comment=$2
Exec=python3 "$INSTALL_DIR/techseba_bridge_app.py" --install-dir "$INSTALL_DIR" --state-dir "$STATE_DIR" --port $PORT${3:+ $3}
Icon=network-workgroup
Terminal=false
Categories=Network;Utility;
EOF
    chmod +x "$1"
    # GNOME wants a desktop file trusted before it will run on double-click.
    gio set "$1" metadata::trusted true >/dev/null 2>&1 || true
}

remove_old_terminal_shortcuts() {   # $1 desktop dir
    # An earlier install's Start / Pair / Pause / Resume, ours by exact
    # name only - nothing else on the desktop is touched.  Leaving them
    # would leave two ways in, one of them a terminal, and the owner
    # wondering which is real.
    local action removed=""
    for action in start pair pause resume; do
        if [ -f "$1/techseba-bridge-$action.desktop" ] \
           || [ -f "$HOME/.local/share/applications/techseba-bridge-$action.desktop" ]; then
            removed="$removed $action"
        fi
        rm -f "$1/techseba-bridge-$action.desktop" \
              "$HOME/.local/share/applications/techseba-bridge-$action.desktop"
    done
    [ -n "$removed" ] && note "আগের terminal shortcut সরানো হলো:$removed — এখন একটাই app।"
    return 0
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
    print(int(json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8-sig"))["port"]))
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

run_detached() {   # $1 stderr file, rest = command; prints the PID
    # Its own session, no terminal, and it outlives this installer - the
    # bridge must not die because setup closed.  Stdout goes nowhere on
    # purpose: the agent's banner carries the pairing code, and a code in
    # a log file is a code left lying around.  Stderr goes to a temporary
    # file the caller reads only if the start fails, then deletes.
    local errors="$1"; shift
    if command -v setsid >/dev/null 2>&1; then
        setsid "$@" >/dev/null 2>"$errors" < /dev/null &
    else
        nohup "$@" >/dev/null 2>"$errors" < /dev/null &
    fi
    echo $!
}

error_tail() {   # $1 file -> its last few lines, or nothing
    [ -s "$1" ] && tail -n 8 "$1" 2>/dev/null
    return 0
}

open_bridge_app() {
    # The app window, with --start: "make sure the bridge is running, then
    # show it".  The agent this installer just proved is recognised, not
    # restarted, so the pairing code stays alive.  Checked, not hoped: a
    # window that died in its first seconds is said plainly, with why.
    if ! has_display; then
        note "এই session-এ পর্দা নেই, তাই app-এর জানালা খুললাম না।"
        note "Desktop-এ লগইন করে \"Techseba Bridge\" আইকনে চাপ দিলেই খুলবে।"
        return 0
    fi
    local errors pid
    errors="$(mktemp "${TMPDIR:-/tmp}/techseba-bridge-app-XXXXXX")"
    pid="$(run_detached "$errors" python3 "$INSTALL_DIR/techseba_bridge_app.py" \
        --install-dir "$INSTALL_DIR" --state-dir "$STATE_DIR" \
        --port "$PORT" --start)"
    sleep 2
    if kill -0 "$pid" 2>/dev/null \
       || pgrep -f "$INSTALL_DIR/techseba_bridge_app.py" >/dev/null 2>&1; then
        # Ours, or an app window that was already open and took this over.
        rm -f "$errors"
        note "Techseba Bridge app খুলেছে। এরপর থেকে সব ওই জানালাতেই।"
        return 0
    fi
    local why; why="$(error_tail "$errors")"; rm -f "$errors"
    show_window "Bridge চলছে, কিন্তু app-এর জানালাটা খুলল না।

ভয় নেই: Bridge চালু আছে বলে প্রমাণ পাওয়া গেছে, আর কোডটা আপনি
পেয়েছেন — সহকারী জোড়া লাগাতে পারবে। শুধু জানালাটা আসেনি।

Desktop-এর \"Techseba Bridge\" আইকনে আবার চাপ দিয়ে দেখুন।
তবু না খুললে installer-টা আবার চালান; কিছু হারাবে না।
${why:+
যা বলল:
$why}
The bridge is proved running; only its window did not open." error || true
    note "App জানালা খুলল না; Bridge তবু চলছে।"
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
    local choice
    if [ -n "$2" ]; then
        choice="$(window_choice "Techseba Bridge - port দখল / Port in use" "$1" \
            retry "আবার চেষ্টা / Retry" \
            other "অন্য ফাঁকা port $2 / Use port $2" \
            cancel "বাতিল / Cancel")" && { echo "$choice"; return 0; }
    else
        choice="$(window_choice "Techseba Bridge - port দখল / Port in use" "$1" \
            retry "আবার চেষ্টা / Retry" \
            cancel "বাতিল / Cancel")" && { echo "$choice"; return 0; }
    fi
    # No display at all: the terminal is the only place left.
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

নতুন করে সেটআপ করতে হলে আগে Techseba Bridge app-এর ভেতর থেকে
Stop করুন, তারপর \"আবার চেষ্টা\" চাপুন। একই PC-তে দুটো Bridge
একসাথে চালানো নিরাপদ নয়, তাই অন্য port-এ দ্বিতীয়টা খুলছি না।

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
    echo "    কোডটা পাঠিয়ে জানালাটা বন্ধ করলেই Techseba Bridge app খুলবে।"
    echo "    এরপর সব ওই একটা app-এই — থামাতে ভেতর থেকে Stop বা Pause।"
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

কোডটা পাঠিয়ে এই জানালা বন্ধ করলেই Techseba Bridge app-টা খুলবে।
এরপর থেকে সব ওই একটা app-এই — চালু, বন্ধ, Pause, নতুন কোড।
থামাতে চাইলে app-এর ভেতর থেকে Stop বা Pause করুন।" 2>/dev/null)"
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
    # In a window too: this decides what the assistant will be able to
    # do, so it must not be a paragraph in a terminal nobody read.
    show_window "সৎ কথা আগে: এই session-টা Wayland।

Wayland-এ একটা প্রোগ্রাম আরেকটাতে মাউস-কিবোর্ড পাঠাতে পারে না —
ওটা ইচ্ছে করেই এমন। তাই সহকারী স্ক্রিন দেখতে, ফাইল নিতে-দিতে আর
জিনিস খুলতে পারবে, কিন্তু ক্লিক বা টাইপ করতে পারবে না।

পুরোটা চাইলে: লগআউট করে লগইনের পর্দায় গিয়ার আইকনে চেপে
\"Ubuntu on Xorg\" বেছে লগইন করুন। আমি জোর করে বদলাব না।
সেটআপটা এখনই করে রাখা যায়; Xorg-এ গেলেই পুরোটা চলবে, সেটআপ
আবার লাগবে না।" || true
fi

# Before the form, not after it: nobody should fill in a form and only
# then be told a file is missing.  The agent and the app window, found the
# same three ways (the repo folder, flat beside the installer, or under
# it), and both are required - the app expects the agent beside it in the
# install folder, and an agent without its window is the terminal days
# this version exists to end.
AGENT_SOURCE=""
for place in "$SCRIPT_DIR/../agent/techseba_bridge_agent.py" \
             "$SCRIPT_DIR/techseba_bridge_agent.py" \
             "$SCRIPT_DIR/agent/techseba_bridge_agent.py"; do
    [ -f "$place" ] && { AGENT_SOURCE="$place"; break; }
done
[ -n "$AGENT_SOURCE" ] || die "Agent পাওয়া যাচ্ছে না (agent/techseba_bridge_agent.py)।
পুরো Techseba Bridge ফোল্ডারটা খুলে তার ভেতর থেকে installer চালান।"

APP_SOURCE=""
for place in "$SCRIPT_DIR/../app/techseba_bridge_app.py" \
             "$SCRIPT_DIR/techseba_bridge_app.py" \
             "$SCRIPT_DIR/app/techseba_bridge_app.py"; do
    [ -f "$place" ] && { APP_SOURCE="$place"; break; }
done
[ -n "$APP_SOURCE" ] || die "App-এর জানালাটা পাওয়া যাচ্ছে না (app/techseba_bridge_app.py)।

জানালা ছাড়া Bridge বসিয়ে দিচ্ছি না — তাহলে চালু-বন্ধের জায়গাই
থাকত না। পুরো Techseba Bridge ফোল্ডারটা খুলে তার ভেতর থেকে
installer চালান। / The app window is missing; unzip the whole folder."

# The GTK window lives beside the app file, always: the app imports it
# from its own folder, and without it Ubuntu would fall back to Tk and
# its broken Bengali.  Required, not optional, for the same reason.
GTK_SOURCE="$(dirname "$APP_SOURCE")/techseba_bridge_gtk.py"
[ -f "$GTK_SOURCE" ] || die "GTK জানালাটা পাওয়া যাচ্ছে না (app/techseba_bridge_gtk.py)।

ওটা ছাড়া Ubuntu-তে বাংলা ভাঙা দেখাত, তাই বসিয়ে দিচ্ছি না। পুরো
Techseba Bridge ফোল্ডারটা খুলে তার ভেতর থেকে installer চালান।
/ The GTK window is missing; unzip the whole folder."

# No pretend features: an agent without a Linux backend would show a test
# screen and quietly do nothing, and the owner would be the last to know.
if ! grep -q 'xdotool' "$AGENT_SOURCE"; then
    die "এই agent-টাতে Linux-এর স্ক্রিন-মাউস-কিবোর্ড এখনো নেই, তাই আমি বসাচ্ছি না।
ভুয়া জিনিস বসিয়ে \"হয়ে গেছে\" বলা যাবে না। নতুন সংস্করণ নিয়ে আবার চালান।
/ This agent build has no Linux backend yet; refusing to install a pretend one."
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

step "দরকারি প্যাকেজ (python3, বাংলা ঠিক রাখতে GTK জানালা, xdotool, scrot...)"
install_packages

# All three files really are Python this PC can read, checked now that python3
# is certainly here - not discovered at the end, after everything else.
# compile() in memory only: nothing is run and no __pycache__ is left in
# the owner's downloaded folder.
if ! python3 - "$AGENT_SOURCE" "$APP_SOURCE" "$GTK_SOURCE" <<'PY' 2>/dev/null
import pathlib, sys
for name in sys.argv[1:]:
    compile(pathlib.Path(name).read_text(encoding="utf-8"), name, "exec")
PY
then
    die "Bridge-এর ফাইলের একটা এই PC-র Python পড়তে পারছে না — ফোল্ডারটা অর্ধেক নামানো বা পুরোনো হতে পারে।

Techseba Bridge আবার নামিয়ে পুরো ফোল্ডারটা খুলে installer চালান।
কিছুই বসানো হয়নি। / A Bridge file does not parse; download it again."
fi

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

step "Bridge আর তার app জানালা কপি, আর আপনার পছন্দগুলো"
mkdir -p "$INSTALL_DIR" "$STATE_DIR"
cp "$AGENT_SOURCE" "$INSTALL_DIR/techseba_bridge_agent.py"
# Beside the agent, which is where the app looks for it - and the
# uninstaller beside both, which is where the app's Uninstall button
# looks.  The control script stays for anyone who wants a terminal;
# no shortcut points at it any more.
cp "$APP_SOURCE" "$INSTALL_DIR/techseba_bridge_app.py"
# Beside the app, which is the only place it looks for its GTK window.
cp "$GTK_SOURCE" "$INSTALL_DIR/techseba_bridge_gtk.py"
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
    config = json.loads(path.read_text(encoding="utf-8-sig"))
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

step "একটাই আইকন — Techseba Bridge app"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
mkdir -p "$DESKTOP_DIR" "$HOME/.local/share/applications"
remove_old_terminal_shortcuts "$DESKTOP_DIR"
make_app_desktop_file "$DESKTOP_DIR/techseba-bridge.desktop" \
    "আপনার নিজের PC, আপনার নিজের সহকারী — চালু, বন্ধ, Pause, নতুন কোড, সব এক জানালায়"
cp "$DESKTOP_DIR/techseba-bridge.desktop" "$HOME/.local/share/applications/"
chmod +x "$HOME/.local/share/applications/techseba-bridge.desktop"
note "Desktop আর app তালিকায় একটাই \"Techseba Bridge\"। Terminal-এর কোনো shortcut নেই।"

AUTOSTART_FILE="$HOME/.config/autostart/techseba-bridge.desktop"
if [ "$AUTO_START" = yes ]; then
    mkdir -p "$HOME/.config/autostart"
    # The app itself, with --start: the bridge comes up AND its window is
    # there to be seen, with Stop in it.  Never a silent agent, and never
    # a terminal.
    make_app_desktop_file "$AUTOSTART_FILE" \
        "লগইন করলে নিজে শুরু হয়, কারণ মালিক চেয়েছেন" --start
    note "লগইন করলে app-এর জানালা নিজে খুলবে, Bridge চালু অবস্থায়: $AUTOSTART_FILE"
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
    # One window, not four terminal shortcuts (v0.4.0 onwards).
    "app": "techseba_bridge_app.py",
}
path = pathlib.Path(os.environ["INSTALL_DIR"]) / "install.json"
path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PY

step "ধাপ ৩ / ৩ — Bridge চালু করে pairing code আনা"

# A PAUSED file from before would let the agent start and even hand us a
# code, while refusing the pairing itself - a "proved" setup whose code
# does not work.  The owner's switch, so the owner decides, in a window.
if [ -f "$STATE_DIR/PAUSED" ]; then
    PAUSE_CHOICE=""
    PAUSE_CHOICE="$(window_choice "Techseba Bridge - বন্ধ করা আছে" \
"এই PC-তে Bridge আগে থেকে Pause করা আছে।

Pause থাকলে নতুন কোড এলেও সহকারী জোড়া লাগাতে পারবে না —
তাই চুপিচুপি খুলে দিচ্ছি না, আবার কাজ না করা কোডও দিচ্ছি না।

Pause তুলে সেটআপ শেষ করব? না বললে ফাইল আর আইকন যেমন বসেছে
তেমনই থাকবে, পরে app-এর ভেতর থেকে নিজে চালু করতে পারবেন।

The bridge is paused from before. Lift the pause and finish?" \
        resume "Pause তুলে চালু করো" cancel "এখন থাক / Stop here")" || PAUSE_CHOICE=""
    if [ -z "$PAUSE_CHOICE" ]; then
        printf 'Bridge Pause করা আছে। Pause তুলে চালু করব? [y/N] '
        read -r answer || answer=""
        case "$answer" in y|Y|yes|Yes|হ্যাঁ) PAUSE_CHOICE=resume ;; *) PAUSE_CHOICE=cancel ;; esac
    fi
    if [ "$PAUSE_CHOICE" != resume ]; then
        echo
        echo "  ঠিক আছে — Bridge Pause-ই থাকল, কোনো কোড তৈরি হয়নি।"
        echo "  \"Techseba Bridge\" আইকনটা বসানো আছে; যখন চাইবেন ওখান থেকেই চালু করুন।"
        exit 0
    fi
    rm -f "$STATE_DIR/PAUSED"
    note "Pause তোলা হলো, আপনার কথায়।"
fi

# Started here, directly, with no terminal window - see the top of this
# file for why the installer and not the app: only this code file, which
# the agent writes itself after it is really listening, can prove the
# code in the final window.  Never scraped from anywhere, which is how a
# failed start once turned into a blank code and a cheerful "done".
CODE_FILE="$(mktemp "${TMPDIR:-/tmp}/techseba-bridge-code-XXXXXX")"
AGENT_ERRORS="$(mktemp "${TMPDIR:-/tmp}/techseba-bridge-agent-XXXXXX")"
BRIDGE_PID="$(run_detached "$AGENT_ERRORS" python3 -u \
    "$INSTALL_DIR/techseba_bridge_agent.py" \
    --port "$PORT" --pair --code-file "$CODE_FILE")"
note "Bridge চালু করছি (port $PORT) — terminal জানালা ছাড়া, প্রমাণের অপেক্ষায়..."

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
    # Died already?  Then a minute of hoping helps nobody; its own words
    # are in the error file and go into the window below.
    kill -0 "$BRIDGE_PID" 2>/dev/null || break
    sleep 0.5
done
rm -f "$CODE_FILE"

if [ "$PROVEN" != yes ]; then
    WHY="$(error_tail "$AGENT_ERRORS")"; rm -f "$AGENT_ERRORS"
    die "সেটআপ শেষ হয়নি — Bridge চালু হয়েছে বলে প্রমাণ পাইনি, তাই কোনো কোডও দেখাচ্ছি না।

Tailscale Connected আছে কিনা দেখুন, আর port $PORT এর মধ্যে অন্য
কিছু নিয়ে নিয়েছে কিনা। ফাইল আর আইকন বসানো আছে, installer আবার
চালানো নিরাপদ — port দখল থাকলে এবার অন্য ফাঁকা port বাছতে দেবে।
${WHY:+
Bridge যা বলল:
$WHY}
/ Setup did not finish: the bridge could not be proven running, so no code."
fi
rm -f "$AGENT_ERRORS"
note "প্রমাণ পাওয়া গেছে: কোড এসেছে, আর /health বলছে Bridge চলছে, জোড়া খোলা।"

# The code first, in its own big window with Copy - it exists nowhere else,
# so the app must not be a distraction in front of it.  Then the app.
show_final "$DEVICE_NAME" "$IP" "$CODE"

if [ "$SESSION" = wayland ]; then
    echo "  মনে রাখবেন: এখন Wayland, তাই ক্লিক-টাইপ চলবে না।"
    echo "  লগআউট করে \"Ubuntu on Xorg\" বেছে ঢুকলেই পুরোটা চলবে, সেটআপ আবার লাগবে না।"
    echo
fi

open_bridge_app
