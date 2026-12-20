#!/usr/bin/env python3
"""Techseba Bridge agent -- the owner's own door to the owner's own PC.

This program runs, visibly, in the owner's own desktop session (Windows,
or Linux/Ubuntu) and lets ONE
paired client (typically the owner's AI assistant) take screenshots, move
the mouse, type, open things and move files.  It is consent-first by
design; see docs/PROTOCOL.md and docs/DESIGN.md in the project repository.

Safety properties, all enforced in this file:

* It binds ONLY to a Tailscale IPv4 address (100.64.0.0/10), or to
  127.0.0.1 when explicitly started with ``--localhost``.  Never 0.0.0.0,
  never a LAN or public address.  Peers outside the tailnet range are
  rejected too (loopback only in localhost mode).  Encryption and device
  identity are Tailscale's (WireGuard) job.
* No client can do anything before pairing with a one-time code that is
  shown in this console window (10 minutes, 5 attempts).  Only the
  SHA-256 hash of the issued token is stored.  Pairing again revokes the
  previous client.
* The console window is the off switch: Ctrl+C or closing it ends access
  immediately.  A ``PAUSED`` file in the state directory makes every
  action endpoint answer 403 (health/info still answer).
* Every action is written to a local JSON-lines audit log.  Typed text is
  logged only as a character count; tokens and pairing codes never are.
* Shell commands are OFF by default.  The owner turns them on in
  ``config.json`` (``"allow_commands": true``) or with ``--allow-commands``
  for a single run.
* The agent's own state directory (token hash, config, log) cannot be read
  or written through the file endpoints, symlinks included.
* No persistence, no hidden window, no service: this file does nothing
  unless the owner runs it.

Since 0.3.0 the agent can also be *read* cheaply, so an AI assistant does
not have to take a full screenshot to find one button: ``/observe`` (the
default first call), ``/ui`` (accessibility elements as a few text lines,
with an ``unchanged`` answer when nothing moved), ``/ui/click`` by name or
id, ``/text``, ``/screen/changes`` (tile hashes, not pixels), region and
preview screenshots, server-side ``/wait``, and batched ``/actions``.
Accessibility comes from what the operating system already ships --
Windows UI Automation through built-in PowerShell, AT-SPI on Linux where
present -- never from a new dependency, and a machine that cannot expose
elements says so and points at the screenshot instead of inventing a tree.
Password field values are never read, returned or logged.  These reading
endpoints are behind the same token and the same PAUSED switch as the
screenshot: pausing means the owner said stop looking, too.

Since 0.4.0 the owner also has four separate switches -- screen, input,
files and commands (``allow_screen`` / ``allow_input`` / ``allow_files``
in ``config.json``, on unless explicitly ``false``; commands keep their
old off-by-default rule) -- and the desktop app can talk to a running
agent through two small files in the state directory
(``control-request.json`` / ``control-result.json``, plus
``runtime.json`` saying which agent is running).  That is deliberately
*not* a new network port: the paired client cannot touch the state
directory through the file endpoints, so only a program already running
as the owner on the owner's own PC can ask for a pairing code, flip a
switch, revoke the client or stop the agent.  Pairing codes and tokens
still never reach the audit log.

Pure Python 3.10+ standard library, zero Python dependencies, one file.
The Windows backend uses ctypes (GDI for screenshots, SendInput for
Unicode typing).  The Linux backend calls the ordinary desktop tools if
they are installed (X11: scrot/maim/import, xdotool, xdg-open; Wayland:
grim/gnome-screenshot, with input honestly unavailable -- see below) and
says exactly which packages are missing instead of pretending.  With
``--fake`` -- and only then -- a recording fake backend is used, which is
how the test suite runs anywhere.  There is no silent fallback to fake:
a machine that cannot really be controlled says so, out loud.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import getpass
import hashlib
import hmac
import ipaddress
import json
import locale
import os
import platform
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import zlib
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

VERSION = "0.4.2"
NAME = "techseba-bridge"
DEFAULT_PORT = 8765

# Exit codes are part of the installer-facing interface; keep them stable.
#   0  stopped normally
#   1  could not start for another explained reason (no Tailscale, no desktop)
#   2  bad command line / bad port (argparse uses 2 too)
#   3  BIND FAILED: the port is taken or the address cannot be listened on.
#      The agent did NOT start and --code-file was NOT created, so an
#      installer must show a failure -- never a pairing code, never "done".
#   4  --code-file was asked for but could not be written; the agent stops
#      and frees the port rather than running in a half-set-up state.
EXIT_BIND_FAILED = 3
EXIT_CODE_FILE_FAILED = 4

TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
# Windows, learned on the first real PC (0.4.0, 2026-12-20): since the
# app window starts this agent under pythonw.exe there is no console to
# inherit, so Windows handed every console child (tailscale.exe, the
# shell behind /command) a new black window that flashed open and shut.
# Background helpers get CREATE_NO_WINDOW; their output is captured and
# logged either way, so nothing the owner should see is hidden.
CREATE_NO_WINDOW = 0x08000000


def _no_window_flags(platform: str | None = None) -> int:
    return CREATE_NO_WINDOW if (platform or sys.platform) == "win32" else 0
LOOPBACK_IPS = {"127.0.0.1", "::1"}

PAIRING_TTL_SECONDS = 10 * 60
PAIRING_MAX_ATTEMPTS = 5
# Unambiguous alphabet: no I, L, O, 0 or 1, so the code survives being read
# aloud or copied from a photo of the screen.
PAIRING_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

MAX_FILE_BYTES = 100 * 1024 * 1024      # download / upload cap (100 MB)
MAX_JSON_BYTES = 1024 * 1024            # JSON request body cap
MAX_TYPE_CHARS = 20_000                 # one /keyboard/type call
MAX_COMMAND_TIMEOUT = 600
DEFAULT_COMMAND_TIMEOUT = 60

# Token-efficient perception (0.3.0).  Every number here is a hard bound a
# client cannot talk its way past: the point of these endpoints is that an
# AI assistant can look at the screen cheaply, not that it can ask the
# owner's PC for an unbounded tree, an unbounded wait, or an unbounded
# batch of actions.
UI_DEFAULT_MAX = 200            # elements in one /ui answer
UI_MAX_ELEMENTS = 1000
UI_COLLECT_MAX = 2000           # what a backend may gather before filtering
UI_SNAPSHOT_TTL = 120           # seconds a snapshot's e-ids stay clickable
UI_NAME_CHARS = 80              # display truncation, names
UI_VALUE_CHARS = 60             # display truncation, values
TEXT_DEFAULT_MAX_CHARS = 4000
OBSERVE_DEFAULT_MAX_CHARS = 3000
MAX_TEXT_CHARS = 20_000
SCREEN_TILE_COLS = 16           # change detection grid
SCREEN_TILE_ROWS = 9
SCREEN_MAX_REGIONS = 12
PREVIEW_WIDTH = 640
WAIT_DEFAULT_TIMEOUT = 30.0
WAIT_MAX_TIMEOUT = 120.0
WAIT_DEFAULT_POLL = 0.5
ACTIONS_MAX = 50                # actions in one batch
ACTIONS_MAX_SECONDS = 180       # ... and the whole batch's wall clock
SLEEP_MAX_MS = 10_000

# The owner's four switches (0.4.0).  Screen, input and files are what the
# agent has always done, so they stay on unless config.json says an
# explicit false -- a config written by an older version, or no config at
# all, behaves exactly as it always has.  Commands keep the opposite,
# older rule: off unless the owner said yes (config.json true, or
# --allow-commands for one run).
PERMISSION_CONFIG_KEYS = {
    "screen": "allow_screen",
    "input": "allow_input",
    "files": "allow_files",
    "commands": "allow_commands",
}
PERMISSION_LABELS = {
    "screen": "screen access",
    "input": "mouse and keyboard input",
    "files": "file access",
    "commands": "commands",
}

# Local control (0.4.0): the desktop app drops control-request.json into
# the state directory, the agent answers in control-result.json.  Files,
# not a port -- see the module docstring.  A request is one small object,
# so anything large is not one; and a request left over from long ago
# (say, a shutdown asked for before a crash) must not fire the next time
# the agent starts, so old requests are answered with an error, never run.
CONTROL_POLL_SECONDS = 0.4
CONTROL_MAX_BYTES = 64 * 1024
CONTROL_MAX_AGE_SECONDS = 120
CONTROL_ACTIONS = ("status", "open_pairing", "close_pairing", "revoke",
                   "set_permission", "set_settings", "shutdown")

# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


class ApiError(Exception):
    """An error that maps directly onto a JSON HTTP error response."""

    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_tailscale_ip(value: str) -> bool:
    """True if *value* is an IPv4 address inside 100.64.0.0/10."""
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return isinstance(ip, ipaddress.IPv4Address) and ip in TAILSCALE_NET


def peer_allowed(peer: str, localhost_mode: bool) -> bool:
    """Who may talk to us at all, before auth is even looked at."""
    if localhost_mode:
        return peer in LOOPBACK_IPS
    return is_tailscale_ip(peer)


def check_bind_address(host: str) -> bool:
    """Validate a bind address; returns True for localhost mode.

    This is the single gate every bind goes through, so there is no code
    path that can end up listening on 0.0.0.0 or a LAN/public address.
    """
    if host in LOOPBACK_IPS:
        return True
    if is_tailscale_ip(host):
        return False
    raise ValueError(
        f"refusing to bind {host!r}: Techseba Bridge listens only on a "
        "Tailscale address (100.64.0.0/10) or on 127.0.0.1 (--localhost)"
    )


def default_state_dir() -> Path:
    """One obvious folder the owner can find, inspect and delete.

    Windows: %APPDATA%\\TechsebaBridge.  Linux (and elsewhere):
    ~/.techseba-bridge -- deliberately not split across XDG config/state
    folders, because "where is it and how do I remove it?" should have a
    one-folder answer.  docs/PROTOCOL.md says the same.
    """
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "TechsebaBridge"
    return Path.home() / ".techseba-bridge"


def utf16_code_units(text: str) -> list[int]:
    """UTF-16 code units of *text* (astral characters give a surrogate pair)."""
    raw = text.encode("utf-16-le")
    return list(struct.unpack(f"<{len(raw) // 2}H", raw)) if raw else []


def console_text(text: str, plain_console: bool = False) -> str:
    """Screen text, ASCII-only in plain mode.

    The legacy Windows console mangles Bengali conjuncts (যুক্তাক্ষর) even
    when the bytes are correct UTF-8, so ``--plain-console`` messages are
    written in clear English to begin with.  This is the backstop for the
    dynamic parts nobody here controls -- a PC name, a folder path, an
    error from the operating system: in plain mode any non-ASCII character
    becomes ``?`` on screen instead of a broken glyph.  Only the screen is
    affected; the audit log file always keeps the real text.
    """
    if not plain_console:
        return text
    return text.encode("ascii", "replace").decode("ascii")


def clean_display_name(value: object) -> str | None:
    """A name from config/state, safe to put on one console line, or None.

    There is deliberately no built-in assistant name: this is a public,
    open-source app, so without ``assistant_name`` in config.json (which
    the installer may set) every message just says "your AI assistant".
    """
    if not isinstance(value, str):
        return None
    name = "".join(char for char in value if char.isprintable()).strip()
    return name[:80] or None


def write_pairing_code_file(path: Path, code: str) -> None:
    """Write *only* ``code + newline`` to *path*, atomically.

    This is how an installer learns the pairing code -- never by scraping
    the console, which is exactly how a failed start once produced a
    blank setup window.  Callers must call this only after the server has
    bound successfully and only when a pairing code really exists, so the
    file's existence means "listening, and this code works".

    Atomic: a unique temp file in the same folder, then ``os.replace``, so
    a reader sees either no file or the whole code, never half of it.
    Mode 0600 is best-effort (``mkstemp`` already creates 0600 on POSIX;
    Windows has no POSIX modes, and a chmod failure must not stop setup).
    """
    path = Path(path)
    parent = path.parent if str(path.parent) else Path(".")
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=parent, prefix=path.name + ".",
                                    suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as handle:
            handle.write(code + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:                        # before the rename, so it lands private
            os.chmod(tmp, 0o600)
        except OSError:
            pass                    # best effort, notably on Windows
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def write_json_atomic(path: Path, payload: dict, private: bool = False) -> None:
    """Write *payload* as JSON to *path*, atomically.

    Same shape as write_pairing_code_file(): a unique temp file in the same
    folder, flushed, then ``os.replace`` -- a reader (the desktop app
    watching for control-result.json, say) sees either the old file or the
    whole new one, never half of it, and two writers never share a temp
    name.  ``private`` asks for mode 0600, best-effort: a control result
    can carry a pairing code, and Windows simply has no POSIX modes to set.
    """
    path = Path(path)
    parent = path.parent if str(path.parent) else Path(".")
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=parent, prefix=path.name + ".",
                                    suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, indent=2, ensure_ascii=False)
                         + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        if private:
            try:                    # before the rename, so it lands private
                os.chmod(tmp, 0o600)
            except OSError:
                pass                # best effort, notably on Windows
        os.replace(tmp, path)
        if private:
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


class ControlError(Exception):
    """A local control request that cannot be done; the message is the answer.

    Never fatal: the watcher turns this into ``{"ok": false, ...}`` in
    control-result.json and keeps the agent running.
    """


# --------------------------------------------------------------------------
# PNG encoding (zlib only -- no Pillow) and screenshot downscaling
# --------------------------------------------------------------------------
# Backends hand us raw BGRA pixels, top-down, 4 bytes per pixel, exactly as
# Windows GDI produces them.  We convert to RGB and write a plain PNG with
# filter type 0 on every row; zlib does the real work.


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def encode_png_rgb(width: int, height: int, rgb: bytes) -> bytes:
    stride = width * 3
    if len(rgb) != stride * height:
        raise ValueError("pixel buffer does not match image size")
    rows = b"".join(
        b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height)
    )
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(rows, 6))
        + _png_chunk(b"IEND", b"")
    )


def bgra_to_rgb(bgra: bytes) -> bytes:
    # Slicing with a step keeps this in C; a per-pixel Python loop over a
    # 4K screen would take seconds.
    rgb = bytearray(len(bgra) // 4 * 3)
    rgb[0::3] = bgra[2::4]   # R
    rgb[1::3] = bgra[1::4]   # G
    rgb[2::3] = bgra[0::4]   # B
    return bytes(rgb)


def downscale_bgra(width: int, height: int, bgra: bytes,
                   max_width: int) -> tuple[int, int, bytes]:
    """Nearest-neighbour downscale to at most *max_width* pixels wide.

    Nearest neighbour is deliberate: it is fast in pure Python and keeps
    text edges crisp, which matters more than smoothness when the reader
    is an AI assistant deciding where to click.
    """
    if max_width >= width:
        return width, height, bgra
    new_w = max_width
    new_h = max(1, round(height * max_width / width))
    # View the pixels as 32-bit words so one pick moves a whole pixel.
    src = memoryview(bgra).cast("I")
    xs = [min(width - 1, (x * width) // new_w) for x in range(new_w)]
    out = bytearray(new_w * new_h * 4)
    dst = memoryview(out).cast("I")
    for y in range(new_h):
        row = min(height - 1, (y * height) // new_h) * width
        base = y * new_w
        for i, x in enumerate(xs):
            dst[base + i] = src[row + x]
    return new_w, new_h, bytes(out)


def crop_bgra(width: int, height: int, bgra: bytes,
              x: int, y: int, crop_w: int, crop_h: int) -> bytes:
    """The rectangle (x, y, crop_w, crop_h) of a BGRA frame, frame-relative.

    Callers clamp first; this assumes the rectangle is really inside.
    """
    stride = width * 4
    return b"".join(
        bgra[(y + row) * stride + x * 4:(y + row) * stride + (x + crop_w) * 4]
        for row in range(crop_h))


def screenshot_png(width: int, height: int, bgra: bytes,
                   max_width: int | None) -> tuple[int, int, bytes]:
    if max_width:
        width, height, bgra = downscale_bgra(width, height, bgra, max_width)
    return width, height, encode_png_rgb(width, height, bgra_to_rgb(bgra))


def png_size(data: bytes) -> tuple[int, int]:
    """(width, height) from a PNG's IHDR, without decoding any pixels."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise RuntimeError("the screenshot tool did not produce a PNG")
    return struct.unpack(">II", data[16:24])


def decode_png_bgra(data: bytes) -> tuple[int, int, bytes]:
    """Decode a PNG to BGRA, in pure Python.

    Only needed on Linux, and only when a screenshot tool's PNG must be
    downscaled (otherwise the PNG is sent exactly as the tool made it).
    Handles what screenshot tools actually emit: non-interlaced, 8- or
    16-bit, grey / RGB / palette / grey+alpha / RGBA, all five row
    filters.  Anything else raises a clear error rather than guessing.
    Pure Python unfiltering of a big screen takes a few seconds; that is
    the honest price of zero dependencies, and it is paid only for a
    downscaled Linux screenshot.
    """
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("not a PNG")
    width = height = bit_depth = color_type = interlace = None
    palette, idat = b"", []
    pos = 8
    while pos + 8 <= len(data):
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, chunk = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + size]
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = \
                struct.unpack(">IIBBBBB", chunk[:13])
        elif kind == b"PLTE":
            palette = chunk
        elif kind == b"IDAT":
            idat.append(chunk)
        elif kind == b"IEND":
            break
        pos += 12 + size
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if not width or channels is None or bit_depth not in (8, 16) or interlace:
        raise RuntimeError(
            f"unsupported PNG (colour type {color_type}, {bit_depth}-bit, "
            f"interlace {interlace}); take the screenshot without max_width, "
            "which needs no decoding")
    if color_type == 3 and bit_depth != 8:
        raise RuntimeError("unsupported palette PNG; take the screenshot "
                           "without max_width")

    raw = zlib.decompress(b"".join(idat))
    bytes_per_sample = bit_depth // 8
    bpp = channels * bytes_per_sample          # filter distance, in bytes
    stride = width * bpp
    if len(raw) < height * (stride + 1):
        raise RuntimeError("the PNG ended early")

    out = bytearray(height * stride)
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        filter_type = raw[start]
        line = bytearray(raw[start + 1:start + 1 + stride])
        if filter_type == 1:                   # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif filter_type == 2:                 # Up
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:                 # Average
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + (left + previous[i]) // 2) & 0xFF
        elif filter_type == 4:                 # Paeth
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = previous[i]
                c = previous[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                predictor = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + predictor) & 0xFF
        elif filter_type != 0:
            raise RuntimeError(f"unknown PNG row filter {filter_type}")
        out[y * stride:(y + 1) * stride] = line
        previous = line

    pixels = bytes(out)
    if bit_depth == 16:
        pixels = pixels[::2]                   # big-endian: keep the high byte
    count = width * height
    bgra = bytearray(count * 4)
    bgra[3::4] = b"\xff" * count
    if color_type == 6:                        # RGBA
        bgra[0::4], bgra[1::4], bgra[2::4] = pixels[2::4], pixels[1::4], pixels[0::4]
    elif color_type == 2:                      # RGB
        bgra[0::4], bgra[1::4], bgra[2::4] = pixels[2::3], pixels[1::3], pixels[0::3]
    elif color_type in (0, 4):                 # grey, grey+alpha
        grey = pixels if color_type == 0 else pixels[0::2]
        bgra[0::4] = bgra[1::4] = bgra[2::4] = grey
    else:                                      # palette, via translate tables
        tables = [bytes(palette[i * 3 + c] if i * 3 + c < len(palette) else 0
                        for i in range(256)) for c in range(3)]
        bgra[0::4] = pixels.translate(tables[2])
        bgra[1::4] = pixels.translate(tables[1])
        bgra[2::4] = pixels.translate(tables[0])
    return width, height, bytes(bgra)


# --------------------------------------------------------------------------
# Keyboard vocabulary (platform independent, so the fake backend and the
# server validate exactly what the Windows backend can press)
# --------------------------------------------------------------------------
# Virtual-key codes: https://learn.microsoft.com/windows/win32/inputdev/virtual-key-codes

VK_CODES: dict[str, int] = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D,
    "pause": 0x13, "capslock": 0x14, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23,
    "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E, "del": 0x2E,
    "shift": 0x10, "ctrl": 0x11, "control": 0x11, "alt": 0x12,
    "win": 0x5B, "menu": 0x5D,
    "numlock": 0x90, "scrolllock": 0x91,
    # OEM punctuation (positions on a US layout; other layouts may label
    # these keys differently, which is a Windows fact, not something we hide)
    "semicolon": 0xBA, "equals": 0xBB, "comma": 0xBC, "minus": 0xBD,
    "period": 0xBE, "slash": 0xBF, "backtick": 0xC0, "lbracket": 0xDB,
    "backslash": 0xDC, "rbracket": 0xDD, "quote": 0xDE,
}
VK_CODES.update({f"f{n}": 0x70 + n - 1 for n in range(1, 25)})          # F1..F24
VK_CODES.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz"})
VK_CODES.update({c: ord(c) for c in "0123456789"})
VK_CODES.update({
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF,
    "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE, " ": 0x20,
})

MODIFIER_VKS: dict[str, int] = {
    "shift": 0x10, "ctrl": 0x11, "control": 0x11,
    "alt": 0x12, "option": 0x12,
    "win": 0x5B, "windows": 0x5B, "super": 0x5B, "cmd": 0x5B, "meta": 0x5B,
}

# Keys Windows expects with KEYEVENTF_EXTENDEDKEY (the "grey" navigation
# cluster and friends); without it some applications see numpad keys.
EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # pgup/dn end home arrows
    0x2C, 0x2D, 0x2E,                                  # printscreen ins del
    0x5B, 0x5C, 0x5D,                                  # win keys, menu
}


def normalise_key(key: object) -> str:
    if not isinstance(key, str) or not key.strip():
        raise ApiError(400, "key must be a non-empty string")
    name = key.strip().lower().replace(" ", "").replace("_", "").replace("-", "") \
        if len(key.strip()) > 1 else key.strip().lower()
    if name not in VK_CODES:
        raise ApiError(400, f"unknown key {key!r}")
    return name


def normalise_modifiers(modifiers: object) -> list[str]:
    if modifiers is None:
        return []
    if not isinstance(modifiers, list) or not all(isinstance(m, str) for m in modifiers):
        raise ApiError(400, "modifiers must be a list of strings")
    result = []
    for modifier in modifiers:
        name = modifier.strip().lower()
        if name not in MODIFIER_VKS:
            raise ApiError(400, f"unknown modifier {modifier!r}")
        if MODIFIER_VKS[name] not in [MODIFIER_VKS[m] for m in result]:
            result.append(name)
    return result


# --------------------------------------------------------------------------
# Win32 structures for SendInput
# --------------------------------------------------------------------------
# Defined with plain ctypes types (not ctypes.wintypes, which does not exist
# off Windows) so the layouts can be unit-tested on Linux too.  Sizes:
# 64-bit  INPUT=40  MOUSEINPUT=32  KEYBDINPUT=24
# 32-bit  INPUT=28  MOUSEINPUT=24  KEYBDINPUT=16
# ULONG_PTR is pointer-sized, hence c_size_t.  Getting this wrong makes
# SendInput silently do nothing, so the tests pin the sizes down.

DWORD = ctypes.c_uint32
LONG = ctypes.c_int32
WORD = ctypes.c_uint16
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
        ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
        ("time", DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", DWORD), ("u", _INPUT_UNION)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", DWORD), ("biWidth", LONG), ("biHeight", LONG),
        ("biPlanes", WORD), ("biBitCount", WORD), ("biCompression", DWORD),
        ("biSizeImage", DWORD), ("biXPelsPerMeter", LONG),
        ("biYPelsPerMeter", LONG), ("biClrUsed", DWORD),
        ("biClrImportant", DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    # Three DWORDs of colour space: enough for BI_RGB 32 bpp (no palette),
    # and also the mask area Windows may touch.
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", DWORD * 3)]


class RECT(ctypes.Structure):
    _fields_ = [("left", LONG), ("top", LONG),
                ("right", LONG), ("bottom", LONG)]


def _keyboard_input(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    item = INPUT()
    item.type = 1  # INPUT_KEYBOARD
    item.u.ki.wVk = vk
    item.u.ki.wScan = scan
    item.u.ki.dwFlags = flags
    item.u.ki.time = 0
    item.u.ki.dwExtraInfo = 0
    return item


# --------------------------------------------------------------------------
# Reading the screen cheaply: the UI model, its text form, tile hashes
# --------------------------------------------------------------------------
# A screenshot costs an AI assistant thousands of tokens; most of the time
# it only needs "there is a Yes button, here".  So backends hand us a raw
# accessibility tree and everything platform-independent happens here, in
# one place, where it can be tested without a desktop:
#
#   raw (from a backend)     {"source": "uia"|"win32"|"atspi"|"window-list"
#                             |"fake", "note": str|None, "capped": bool,
#                             "windows": [{"title", "app", "rect": [x,y,w,h],
#                                          "active": bool, "elements": [...]}]}
#   raw element              {"role", "name", "rect", "enabled", "password",
#                             "value"|None, "text"|None, "state"|None}
#                            ("text" is long readable content -- a document,
#                            a terminal -- kept for /text and /wait, never
#                            put in a /ui answer, where it would defeat the
#                            whole point)
#
# normalise_ui() is the gate: password values are destroyed there even if a
# backend carelessly supplied one, invisible and empty things are dropped,
# ids are assigned, and the snapshot hash is computed.  Nothing downstream
# ever sees the raw tree, so there is no second place a password could leak
# from.

# Roles a client can act on.  One small vocabulary across Windows UI
# Automation, Win32 classes and AT-SPI, so an AI learns it once.
INTERACTIVE_ROLES = {
    "button", "edit", "checkbox", "radio", "combobox", "listitem",
    "menuitem", "tab", "link", "slider", "spinner", "treeitem",
    "dataitem", "splitbutton", "document", "terminal", "scrollbar",
}
# Roles whose content is reading matter for /text.
READABLE_ROLES = {"text", "document", "edit", "terminal", "statusbar",
                  "tooltip", "heading"}

_ROLE_ALIASES = {
    # Windows UI Automation ControlType names, already stripped of the
    # "ControlType." prefix and lowercased without spaces
    "radiobutton": "radio", "tabitem": "tab", "hyperlink": "link",
    "tree": "tree", "datagrid": "table", "dataitem": "dataitem",
    "headeritem": "header", "titlebar": "titlebar", "thumb": "thumb",
    "custom": "custom", "semanticzoom": "custom", "appbar": "toolbar",
    "calendar": "calendar", "progressbar": "progressbar",
    "statusbar": "statusbar", "scrollbar": "scrollbar",
    "menubar": "menu", "splitbutton": "splitbutton",
    # AT-SPI role names
    "pushbutton": "button", "togglebutton": "button", "checkbox": "checkbox",
    "entry": "edit", "passwordtext": "edit", "label": "text",
    "heading": "heading", "paragraph": "text", "section": "group",
    "documenttext": "document", "documentweb": "document",
    "documentframe": "document", "documentemail": "document",
    "documentpresentation": "document", "documentspreadsheet": "document",
    "pagetab": "tab", "pagetablist": "tablist", "listitem": "listitem",
    "menuitem": "menuitem", "checkmenuitem": "menuitem",
    "radiomenuitem": "menuitem", "spinbutton": "spinner",
    "tablecell": "dataitem", "columnheader": "header",
    "rowheader": "header", "treetable": "tree", "frame": "window",
    "dialog": "window", "alert": "window", "panel": "pane",
    "filler": "pane", "scrollpane": "pane", "viewport": "pane",
    "image": "image", "icon": "image", "static": "text",
    "infobar": "statusbar",
    "terminal": "terminal", "combobox": "combobox", "textbox": "edit",
    "searchbox": "edit", "password": "edit",
}


def normalise_role(role: object) -> str:
    name = re.sub(r"[^a-z0-9]", "", str(role or "").lower()
                  .removeprefix("controltype.").removeprefix("controltype"))
    if not name:
        return "custom"
    return _ROLE_ALIASES.get(name, name)[:24]


def _one_line(value: object) -> str:
    """Anything a program called a name, as one printable line."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _rect(value: object) -> list[int] | None:
    """[x, y, w, h] of ints with a real size, or None.

    UI Automation happily reports empty, infinite and offscreen-sentinel
    rectangles (-32000 and friends); those elements are not on the screen
    and an AI must never be told to click one.
    """
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        x, y, w, h = (round(float(part)) for part in value)
    except (TypeError, ValueError, OverflowError):
        return None
    if w <= 0 or h <= 0 or w > 100_000 or h > 100_000:
        return None
    if abs(x) > 100_000 or abs(y) > 100_000:
        return None
    return [x, y, w, h]


def normalise_ui(raw: dict, scope: str, interactive_only: bool = False) -> dict:
    """A backend's raw tree -> a snapshot: filtered, id'd, hashed, safe.

    Dropped: anything without a real rectangle (invisible, offscreen,
    zero-size), and anything with nothing to say -- no name, no value, no
    text -- unless it is interactive, because an unnamed icon button is
    still a button an AI may need to click by id, while an unnamed pane is
    pure token waste.  Window elements themselves are the w-lines, not
    elements.  Password fields keep their name and place (an AI may need
    to click one so the *owner* can type) and lose everything else.
    """
    windows = []
    counter = 0
    for raw_window in raw.get("windows") or []:
        if not isinstance(raw_window, dict):
            continue
        rect = _rect(raw_window.get("rect"))
        title = _one_line(raw_window.get("title"))
        if rect is None and not title:
            continue
        window = {
            "id": f"w{len(windows) + 1}",
            "title": _clip(title, 120),
            "app": _clip(_one_line(raw_window.get("app")).lower(), 40),
            "rect": rect or [0, 0, 0, 0],
            "active": bool(raw_window.get("active")),
            "elements": [],
        }
        for raw_element in raw_window.get("elements") or []:
            if not isinstance(raw_element, dict):
                continue
            role = normalise_role(raw_element.get("role"))
            if role == "window":
                continue
            element_rect = _rect(raw_element.get("rect"))
            if element_rect is None:
                continue
            password = bool(raw_element.get("password"))
            name = _one_line(raw_element.get("name"))
            # The one gate.  A backend should never even read a password
            # field, but "should" is not a security property: whatever
            # arrived here is destroyed, before hashing, storing, logging
            # or answering.
            value = None if password else _one_line(raw_element.get("value")) or None
            text = None
            if not password and isinstance(raw_element.get("text"), str):
                text = raw_element["text"].strip()[:20_000] or None
            if interactive_only and role not in INTERACTIVE_ROLES:
                continue
            if not name and not value and not text \
                    and role not in INTERACTIVE_ROLES:
                continue
            counter += 1
            element = {
                "id": f"e{counter}",
                "role": role,
                "name": _clip(name, 200),
                "rect": element_rect,
                "center": [element_rect[0] + element_rect[2] // 2,
                           element_rect[1] + element_rect[3] // 2],
                "enabled": raw_element.get("enabled") is not False,
                "window": window["id"],
            }
            if password:
                element["password"] = True
                element["value"] = "[password]"
            elif value:
                element["value"] = _clip(value, 500)
            if text:
                element["text"] = text
            state = _one_line(raw_element.get("state")).lower()
            if state:
                element["state"] = state[:20]
            window["elements"].append(element)
        windows.append(window)

    if scope == "active" and len(windows) > 1:
        # Backends scope their own work (it is much cheaper); this is the
        # backstop for one that handed back everything anyway.
        active = [w for w in windows if w["active"]]
        windows = active[:1] or windows[:1]
        windows[0]["id"] = "w1"
        for index, element in enumerate(windows[0]["elements"], 1):
            element["id"] = f"e{index}"
            element["window"] = "w1"

    snapshot = {
        "source": str(raw.get("source") or "unknown"),
        "note": _one_line(raw.get("note")) or None,
        "capped": bool(raw.get("capped")),
        "scope": scope,
        "windows": windows,
        "count": sum(len(w["elements"]) for w in windows),
        "taken_at": time.time(),
    }
    # The hash covers the whole filtered snapshot, before any display
    # truncation, so "unchanged" is not a lie about the part that was cut
    # off.  Long document text is included (a changed document IS a
    # change) but only ever as a hash.  12 hex characters is plenty to
    # tell two consecutive screens apart, and cheap to send back.
    canonical = json.dumps(
        {"scope": scope, "interactive": interactive_only,
         "windows": [{k: w[k] for k in ("title", "app", "rect", "active")}
                     | {"elements": [
                         {k: e[k] for k in e if k not in ("id", "window", "center")}
                         for e in w["elements"]]}
                     for w in windows]},
        ensure_ascii=False, sort_keys=True)
    snapshot["hash"] = hashlib.sha256(canonical.encode()).hexdigest()[:12]
    return snapshot


def _quoted(text: str, limit: int) -> str:
    return '"' + _clip(text, limit).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _rect_text(rect: list[int]) -> str:
    return "[" + ",".join(str(part) for part in rect) + "]"


def ui_text(snapshot: dict, max_elements: int = UI_DEFAULT_MAX) -> str:
    """The token-cheap form: one line per window, one per element.

        # ui 9f2c41ab07d3 14 elements source=uia
        w1 "report.txt - Editor" app=code [120,90,560,420] active
          e1 text "You have unsaved changes." @400,170 [160,150,480,40]
          e2 button "Yes" @300,450 [240,430,120,40]

    ``@x,y`` is the click centre, so nothing has to be computed by the
    reader.  Names and values are clipped for display only; the hash and
    the stored snapshot keep the fuller form.
    """
    lines = [f"# ui {snapshot['hash']} {snapshot['count']} elements "
             f"source={snapshot['source']}"]
    if snapshot.get("note"):
        lines.append(f"# note: {snapshot['note']}")
    shown = 0
    for window in snapshot["windows"]:
        line = (f"{window['id']} {_quoted(window['title'], 120)}"
                + (f" app={window['app']}" if window["app"] else "")
                + f" {_rect_text(window['rect'])}"
                + (" active" if window["active"] else ""))
        lines.append(line)
        for element in window["elements"]:
            if shown >= max_elements:
                break
            shown += 1
            line = (f"  {element['id']} {element['role']} "
                    f"{_quoted(element['name'], UI_NAME_CHARS)} "
                    f"@{element['center'][0]},{element['center'][1]} "
                    f"{_rect_text(element['rect'])}")
            if element.get("state"):
                line += f" {element['state']}"
            if not element["enabled"]:
                line += " disabled"
            if element.get("value"):
                line += f" value={_quoted(element['value'], UI_VALUE_CHARS)}"
            lines.append(line)
    if snapshot["count"] > shown:
        lines.append(f"# truncated: showing {shown} of {snapshot['count']} "
                     "elements (raise max, or interactive=1)")
    if snapshot.get("capped"):
        lines.append("# note: the accessibility tree was larger than the "
                     "collection limit, so some elements were not gathered")
    if not snapshot["windows"]:
        lines.append("# no window found")
    return "\n".join(lines) + "\n"


def ui_json(snapshot: dict, max_elements: int = UI_DEFAULT_MAX) -> dict:
    """The same snapshot as JSON.  Long document text stays out, as in text."""
    shown = 0
    windows = []
    for window in snapshot["windows"]:
        elements = []
        for element in window["elements"]:
            if shown >= max_elements:
                break
            shown += 1
            elements.append({k: v for k, v in element.items()
                             if k not in ("text", "window")})
        windows.append({"id": window["id"], "title": window["title"],
                        "app": window["app"], "rect": window["rect"],
                        "active": window["active"], "elements": elements})
    payload = {"hash": snapshot["hash"], "source": snapshot["source"],
               "scope": snapshot["scope"], "count": snapshot["count"],
               "windows": windows}
    if snapshot["count"] > shown:
        payload["truncated"] = True
        payload["shown"] = shown
    if snapshot.get("capped"):
        payload["capped"] = True
    if snapshot.get("note"):
        payload["note"] = snapshot["note"]
    return payload


def element_small(element: dict) -> dict:
    """An element in the few fields a click/wait answer needs."""
    small = {"id": element["id"], "role": element["role"],
             "name": _clip(element["name"], UI_NAME_CHARS),
             "center": element["center"]}
    if not element["enabled"]:
        small["enabled"] = False
    return small


def find_elements(snapshot: dict, name: str, role: str | None = None,
                  exact: bool = False) -> list[dict]:
    """Elements called *name*: exact (case-insensitive) first, then partial.

    Exact-first matters: a dialog with "Save" and "Save as…" must not make
    "Save" ambiguous.  Partial matching is only a fallback, and several
    partial matches are still reported as several, never silently picked.
    """
    wanted = _one_line(name).casefold()
    role = normalise_role(role) if role else None
    pool = [element for window in snapshot["windows"]
            for element in window["elements"]
            if role is None or element["role"] == role]
    exact_matches = [e for e in pool if e["name"].casefold() == wanted]
    if exact_matches or exact:
        return exact_matches
    return [e for e in pool if wanted and wanted in e["name"].casefold()]


def ui_searchable(snapshot: dict):
    """(window, element|None, haystack) for /wait text.  No passwords exist
    in a snapshot, so none can be searched for, either."""
    for window in snapshot["windows"]:
        yield window, None, f"{window['title']} {window['app']}"
        for element in window["elements"]:
            yield window, element, " ".join(
                part for part in (element["name"], element.get("value"),
                                  element.get("text")) if part)


def ui_plain_text(snapshot: dict, max_chars: int) -> str:
    """What there is to read, as plain text.  Not OCR: only what the
    accessibility tree really gives, which is exactly why it is cheap and
    exact where it works, and empty where it does not."""
    blocks = []
    for window in snapshot["windows"]:
        lines = [f"# {window['title'] or '(untitled)'}"
                 + (f" ({window['app']})" if window["app"] else "")]
        seen = []
        controls = []
        for element in window["elements"]:
            if element.get("password"):
                continue        # not even a redacted line: nothing to read
            if element["role"] in ("button", "link", "tab", "menuitem",
                                   "checkbox", "radio"):
                if element["name"]:
                    controls.append(_clip(element["name"], 40))
                continue
            if element["role"] not in READABLE_ROLES and not element.get("text"):
                continue
            content = element.get("text") or element.get("value") or ""
            if element["role"] in ("text", "heading", "statusbar", "tooltip"):
                content = content or element["name"]
            elif content and element["name"] and element["name"] not in content:
                content = f"{element['name']}: {content}"
            elif not content:
                continue
            content = content.strip()
            # Accessibility trees love repeating themselves (a label and
            # its parent, a document and its first paragraph).
            if content and content not in seen:
                seen.append(content)
                lines.append(content)
        if controls:
            lines.append("controls: " + " | ".join(dict.fromkeys(controls)))
        if len(lines) == 1:
            lines.append("(no readable text in the accessibility tree)")
        blocks.append("\n".join(lines))
    text = "\n\n".join(blocks) or "(no window found)"
    if len(text) > max_chars:
        marker = "\n… [truncated]"
        text = text[:max(0, max_chars - len(marker))].rstrip() + marker
    return text + "\n"


def ui_is_rich(snapshot: dict) -> bool:
    """Is this tree enough to act on, or is it a canvas wearing a window?

    A game, a video, a canvas editor or a custom-drawn program typically
    exposes a window and a pane or two and nothing named.  A real dialog
    exposes named controls or readable text.  Deliberately a low bar: a
    small "Yes / No" box must count as rich, because sending an AI to a
    screenshot for two buttons is the waste this endpoint exists to stop.
    """
    elements = [e for w in snapshot["windows"] for e in w["elements"]]
    named = [e for e in elements if e["name"] or e.get("text")]
    interactive = [e for e in named if e["role"] in INTERACTIVE_ROLES]
    readable = sum(len(e.get("text") or "") for e in elements)
    return (len(named) >= 4 or len(interactive) >= 2 or readable >= 200
            or (len(interactive) >= 1 and len(named) >= 2))


# -- screen change detection: tile hashes, never stored pixels -------------
# The agent remembers hashes of a 16x9 grid, not the frame.  That is enough
# to answer "nothing changed" in a few bytes and to point a region
# screenshot at the part that did, and it means no picture of the owner's
# screen is kept in memory between calls, let alone on disk.


def _tile_bounds(length: int, parts: int) -> list[tuple[int, int]]:
    return [(length * i // parts, length * (i + 1) // parts)
            for i in range(parts)]


def tile_hashes(width: int, height: int, bgra: bytes,
                cols: int = SCREEN_TILE_COLS,
                rows: int = SCREEN_TILE_ROWS) -> list[bytes]:
    """One short hash per tile, row by row.  Exact pixels: a blinking caret
    or a clock's seconds hand is a change, and the answer says how small
    it was instead of pretending to know what matters."""
    tiles = []
    for y0, y1 in _tile_bounds(height, rows):
        for x0, x1 in _tile_bounds(width, cols):
            digest = hashlib.blake2b(digest_size=8)
            for y in range(y0, y1):
                start = (y * width + x0) * 4
                digest.update(bgra[start:start + (x1 - x0) * 4])
            tiles.append(digest.digest())
    return tiles


def merge_tiles(changed: set[tuple[int, int]], cols: int, rows: int):
    """Changed (col, row) tiles -> a few (c0, r0, c1, r1) rectangles.

    Horizontal runs first, then runs of the same span on neighbouring rows
    join up -- so one dialog appearing is one region, not thirty tiles.
    """
    runs = []                       # (row, c0, c1)
    for row in range(rows):
        row_cols = sorted(c for c, r in changed if r == row)
        for col in row_cols:
            if runs and runs[-1][0] == row and runs[-1][2] == col:
                runs[-1] = (row, runs[-1][1], col + 1)
            else:
                runs.append((row, col, col + 1))
    rectangles = []                 # [c0, r0, c1, r1]
    for row, c0, c1 in runs:
        for rectangle in rectangles:
            if rectangle[0] == c0 and rectangle[2] == c1 \
                    and rectangle[3] == row:
                rectangle[3] = row + 1
                break
        else:
            rectangles.append([c0, row, c1, row + 1])
    return rectangles


def compare_tiles(old: dict, new: dict) -> dict:
    """Two baselines -> the /screen/changes answer (without the baseline)."""
    if (old["width"], old["height"], old["x"], old["y"]) != \
            (new["width"], new["height"], new["x"], new["y"]):
        return {"changed": True, "percent": 100.0,
                "regions": [[new["x"], new["y"], new["width"], new["height"]]],
                "bounds": [new["x"], new["y"], new["width"], new["height"]],
                "note": "the screen size or position changed"}
    cols, rows = new["cols"], new["rows"]
    changed = {(index % cols, index // cols)
               for index, (before, after) in enumerate(
                   zip(old["tiles"], new["tiles"])) if before != after}
    if not changed:
        return {"changed": False}
    xs, ys = _tile_bounds(new["width"], cols), _tile_bounds(new["height"], rows)
    area = sum((xs[c][1] - xs[c][0]) * (ys[r][1] - ys[r][0])
               for c, r in changed)
    regions = []
    for c0, r0, c1, r1 in merge_tiles(changed, cols, rows):
        regions.append([new["x"] + xs[c0][0], new["y"] + ys[r0][0],
                        xs[c1 - 1][1] - xs[c0][0], ys[r1 - 1][1] - ys[r0][0]])
    bounds = [min(r[0] for r in regions), min(r[1] for r in regions), 0, 0]
    bounds[2] = max(r[0] + r[2] for r in regions) - bounds[0]
    bounds[3] = max(r[1] + r[3] for r in regions) - bounds[1]
    regions.sort(key=lambda r: -r[2] * r[3])
    answer = {"changed": True,
              "percent": round(100.0 * area / (new["width"] * new["height"]), 1),
              "regions": regions[:SCREEN_MAX_REGIONS], "bounds": bounds}
    if len(regions) > SCREEN_MAX_REGIONS:
        answer["regions_total"] = len(regions)
    return answer


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------
# A backend does the physical things.  Interface:
#   screen_geometry() -> (x, y, width, height)   virtual screen, pixels
#                        ((0, 0, 0, 0) when it honestly cannot be known)
#   screenshot(max_width) -> (x, y, screen_w, screen_h, image_w, image_h, png)
#   mouse_move(x, y) / mouse_click(x, y, button, count)
#   mouse_scroll(x, y, amount)   positive amount = scroll down, wheel notches
#   mouse_drag(x1, y1, x2, y2, button)
#   type_text(text) / key_press(key, modifiers) / open_target(target)
#   name, session_type, input_available, limitations, capabilities()
# Coordinates are absolute virtual-screen pixels; on Windows the origin
# can be negative when a monitor sits left of / above the primary one.
# A backend that cannot do something raises ApiError(501, why) -- it never
# reports a success that did not happen.


class BackendUnavailable(RuntimeError):
    """This machine cannot really be controlled; the message says what to do."""


class Backend:
    name = "unknown"
    session_type = "unknown"
    input_available = True
    limitations: list[str] = []
    # False where a plain screenshot is a tool's own PNG and getting pixels
    # means decoding it in pure Python (Linux): the HTTP layer then keeps
    # the fast passthrough and hashes the tiles in the background instead
    # of making the owner wait for bookkeeping.
    cheap_pixels = True

    def capabilities(self) -> list[str]:
        return ["screenshot", "mouse", "keyboard", "open"]

    def screenshot(self, max_width: int | None = None):
        """Default path for backends that produce raw pixels (Windows, fake)."""
        x, y, width, height, bgra = self.screenshot_bgra()
        image_w, image_h, png = screenshot_png(width, height, bgra, max_width)
        return (x, y, width, height, image_w, image_h, png)

    def capture_pixels(self):
        """(x, y, width, height, bgra) -- for regions, previews, tile hashes."""
        return self.screenshot_bgra()

    # -- accessibility -----------------------------------------------------
    def ui_available(self) -> bool:
        return False

    def ui_tree(self, scope: str = "active", limit: int = 600) -> dict:
        """The raw tree normalise_ui() expects, or an honest 501.

        ``limit`` bounds how much a backend gathers, not how much is
        answered: filtering drops a lot, so it is several times the
        client's ``max`` and capped at UI_COLLECT_MAX.
        """
        raise ApiError(501, "this backend cannot read accessibility "
                            "elements; use /screenshot")


class FakeBackend(Backend):
    """Records actions instead of doing them; generates a test screen.

    Used only when ``--fake`` is given explicitly, so the whole HTTP, auth
    and file layer can be tested anywhere and demoed safely.  A real
    machine with missing tools or no desktop gets a clear error instead --
    never this, silently.
    """

    name = "fake"
    session_type = "fake"
    WIDTH, HEIGHT = 800, 600

    def __init__(self):
        self.actions: list[tuple] = []
        # Tests and demos steer the fake screen through these three, and
        # nothing else: frame 0 is the original picture, 1 paints a box in
        # the lower right (so /screen/changes has something real to find),
        # 2 paints a second one top left.  ui_mode "canvas" is a window
        # with no elements worth the name, which is what /observe must
        # recognise.  fake_ui, when set, is returned as the raw tree.
        self.frame = 0
        self.ui_mode = "normal"
        self.fake_ui: dict | None = None

    def screen_geometry(self):
        return (0, 0, self.WIDTH, self.HEIGHT)

    def screenshot_bgra(self):
        w, h = self.WIDTH, self.HEIGHT
        buf = bytearray(w * h * 4)
        # Calm background, a title bar and a window, so a human looking at
        # a fake screenshot can tell at once that it is fake.
        def fill(x0, y0, x1, y1, bgra):
            row = bytes(bgra) * (x1 - x0)
            for y in range(y0, y1):
                start = (y * w + x0) * 4
                buf[start:start + len(row)] = row
        fill(0, 0, w, h, (90, 70, 40, 255))        # BGRA
        fill(0, 0, w, 32, (40, 32, 24, 255))
        fill(120, 90, 680, 510, (245, 245, 245, 255))
        fill(120, 90, 680, 130, (180, 120, 30, 255))
        fill(0, h - 40, w, h, (30, 26, 20, 255))
        if self.frame >= 1:
            fill(600, 440, 760, 540, (40, 40, 220, 255))   # a dialog, lower right
        if self.frame >= 2:
            fill(20, 50, 140, 120, (40, 200, 40, 255))     # and one top left
        self.actions.append(("screenshot",))
        return (0, 0, w, h, bytes(buf))

    def ui_available(self) -> bool:
        return True

    def ui_tree(self, scope: str = "active", limit: int = 600) -> dict:
        """A fixed, recognisable tree: a dialog in front, a browser behind.

        It is built to exercise the protocol, not to look pretty: a Yes
        button in *both* windows (so scope=all is genuinely ambiguous), a
        password field whose raw value must never survive normalise_ui(),
        a disabled button, an unnamed pane and an offscreen button that
        must be dropped, Bengali text, and a document with real content.
        """
        self.actions.append(("ui", scope))
        if self.fake_ui is not None:
            return json.loads(json.dumps(self.fake_ui))   # a copy, every time
        if self.ui_mode == "canvas":
            return {"source": "fake", "windows": [{
                "title": "Fake canvas game", "app": "fake-game",
                "rect": [0, 0, 800, 600], "active": True,
                "elements": [{"role": "pane", "name": "",
                              "rect": [0, 0, 800, 600]}]}]}
        editor = {
            "title": "report.txt - Fake Editor", "app": "fake-editor",
            "rect": [120, 90, 560, 420], "active": True,
            "elements": [
                {"role": "text", "name": "You have unsaved changes. "
                 "Save them before closing?", "rect": [160, 150, 480, 40]},
                {"role": "text", "name": "আপনার কাজ এখনো সেভ হয়নি",
                 "rect": [160, 196, 480, 24]},
                {"role": "document", "name": "report.txt",
                 "rect": [160, 230, 480, 90],
                 "text": "Monthly report\nSales were good.\n"
                         "Nothing here is a real file."},
                {"role": "edit", "name": "File name",
                 "rect": [240, 335, 300, 32], "value": "report.txt"},
                # The raw value is a trap for our own code, on purpose.
                {"role": "edit", "name": "Password", "password": True,
                 "rect": [240, 375, 300, 32],
                 "value": "fake-secret-that-must-never-appear"},
                {"role": "checkbox", "name": "Remember this choice",
                 "rect": [160, 415, 220, 24], "state": "checked"},
                {"role": "pane", "name": "", "rect": [120, 90, 560, 420]},
                {"role": "button", "name": "Hidden", "rect": [-32000, -32000, 0, 0]},
                {"role": "button", "name": "Yes", "rect": [240, 450, 120, 40]},
                {"role": "button", "name": "No", "rect": [380, 450, 120, 40]},
                {"role": "button", "name": "Cancel", "rect": [520, 450, 120, 40]},
                {"role": "button", "name": "Delete", "enabled": False,
                 "rect": [160, 450, 60, 40]},
            ],
        }
        browser = {
            "title": "Techseba - Fake Browser", "app": "fake-browser",
            "rect": [40, 40, 500, 350], "active": False,
            "elements": [
                {"role": "edit", "name": "Address", "rect": [80, 80, 400, 32],
                 "value": "https://example.invalid/"},
                {"role": "link", "name": "Documentation",
                 "rect": [80, 140, 160, 24]},
                {"role": "text", "name": "Welcome to the fake page.",
                 "rect": [80, 180, 400, 24]},
                {"role": "button", "name": "Yes", "rect": [80, 320, 100, 36]},
            ],
        }
        return {"source": "fake",
                "windows": [editor] if scope == "active" else [editor, browser]}

    def mouse_move(self, x, y):
        self.actions.append(("move", x, y))

    def mouse_click(self, x, y, button="left", count=1):
        self.actions.append(("click", x, y, button, count))

    def mouse_scroll(self, x, y, amount):
        self.actions.append(("scroll", x, y, amount))

    def mouse_drag(self, x1, y1, x2, y2, button="left"):
        self.actions.append(("drag", x1, y1, x2, y2, button))

    def type_text(self, text):
        self.actions.append(("type", text))

    def key_press(self, key, modifiers=()):
        self.actions.append(("key", key, tuple(modifiers)))

    def open_target(self, target):
        self.actions.append(("open", target))


class WindowsBackend(Backend):
    """Real Windows control through user32/gdi32, in the owner's session.

    Honest limits (by design, see DESIGN.md): it cannot see or touch the
    lock screen, the UAC secure desktop, or windows running elevated while
    the agent is not (Windows UIPI silently drops such input).  The agent
    is never run as a service or as administrator on purpose.
    """

    name = "windows"
    session_type = "windows"

    # GetSystemMetrics indexes for the virtual screen
    SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
    SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79

    SRCCOPY, CAPTUREBLT = 0x00CC0020, 0x40000000
    DIB_RGB_COLORS, BI_RGB = 0, 0

    MOUSEEVENTF = {
        "left": (0x0002, 0x0004),      # LEFTDOWN, LEFTUP
        "right": (0x0008, 0x0010),     # RIGHTDOWN, RIGHTUP
        "middle": (0x0020, 0x0040),    # MIDDLEDOWN, MIDDLEUP
    }
    MOUSEEVENTF_WHEEL = 0x0800
    WHEEL_DELTA = 120

    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("the Windows backend needs Windows")
        self.user32 = ctypes.windll.user32
        self.gdi32 = ctypes.windll.gdi32
        self.kernel32 = ctypes.windll.kernel32
        try:
            self.dwmapi = ctypes.windll.dwmapi   # for cloaked UWP windows
        except (OSError, AttributeError):
            self.dwmapi = None
        self._process_names: dict[int, str] = {}
        self._declare_signatures()
        self._become_dpi_aware()

    # -- setup -------------------------------------------------------------
    def _declare_signatures(self):
        """Explicit argtypes everywhere a handle travels.

        Without them ctypes treats values as C int and truncates 64-bit
        handles, which is the classic way this kind of code breaks.
        """
        v, i, u = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
        user32, gdi32 = self.user32, self.gdi32

        user32.GetSystemMetrics.argtypes = [i]
        user32.GetSystemMetrics.restype = i
        user32.GetDC.argtypes = [v]
        user32.GetDC.restype = v
        user32.ReleaseDC.argtypes = [v, v]
        user32.ReleaseDC.restype = i
        user32.SetCursorPos.argtypes = [i, i]
        user32.SetCursorPos.restype = i
        user32.mouse_event.argtypes = [DWORD, DWORD, DWORD, DWORD, ULONG_PTR]
        user32.mouse_event.restype = None
        user32.SendInput.argtypes = [u, ctypes.POINTER(INPUT), i]
        user32.SendInput.restype = u
        # Present on Windows 10 1607+; guarded again where used.
        if hasattr(user32, "SetProcessDpiAwarenessContext"):
            user32.SetProcessDpiAwarenessContext.argtypes = [v]
            user32.SetProcessDpiAwarenessContext.restype = i
        if hasattr(user32, "SetProcessDPIAware"):
            user32.SetProcessDPIAware.argtypes = []
            user32.SetProcessDPIAware.restype = i

        gdi32.CreateCompatibleDC.argtypes = [v]
        gdi32.CreateCompatibleDC.restype = v
        gdi32.CreateCompatibleBitmap.argtypes = [v, i, i]
        gdi32.CreateCompatibleBitmap.restype = v
        gdi32.SelectObject.argtypes = [v, v]
        gdi32.SelectObject.restype = v
        gdi32.BitBlt.argtypes = [v, i, i, i, i, v, i, i, DWORD]
        gdi32.BitBlt.restype = i
        gdi32.GetDIBits.argtypes = [v, v, u, u, v, ctypes.POINTER(BITMAPINFO), u]
        gdi32.GetDIBits.restype = i
        gdi32.DeleteObject.argtypes = [v]
        gdi32.DeleteObject.restype = i
        gdi32.DeleteDC.argtypes = [v]
        gdi32.DeleteDC.restype = i

        # Window reading (UI Automation's foreground handle, and the
        # Win32 fallback when UI Automation is unavailable).
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = v
        user32.EnumWindows.argtypes = [v, v]
        user32.EnumWindows.restype = i
        user32.EnumChildWindows.argtypes = [v, v, v]
        user32.EnumChildWindows.restype = i
        user32.IsWindowVisible.argtypes = [v]
        user32.IsWindowVisible.restype = i
        user32.IsWindowEnabled.argtypes = [v]
        user32.IsWindowEnabled.restype = i
        user32.GetWindowTextLengthW.argtypes = [v]
        user32.GetWindowTextLengthW.restype = i
        user32.GetWindowTextW.argtypes = [v, ctypes.c_wchar_p, i]
        user32.GetWindowTextW.restype = i
        user32.GetClassNameW.argtypes = [v, ctypes.c_wchar_p, i]
        user32.GetClassNameW.restype = i
        user32.GetWindowRect.argtypes = [v, ctypes.POINTER(RECT)]
        user32.GetWindowRect.restype = i
        user32.GetWindowLongW.argtypes = [v, i]
        user32.GetWindowLongW.restype = LONG
        user32.GetWindowThreadProcessId.argtypes = [v, ctypes.POINTER(DWORD)]
        user32.GetWindowThreadProcessId.restype = DWORD
        # WM_GETTEXT with a timeout, so one hung program cannot hang us.
        user32.SendMessageTimeoutW.argtypes = [
            v, u, ULONG_PTR, v, u, u, ctypes.POINTER(ULONG_PTR)]
        user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

        kernel32 = self.kernel32
        kernel32.OpenProcess.argtypes = [DWORD, i, DWORD]
        kernel32.OpenProcess.restype = v
        kernel32.CloseHandle.argtypes = [v]
        kernel32.CloseHandle.restype = i
        kernel32.QueryFullProcessImageNameW.argtypes = [
            v, DWORD, ctypes.c_wchar_p, ctypes.POINTER(DWORD)]
        kernel32.QueryFullProcessImageNameW.restype = i
        if self.dwmapi is not None:
            self.dwmapi.DwmGetWindowAttribute.argtypes = [v, DWORD, v, DWORD]
            self.dwmapi.DwmGetWindowAttribute.restype = LONG

    def _become_dpi_aware(self):
        """Ask for real pixels, so screenshot and click coordinates agree.

        Per-monitor-v2 awareness (context -4) first; the older
        SetProcessDPIAware as fallback.  This must happen before any
        window or DC is created, which is why it is in __init__.
        """
        user32 = self.user32
        try:
            if hasattr(user32, "SetProcessDpiAwarenessContext"):
                if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                    return
        except (OSError, AttributeError):
            pass
        try:
            if hasattr(user32, "SetProcessDPIAware"):
                user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass

    # -- screen ------------------------------------------------------------
    def screen_geometry(self):
        m = self.user32.GetSystemMetrics
        return (
            m(self.SM_XVIRTUALSCREEN), m(self.SM_YVIRTUALSCREEN),
            m(self.SM_CXVIRTUALSCREEN), m(self.SM_CYVIRTUALSCREEN),
        )

    def screenshot_bgra(self):
        x, y, width, height = self.screen_geometry()
        if width <= 0 or height <= 0:
            raise RuntimeError("Windows reported an empty virtual screen")
        user32, gdi32 = self.user32, self.gdi32
        screen_dc = user32.GetDC(None)
        if not screen_dc:
            raise RuntimeError("GetDC failed (is a desktop session open?)")
        mem_dc = bitmap = old = None
        try:
            mem_dc = gdi32.CreateCompatibleDC(screen_dc)
            bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
            if not mem_dc or not bitmap:
                raise RuntimeError("could not create the screenshot bitmap")
            old = gdi32.SelectObject(mem_dc, bitmap)
            # CAPTUREBLT also captures layered (transparent) windows, at
            # the cost of a possible brief flicker on some systems.
            if not gdi32.BitBlt(mem_dc, 0, 0, width, height,
                                screen_dc, x, y,
                                self.SRCCOPY | self.CAPTUREBLT):
                raise RuntimeError("BitBlt failed while capturing the screen")

            info = BITMAPINFO()
            header = info.bmiHeader
            header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            header.biWidth = width
            header.biHeight = -height     # negative = top-down rows
            header.biPlanes = 1
            header.biBitCount = 32
            header.biCompression = self.BI_RGB
            buffer = ctypes.create_string_buffer(width * height * 4)
            lines = gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer,
                                    ctypes.byref(info), self.DIB_RGB_COLORS)
            if lines != height:
                raise RuntimeError(f"GetDIBits returned {lines} of {height} rows")
            return (x, y, width, height, buffer.raw)
        finally:
            if mem_dc and old:
                gdi32.SelectObject(mem_dc, old)
            if bitmap:
                gdi32.DeleteObject(bitmap)
            if mem_dc:
                gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(None, screen_dc)

    # -- mouse -------------------------------------------------------------
    def mouse_move(self, x, y):
        self.user32.SetCursorPos(int(x), int(y))

    def _button(self, button, down):
        flags = self.MOUSEEVENTF[button][0 if down else 1]
        self.user32.mouse_event(flags, 0, 0, 0, 0)

    def mouse_click(self, x, y, button="left", count=1):
        self.mouse_move(x, y)
        time.sleep(0.02)   # let the window under the cursor notice the move
        for index in range(count):
            self._button(button, True)
            time.sleep(0.03)
            self._button(button, False)
            if index + 1 < count:
                # Well inside the system double-click time (500 ms default).
                time.sleep(0.08)

    def mouse_scroll(self, x, y, amount):
        self.mouse_move(x, y)
        time.sleep(0.02)
        # Wheel delta is signed: positive = away from the user (up).
        # The protocol says positive amount = down, hence the minus, and
        # mouse_event takes it as a DWORD, hence the mask.
        delta = (-amount * self.WHEEL_DELTA) & 0xFFFFFFFF
        self.user32.mouse_event(self.MOUSEEVENTF_WHEEL, 0, 0, delta, 0)

    def mouse_drag(self, x1, y1, x2, y2, button="left"):
        self.mouse_move(x1, y1)
        time.sleep(0.05)
        self._button(button, True)
        try:
            steps = 24
            for step in range(1, steps + 1):
                self.mouse_move(round(x1 + (x2 - x1) * step / steps),
                                round(y1 + (y2 - y1) * step / steps))
                time.sleep(0.015)   # slow enough for apps to follow the drag
            time.sleep(0.05)
        finally:
            self._button(button, False)   # never leave a button held down

    # -- keyboard ----------------------------------------------------------
    def _send(self, inputs: list[INPUT]):
        if not inputs:
            return
        array = (INPUT * len(inputs))(*inputs)
        sent = self.user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            raise RuntimeError(
                "SendInput was refused by Windows (the target window may be "
                "running as administrator, or the desktop is locked)")

    def _vk_events(self, vk: int, down: bool) -> INPUT:
        flags = 0 if down else self.KEYEVENTF_KEYUP
        if vk in EXTENDED_VKS:
            flags |= self.KEYEVENTF_EXTENDEDKEY
        return _keyboard_input(vk=vk, flags=flags)

    def type_text(self, text):
        """Type arbitrary Unicode (Bengali included) with KEYEVENTF_UNICODE.

        This does not depend on the keyboard layout at all: each UTF-16
        code unit is sent as itself.  Astral characters (emoji etc.) go as
        a surrogate pair inside one SendInput call.  Newline and tab are
        sent as the real Enter/Tab keys, because many applications ignore
        a Unicode control character but all of them understand the key.
        """
        pending: list[INPUT] = []

        def flush():
            if pending:
                self._send(pending)
                pending.clear()
                time.sleep(0.01)   # give slow applications a moment

        index = 0
        while index < len(text):
            char = text[index]
            index += 1
            if char in ("\r", "\n"):
                if char == "\r" and index < len(text) and text[index] == "\n":
                    index += 1            # CRLF is one Enter, not two
                pending.append(self._vk_events(VK_CODES["enter"], True))
                pending.append(self._vk_events(VK_CODES["enter"], False))
            elif char == "\t":
                pending.append(self._vk_events(VK_CODES["tab"], True))
                pending.append(self._vk_events(VK_CODES["tab"], False))
            elif ord(char) < 0x20 or ord(char) == 0x7F:
                continue                  # other control characters: skip
            else:
                units = utf16_code_units(char)
                for unit in units:        # key-downs first (pair together)
                    pending.append(_keyboard_input(
                        scan=unit, flags=self.KEYEVENTF_UNICODE))
                for unit in reversed(units):
                    pending.append(_keyboard_input(
                        scan=unit,
                        flags=self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP))
            if len(pending) >= 100:       # only ever split between characters
                flush()
        flush()

    def key_press(self, key, modifiers=()):
        modifier_vks = [MODIFIER_VKS[m] for m in modifiers]
        vk = VK_CODES[key]
        inputs = [self._vk_events(m, True) for m in modifier_vks]
        inputs.append(self._vk_events(vk, True))
        inputs.append(self._vk_events(vk, False))
        inputs += [self._vk_events(m, False) for m in reversed(modifier_vks)]
        self._send(inputs)

    # -- accessibility: UI Automation, then plain Win32 --------------------
    # UI Automation is part of Windows, and so is PowerShell 5.1 with the
    # .NET UIAutomationClient assembly -- so this needs no package, no pip
    # install and no compiled helper, which is the only reason it can be in
    # this project at all.  The script below is written to a temporary
    # .ps1 and run with ``-File`` (see _uia_tree for why stdin cannot be
    # trusted with it): no -EncodedCommand (which is exactly what malware
    # looks like, and antivirus is right to dislike it), a plain readable
    # file while it runs, and nothing of the script in argv.
    # The three values prepended to it are an enum and two integers this
    # code validated, never client text.
    #
    # Honest limits, said in the answer where they bite rather than hidden:
    #   * Starting PowerShell and loading UI Automation takes a few hundred
    #     milliseconds, so a /ui call is cheap in tokens, not in time.
    #     /wait polling is bounded by that, whatever "poll" says.
    #   * Chrome, Edge and Electron programs build their accessibility
    #     tree lazily and sometimes only partly; a page can expose its
    #     toolbar and little of its content.  /observe noticing a thin tree
    #     and asking for a screenshot is the answer, not a workaround
    #     that pretends otherwise.
    #   * The lock screen, the UAC desktop and elevated windows are as
    #     unreadable here as they are unclickable (UIPI), by design.
    #   * One unresponsive program can make UI Automation slow; the call
    #     times out and the Win32 fallback answers instead, saying so.
    UIA_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$script:Walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$script:Processes = @{}
$script:Visited = 0
$script:Collected = 0
$script:Capped = $false
$script:VisitedMax = [Math]::Max(2000, $Limit * 8)

function Get-Rect($Element) {
    try { $r = $Element.Current.BoundingRectangle } catch { return $null }
    if ($r.IsEmpty) { return $null }
    foreach ($part in @($r.X, $r.Y, $r.Width, $r.Height)) {
        if ([double]::IsNaN($part) -or [double]::IsInfinity($part)) { return $null }
    }
    if ($r.Width -le 0 -or $r.Height -le 0) { return $null }
    # The leading comma stops PowerShell unrolling the array on the way out.
    return ,@([int][Math]::Round($r.X), [int][Math]::Round($r.Y),
              [int][Math]::Round($r.Width), [int][Math]::Round($r.Height))
}

function Get-AppName($ProcessId) {
    if (-not $ProcessId) { return '' }
    if ($script:Processes.ContainsKey($ProcessId)) {
        return $script:Processes[$ProcessId]
    }
    $name = ''
    try {
        $name = [string](Get-Process -Id $ProcessId -ErrorAction Stop).ProcessName
    } catch { }
    $script:Processes[$ProcessId] = $name
    return $name
}

function Get-Pattern($Element, $Pattern) {
    $found = $null
    try {
        if ($Element.TryGetCurrentPattern($Pattern, [ref]$found)) { return $found }
    } catch { }
    return $null
}

function Convert-Element($Element) {
    try { $c = $Element.Current } catch { return $null }
    $rect = Get-Rect $Element
    if ($null -eq $rect) { return $null }
    $role = 'custom'
    try { $role = [string]$c.ControlType.ProgrammaticName } catch { }
    $isPassword = $false
    try { $isPassword = [bool]$c.IsPassword } catch { }
    $item = @{ role = $role; name = [string]$c.Name; rect = $rect
               enabled = [bool]$c.IsEnabled; password = $isPassword }
    # A password field is not read at all -- not its value, not its text.
    # The Python side destroys one anyway if it ever arrives, but the
    # value should not even cross this process boundary.
    if (-not $isPassword) {
        if ($role -in @('ControlType.Edit', 'ControlType.ComboBox',
                        'ControlType.Spinner')) {
            $pattern = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
            if ($null -ne $pattern) {
                try {
                    $value = [string]$pattern.Current.Value
                    if ($value) { $item['value'] = $value }
                } catch { }
            }
        }
        if ($role -in @('ControlType.Document', 'ControlType.Edit')) {
            $pattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
            if ($null -ne $pattern) {
                try {
                    $text = [string]$pattern.DocumentRange.GetText(8000)
                    if ($text) { $item['text'] = $text }
                } catch { }
            }
        }
    }
    $toggle = Get-Pattern $Element ([System.Windows.Automation.TogglePattern]::Pattern)
    if ($null -ne $toggle) {
        try {
            $state = $toggle.Current.ToggleState
            if ($state -eq [System.Windows.Automation.ToggleState]::On) {
                $item['state'] = 'checked'
            } elseif ($state -eq [System.Windows.Automation.ToggleState]::Off) {
                $item['state'] = 'unchecked'
            } else {
                $item['state'] = 'mixed'
            }
        } catch { }
    } elseif ($role -in @('ControlType.ListItem', 'ControlType.TabItem',
                          'ControlType.RadioButton', 'ControlType.TreeItem',
                          'ControlType.DataItem')) {
        $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
        if ($null -ne $selected) {
            try {
                if ($selected.Current.IsSelected) { $item['state'] = 'selected' }
            } catch { }
        }
    }
    return $item
}

function Add-Children($Element, $Depth, $List) {
    if ($Depth -gt 20) { return }
    $child = $null
    try { $child = $script:Walker.GetFirstChild($Element) } catch { return }
    while ($null -ne $child) {
        $script:Visited++
        if ($script:Visited -gt $script:VisitedMax -or
            $script:Collected -ge $Limit) {
            $script:Capped = $true
            return
        }
        $offscreen = $false
        try { $offscreen = [bool]$child.Current.IsOffscreen }
        catch { $offscreen = $true }
        if (-not $offscreen) {
            $item = Convert-Element $child
            if ($null -ne $item) {
                [void]$List.Add($item)
                $script:Collected++
            }
            Add-Children $child ($Depth + 1) $List
        }
        try { $child = $script:Walker.GetNextSibling($child) }
        catch { $child = $null }
    }
}

$foreground = $null
if ($ForegroundHwnd -ne 0) {
    try {
        $foreground = [System.Windows.Automation.AutomationElement]::FromHandle(
            [IntPtr][int64]$ForegroundHwnd)
    } catch { }
}
$targets = New-Object System.Collections.ArrayList
if ($Scope -eq 'active' -and $null -ne $foreground) {
    [void]$targets.Add(@{ Element = $foreground; Active = $true })
} else {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $children = $root.FindAll(
        [System.Windows.Automation.TreeScope]::Children,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($child in $children) {
        try { if ($child.Current.IsOffscreen) { continue } } catch { continue }
        $isActive = $false
        try {
            $handle = ([int64]$child.Current.NativeWindowHandle) -band 4294967295
            $isActive = ($ForegroundHwnd -ne 0 -and $handle -eq $ForegroundHwnd)
        } catch { }
        if ($Scope -eq 'active' -and -not $isActive) { continue }
        [void]$targets.Add(@{ Element = $child; Active = $isActive })
    }
    # The window the owner is looking at first, so truncation cuts the rest.
    $targets = @($targets | Sort-Object { -not $_.Active })
}
if (@($targets).Count -gt 25) {
    $script:Capped = $true
    $targets = @($targets)[0..24]
}

$windows = New-Object System.Collections.ArrayList
foreach ($target in @($targets)) {
    $element = $target.Element
    try { $c = $element.Current } catch { continue }
    $rect = Get-Rect $element
    if ($null -eq $rect) { continue }
    $elements = New-Object System.Collections.ArrayList
    Add-Children $element 0 $elements
    [void]$windows.Add(@{ title = [string]$c.Name
                          app = (Get-AppName $c.ProcessId)
                          rect = $rect; active = [bool]$target.Active
                          elements = $elements })
}
$json = @{ source = 'uia'; capped = [bool]$script:Capped
           windows = $windows } | ConvertTo-Json -Depth 8 -Compress
# Written as UTF-8 bytes by hand: redirected PowerShell output otherwise
# goes through the console's legacy code page, and a Bengali window title
# would arrive as question marks.
$bytes = [System.Text.Encoding]::UTF8.GetBytes([string]$json)
$stdout = [Console]::OpenStandardOutput()
$stdout.Write($bytes, 0, $bytes.Length)
$stdout.Flush()
"""

    CHROMIUM_APPS = {"chrome", "msedge", "brave", "opera", "vivaldi", "arc",
                     "code", "cursor", "slack", "discord", "teams", "notion",
                     "obsidian", "spotify", "whatsapp", "telegram"}

    def ui_available(self) -> bool:
        return True        # Win32 alone always answers something real

    def ui_tree(self, scope: str = "active", limit: int = 600) -> dict:
        try:
            tree = self._uia_tree(scope, limit)
            if not tree.get("windows"):
                raise RuntimeError("UI Automation found no window")
        except (OSError, RuntimeError, ValueError,
                subprocess.TimeoutExpired) as error:
            tree = self._win32_tree(scope, limit)
            reason = _clip(_one_line(str(error)), 120) or type(error).__name__
            tree["note"] = (f"UI Automation was unavailable ({reason}); this "
                            "is Win32 window classes only, so elements inside "
                            "a browser, Electron or custom-drawn program are "
                            "not visible here -- use /screenshot for those")
            return tree
        if any(str(w.get("app") or "").lower() in self.CHROMIUM_APPS
               for w in tree["windows"]):
            tree["note"] = ("a Chromium/Electron window is here: it may "
                            "expose only part of its page to UI Automation, "
                            "so use /screenshot if elements look missing")
        return tree

    def _powershell(self) -> str | None:
        found = shutil.which("powershell") or shutil.which("powershell.exe")
        if found:
            return found
        system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        built_in = (system / "System32" / "WindowsPowerShell" / "v1.0"
                    / "powershell.exe")
        return str(built_in) if built_in.exists() else None

    def _uia_tree(self, scope: str, limit: int) -> dict:
        exe = self._powershell()
        if not exe:
            raise RuntimeError("powershell.exe was not found")
        hwnd = int(self.user32.GetForegroundWindow() or 0) & 0xFFFFFFFF
        # Validated values only: scope is an enum this code checked, the
        # other two are integers.  No client text is ever interpolated.
        script = (f"$Scope = '{scope}'\n$Limit = {int(limit)}\n"
                  f"$ForegroundHwnd = {hwnd}\n" + self.UIA_SCRIPT)
        # A temporary .ps1 and -File, never "-Command -" on stdin.
        # Learned on the first real Windows PC (0.3.0, 2026-12-20):
        # powershell.exe reading stdin behaves like an interactive prompt,
        # one statement at a time, and multi-line blocks whose end it does
        # not detect are quietly ignored -- it exited 0, said nothing, and
        # UI Automation never ran at all.  -File parses the whole script
        # as one script, and a real error comes back on stderr with a
        # non-zero exit instead of silence.  "-ExecutionPolicy Bypass"
        # applies to this one child process only; it changes no setting
        # on the PC.  UTF-8 with BOM, because Windows PowerShell 5.1 reads
        # a BOM-less .ps1 as the legacy code page.  The file holds only
        # this fixed script plus the validated values above, and is
        # deleted as soon as the call returns.
        handle, path = tempfile.mkstemp(prefix="techseba-bridge-uia-",
                                        suffix=".ps1")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(script.replace("\n", "\r\n")
                           .encode("utf-8-sig"))
            result = subprocess.run(
                [exe, "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-File", path],
                capture_output=True, timeout=20,
                creationflags=_no_window_flags())
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        output = result.stdout.decode("utf-8-sig", errors="replace").strip()
        # ConvertTo-Json -Compress is one line; take the last JSON-looking
        # one in case a profile or a warning said something first.
        lines = [line for line in output.splitlines()
                 if line.strip().startswith("{")]
        if result.returncode != 0 or not lines:
            detail = _decode_output(result.stderr).strip().splitlines()
            if not detail and output:
                detail = output.splitlines()
            raise RuntimeError(detail[0][:200] if detail else
                               f"powershell exited {result.returncode} "
                               "with no output")
        tree = json.loads(lines[-1])
        if not isinstance(tree, dict):
            raise RuntimeError("UI Automation answered something unexpected")
        # PowerShell 5.1 JSON has a history of collapsing one-item arrays;
        # ArrayList should prevent it, and this is the belt to that braces.
        windows = tree.get("windows") or []
        tree["windows"] = [windows] if isinstance(windows, dict) else windows
        for window in tree["windows"]:
            elements = window.get("elements") or []
            window["elements"] = ([elements] if isinstance(elements, dict)
                                  else elements)
        tree["source"] = "uia"
        return tree

    # -- the Win32 fallback -------------------------------------------------
    WIN32_ROLES = {
        "button": "button", "edit": "edit", "static": "text",
        "combobox": "combobox", "listbox": "list", "syslistview32": "list",
        "systreeview32": "tree", "systabcontrol32": "tablist",
        "msctls_trackbar32": "slider", "msctls_progress32": "progressbar",
        "msctls_updown32": "spinner", "scrollbar": "scrollbar",
        "toolbarwindow32": "toolbar", "msctls_statusbar32": "statusbar",
        "sysheader32": "header", "syslink": "link", "sysdatetimepick32": "edit",
        "richedit20w": "document", "richedit50w": "document",
        "richedit20a": "document", "richedit": "document",
    }
    GWL_STYLE = -16
    ES_PASSWORD = 0x0020
    WM_GETTEXT = 0x000D
    SMTO_ABORTIFHUNG = 0x0002

    def _win32_rect(self, hwnd) -> list[int] | None:
        rect = RECT()
        if not self.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return [rect.left, rect.top, rect.right - rect.left,
                rect.bottom - rect.top]

    def _win32_caption(self, hwnd) -> str:
        length = self.user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(min(length, 2000) + 1)
        self.user32.GetWindowTextW(hwnd, buffer, len(buffer))
        return buffer.value

    def _win32_class(self, hwnd) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, buffer, len(buffer))
        return buffer.value

    def _win32_edit_text(self, hwnd) -> str:
        """An edit control's contents, with a timeout.

        GetWindowText will not give another process's edit text, and a
        plain SendMessage to a hung program hangs us with it, hence
        SendMessageTimeout.  Never called for a password field.
        """
        buffer = ctypes.create_unicode_buffer(8192)
        result = ULONG_PTR()
        answered = self.user32.SendMessageTimeoutW(
            hwnd, self.WM_GETTEXT, len(buffer),
            ctypes.cast(buffer, ctypes.c_void_p),
            self.SMTO_ABORTIFHUNG, 250, ctypes.byref(result))
        return buffer.value if answered else ""

    def _win32_app(self, hwnd) -> str:
        pid = DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        if pid.value in self._process_names:
            return self._process_names[pid.value]
        name = ""
        # PROCESS_QUERY_LIMITED_INFORMATION: the least that answers this,
        # and it works for programs we could never open properly.
        handle = self.kernel32.OpenProcess(0x1000, 0, pid.value)
        if handle:
            try:
                size = DWORD(1024)
                buffer = ctypes.create_unicode_buffer(size.value)
                if self.kernel32.QueryFullProcessImageNameW(
                        handle, 0, buffer, ctypes.byref(size)):
                    name = Path(buffer.value).stem.lower()
            finally:
                self.kernel32.CloseHandle(handle)
        self._process_names[pid.value] = name
        return name

    def _win32_cloaked(self, hwnd) -> bool:
        """A hidden UWP window that still claims to be visible."""
        if self.dwmapi is None:
            return False
        cloaked = DWORD()
        # DWMWA_CLOAKED = 14
        if self.dwmapi.DwmGetWindowAttribute(
                hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
            return bool(cloaked.value)
        return False

    def _win32_element(self, hwnd) -> dict | None:
        if not self.user32.IsWindowVisible(hwnd):
            return None
        rect = self._win32_rect(hwnd)
        if not rect or rect[2] <= 0 or rect[3] <= 0:
            return None
        class_name = self._win32_class(hwnd)
        role = self.WIN32_ROLES.get(class_name.lower(), "custom")
        style = int(self.user32.GetWindowLongW(hwnd, self.GWL_STYLE))
        password = role == "edit" and bool(style & self.ES_PASSWORD)
        if role == "button":
            kind = style & 0x000F          # BS_* type, in the low nibble
            if kind in (2, 3, 5, 6):
                role = "checkbox"
            elif kind in (4, 9):
                role = "radio"
        element = {"role": role, "name": "", "rect": rect,
                   "enabled": bool(self.user32.IsWindowEnabled(hwnd)),
                   "password": password}
        if password:
            element["name"] = "Password"
        elif role in ("edit", "document"):
            content = self._win32_edit_text(hwnd)
            if role == "document":
                element["text"] = content
            else:
                element["value"] = content
        else:
            element["name"] = self._win32_caption(hwnd)
        return element

    def _win32_tree(self, scope: str, limit: int) -> dict:
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                           ctypes.c_void_p)
        foreground = self.user32.GetForegroundWindow()
        handles: list = []
        if scope == "active":
            handles = [foreground] if foreground else []
        else:
            def collect(hwnd, _unused):
                if (self.user32.IsWindowVisible(hwnd)
                        and not self._win32_cloaked(hwnd)
                        and self._win32_caption(hwnd).strip()):
                    handles.append(hwnd)
                return len(handles) < 25
            self.user32.EnumWindows(callback_type(collect), None)
            handles.sort(key=lambda hwnd: hwnd != foreground)

        windows, collected, capped = [], 0, False
        for hwnd in handles:
            rect = self._win32_rect(hwnd)
            if not rect:
                continue
            elements: list = []

            def collect_child(child, _unused, elements=elements):
                nonlocal collected, capped
                if collected >= limit:
                    capped = True
                    return False
                element = self._win32_element(child)
                if element:
                    elements.append(element)
                    collected += 1
                return True

            self.user32.EnumChildWindows(hwnd, callback_type(collect_child),
                                         None)
            windows.append({"title": self._win32_caption(hwnd),
                            "app": self._win32_app(hwnd), "rect": rect,
                            "active": hwnd == foreground,
                            "elements": elements})
        return {"source": "win32", "capped": capped, "windows": windows}


    # -- opening things ----------------------------------------------------
    def open_target(self, target):
        """Open a URL, a path, or a plain application name like 'notepad'.

        os.startfile is ShellExecute: the default browser for URLs, the
        associated program for files, Explorer for folders.  Arguments are
        never accepted here -- running a command line is the separate,
        off-by-default /command endpoint.
        """
        if re.match(r"(?i)^https?://", target):
            os.startfile(target)  # noqa: S606 - that is the point of /open
            return
        path = Path(os.path.expandvars(target)).expanduser()
        if path.exists():
            os.startfile(str(path))
            return
        # A bare application name: resolve it the way Windows would.
        if "/" not in target and "\\" not in target:
            found = shutil.which(target) or shutil.which(target + ".exe")
            if found:
                os.startfile(found)
                return
            try:
                # App Paths entries (e.g. some browsers) are known to the
                # shell even when they are not on PATH.
                os.startfile(target)
                return
            except OSError:
                pass
        raise ApiError(404, f"could not find anything to open for {target!r}")


WAYLAND_INPUT_REASON = (
    "mouse and keyboard control is not available in a Wayland session: "
    "Wayland deliberately blocks one program from sending input to "
    "another, and the workarounds need a root daemon (ydotool/uinput), "
    "which Techseba Bridge will not install. For full control, log out, "
    "choose 'Ubuntu on Xorg' from the gear menu on the login screen, and "
    "start the agent again. Screenshots (where a tool allows them), "
    "files and opening things still work here."
)

# Our key names -> X11 keysyms, as xdotool expects them.
X_KEYSYMS = {
    "backspace": "BackSpace", "tab": "Tab", "enter": "Return",
    "return": "Return", "pause": "Pause", "capslock": "Caps_Lock",
    "esc": "Escape", "escape": "Escape", "space": "space",
    "pageup": "Prior", "pagedown": "Next", "end": "End", "home": "Home",
    "left": "Left", "up": "Up", "right": "Right", "down": "Down",
    "printscreen": "Print", "insert": "Insert", "delete": "Delete",
    "del": "Delete", "shift": "shift", "ctrl": "ctrl", "control": "ctrl",
    "alt": "alt", "win": "Super_L", "menu": "Menu", "numlock": "Num_Lock",
    "scrolllock": "Scroll_Lock",
    "semicolon": "semicolon", "equals": "equal", "comma": "comma",
    "minus": "minus", "period": "period", "slash": "slash",
    "backtick": "grave", "lbracket": "bracketleft", "backslash": "backslash",
    "rbracket": "bracketright", "quote": "apostrophe",
    ";": "semicolon", "=": "equal", ",": "comma", "-": "minus",
    ".": "period", "/": "slash", "`": "grave", "[": "bracketleft",
    "\\": "backslash", "]": "bracketright", "'": "apostrophe",
}
X_KEYSYMS.update({f"f{n}": f"F{n}" for n in range(1, 25)})
X_MODIFIERS = {
    "shift": "shift", "ctrl": "ctrl", "control": "ctrl",
    "alt": "alt", "option": "alt",
    "win": "super", "windows": "super", "super": "super",
    "cmd": "super", "meta": "super",
}


def detect_linux_session(environ) -> str | None:
    """'wayland', 'x11', or None when there is no graphical session."""
    declared = (environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if declared == "wayland":
        return "wayland"
    if declared == "x11":
        return "x11"
    if environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if environ.get("DISPLAY"):
        return "x11"
    return None


class LinuxBackend(Backend):
    """Ubuntu/Linux, through the ordinary desktop tools, no root anything.

    X11 is the full path: scrot/maim/ImageMagick ``import`` for the screen,
    xdotool for mouse and keyboard, xdg-open for opening things.

    Wayland is an honest partial path, not a pretend one.  Wayland blocks
    synthetic input between programs on purpose; the known workarounds are
    a root daemon writing to /dev/uinput (ydotool) or compositor-specific
    protocols, and installing a root input daemon is exactly the kind of
    thing this project refuses to do quietly.  So on Wayland the agent
    offers screenshots where grim (wlroots) or gnome-screenshot (GNOME,
    which may still refuse depending on the GNOME version) allow them,
    plus files, opening things and -- if the owner enabled them -- commands.
    Mouse/keyboard endpoints answer 501 with the reason and the fix
    (log in with "Ubuntu on Xorg"), /info says the same, and so does the
    console banner.

    The environment and the ``which``/``runner`` hooks are injectable so
    session detection, tool choice and every command line built here can
    be unit-tested on a machine with no desktop at all.
    """

    name = "linux"
    X11_SCREENSHOT_TOOLS = ("scrot", "maim", "import")
    WAYLAND_SCREENSHOT_TOOLS = ("grim", "gnome-screenshot")
    BUTTONS = {"left": "1", "middle": "2", "right": "3"}

    def __init__(self, session_type: str, environ=None, which=shutil.which,
                 runner=subprocess.run, popen=subprocess.Popen):
        self.session_type = session_type
        self.environ = dict(os.environ if environ is None else environ)
        self._which = which
        self._runner = runner
        self._popen = popen
        self._screen_size: tuple[int, int] | None = None
        self._atspi_cache = "unchecked"
        self.limitations: list[str] = []

        tools = (self.X11_SCREENSHOT_TOOLS if session_type == "x11"
                 else self.WAYLAND_SCREENSHOT_TOOLS)
        self.screenshot_tool = next((t for t in tools if which(t)), None)
        self.xdotool = which("xdotool") if session_type == "x11" else None
        self.xdg_open = which("xdg-open")
        self.input_available = session_type == "x11" and bool(self.xdotool)

        if session_type == "wayland":
            self.limitations.append(WAYLAND_INPUT_REASON)
            if not self.screenshot_tool:
                self.limitations.append(
                    "no Wayland screenshot tool found (grim or "
                    "gnome-screenshot), so screenshots are unavailable too: "
                    "sudo apt install grim   (wlroots)   or   "
                    "sudo apt install gnome-screenshot   (GNOME)")
        if not self.xdg_open:
            self.limitations.append(
                "xdg-open not found (sudo apt install xdg-utils), so "
                "opening URLs and files is unavailable")

    # -- what is really on offer -------------------------------------------
    def capabilities(self) -> list[str]:
        result = []
        if self.screenshot_tool:
            result.append("screenshot")
        if self.input_available:
            result += ["mouse", "keyboard"]
        if self.xdg_open:
            result.append("open")
        return result

    def _require_input(self):
        if self.session_type == "wayland":
            raise ApiError(501, WAYLAND_INPUT_REASON)
        if not self.xdotool:
            raise ApiError(501, "xdotool is not installed: "
                                "sudo apt install xdotool")

    # -- running tools ------------------------------------------------------
    def _run(self, argv: list[str], timeout: int = 15, stdin: bytes | None = None):
        try:
            result = self._runner(argv, capture_output=True, timeout=timeout,
                                  env=self.environ, input=stdin)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"{argv[0]} did not finish in {timeout} seconds")
        except OSError as error:
            raise RuntimeError(f"could not run {argv[0]}: {error}")
        if result.returncode != 0:
            detail = _decode_output(result.stderr).strip().splitlines()
            raise RuntimeError(
                f"{Path(argv[0]).name} failed ({result.returncode})"
                + (f": {detail[-1][:300]}" if detail else ""))
        return result

    def _xdotool(self, *args: str, stdin: bytes | None = None):
        self._require_input()
        return self._run([self.xdotool, *args], stdin=stdin)

    @staticmethod
    def _clamp(x: int, y: int) -> tuple[str, str]:
        # An X11 virtual screen always starts at (0, 0), and xdotool reads
        # a leading '-' as an option.  Coordinates off the top/left edge
        # land on the edge instead of erroring.
        return str(max(0, int(x))), str(max(0, int(y)))

    # -- screen -------------------------------------------------------------
    def screen_geometry(self):
        if self.session_type == "x11":
            size = self._geometry_from_tools()
            if size:
                self._screen_size = size
        if self._screen_size:
            return (0, 0, self._screen_size[0], self._screen_size[1])
        # Wayland gives no polite way to ask, and taking a screenshot just
        # to answer /info would be rude (and on GNOME may prompt).  The
        # size becomes known after the first real screenshot.
        return (0, 0, 0, 0)

    def _geometry_from_tools(self) -> tuple[int, int] | None:
        xdpyinfo = self._which("xdpyinfo")
        if xdpyinfo:
            try:
                out = _decode_output(self._run([xdpyinfo], timeout=5).stdout)
                match = re.search(r"dimensions:\s+(\d+)x(\d+)\s+pixels", out)
                if match:
                    return int(match.group(1)), int(match.group(2))
            except RuntimeError:
                pass
        xrandr = self._which("xrandr")
        if xrandr:
            try:
                out = _decode_output(self._run([xrandr, "--current"],
                                               timeout=5).stdout)
                match = re.search(r"current\s+(\d+)\s+x\s+(\d+)", out)
                if match:
                    return int(match.group(1)), int(match.group(2))
            except RuntimeError:
                pass
        return None

    def _capture_png(self) -> bytes:
        if not self.screenshot_tool:
            raise ApiError(501, "no screenshot tool is available in this "
                                f"{self.session_type} session"
                           + ("; " + self.limitations[-1]
                              if self.limitations else ""))
        tool = self.screenshot_tool
        exe = self._which(tool) or tool
        with tempfile.TemporaryDirectory(prefix="techseba-bridge-") as tmp:
            target = str(Path(tmp) / "screenshot.png")
            argv = {
                "scrot": [exe, "-z", target],          # -z: no beep
                "maim": [exe, target],
                "import": [exe, "-window", "root", target],
                "grim": [exe, target],
                "gnome-screenshot": [exe, "-f", target],
            }[tool]
            self._run(argv, timeout=20)
            try:
                data = Path(target).read_bytes()
            except OSError:
                raise RuntimeError(f"{tool} reported success but wrote no file")
        if not data:
            raise RuntimeError(f"{tool} wrote an empty screenshot")
        return data

    def screenshot(self, max_width: int | None = None):
        png = self._capture_png()
        width, height = png_size(png)
        self._screen_size = (width, height)
        if not max_width or max_width >= width:
            # Exactly the tool's own PNG: no decode, no re-encode, fast.
            return (0, 0, width, height, width, height, png)
        _, _, bgra = decode_png_bgra(png)
        image_w, image_h, small = screenshot_png(width, height, bgra, max_width)
        return (0, 0, width, height, image_w, image_h, small)

    cheap_pixels = False        # pixels mean decoding a PNG in pure Python

    def capture_pixels(self):
        png = self._capture_png()
        width, height, bgra = decode_png_bgra(png)
        self._screen_size = (width, height)
        return (0, 0, width, height, bgra)

    # -- accessibility: AT-SPI, then a window list, then honesty ----------
    # AT-SPI is the Linux accessibility bus, and it is the only way to read
    # real elements here.  It is used only if the system already has the
    # Python bindings (Ubuntu: python3-gi and gir1.2-atspi-2.0, which a
    # desktop install often does) -- still zero dependencies of our own,
    # and still nothing installed behind the owner's back.  Programs also
    # have to publish to it: GTK and Qt do, Chrome usually needs
    # --force-renderer-accessibility, and a canvas never will.
    #
    # Without AT-SPI, X11 can still list windows truthfully (wmctrl, or
    # xdotool), which is worth having -- "the Save dialog is open, there"
    # -- as long as it is labelled a window list and not dressed up as a
    # UI tree.  Wayland offers neither, and says so with a 501.
    def _atspi(self):
        if self._atspi_cache == "unchecked":
            self._atspi_cache = None
            try:
                import gi                       # the system's, if it has one
                gi.require_version("Atspi", "2.0")
                from gi.repository import Atspi
                self._atspi_cache = Atspi
            except Exception:
                pass        # no bindings, no bus, wrong version: all the same
        return self._atspi_cache

    def ui_available(self) -> bool:
        if self.session_type == "x11" and (self._which("wmctrl")
                                           or self.xdotool):
            return True
        return self._atspi() is not None

    def ui_tree(self, scope: str = "active", limit: int = 600) -> dict:
        problem = None
        atspi = self._atspi()
        if atspi is not None:
            try:
                tree = self._atspi_tree(atspi, scope, limit)
                if tree["windows"]:
                    return tree
                problem = "AT-SPI answered, but no program is publishing a window"
            except Exception as error:      # GLib errors included
                problem = f"AT-SPI failed ({type(error).__name__})"
        if self.session_type == "x11":
            tree = self._window_list_tree(scope)
            tree["note"] = (
                (problem + "; " if problem else "")
                + "window list only -- no elements inside a window. For "
                  "real elements install python3-gi and gir1.2-atspi-2.0 "
                  "and turn on accessibility; until then use /screenshot "
                  "for what is inside a window")
            return tree
        raise ApiError(
            501, "elements cannot be read in this Wayland session: "
            + (problem or "AT-SPI bindings are not installed "
                          "(python3-gi, gir1.2-atspi-2.0)")
            + ", and Wayland gives no window list either. "
              "Use /screenshot, or log in with 'Ubuntu on Xorg'.")

    def _atspi_tree(self, Atspi, scope: str, limit: int) -> dict:
        state, screen = Atspi.StateType, Atspi.CoordType.SCREEN
        counters = {"visited": 0, "collected": 0, "capped": False}

        def safely(call, default=None):
            try:
                return call()
            except Exception:
                return default

        def children(obj):
            count = safely(obj.get_child_count, 0) or 0
            for index in range(min(count, 500)):
                child = safely(lambda i=index: obj.get_child_at_index(i))
                if child is not None:
                    yield child

        def states(obj):
            return safely(obj.get_state_set)

        def has(obj, wanted) -> bool:
            state_set = states(obj)
            return bool(state_set is not None
                        and safely(lambda: state_set.contains(wanted)))

        def rect_of(obj):
            component = safely(obj.get_component_iface)
            if component is None:
                return None
            rect = safely(lambda: component.get_extents(screen))
            if rect is None:
                return None
            return [rect.x, rect.y, rect.width, rect.height]

        def text_of(obj) -> str:
            iface = safely(obj.get_text_iface)
            if iface is None:
                return ""
            count = safely(iface.get_character_count, 0) or 0
            if count <= 0:
                return ""
            return safely(lambda: iface.get_text(0, min(count, 8000)), "") or ""

        def element_of(obj) -> dict | None:
            rect = rect_of(obj)
            if not rect or rect[2] <= 0 or rect[3] <= 0:
                return None
            role_name = (safely(obj.get_role_name, "") or "").lower()
            password = "password" in role_name
            element = {
                "role": role_name, "name": safely(obj.get_name, "") or "",
                "rect": rect, "password": password,
                "enabled": has(obj, state.SENSITIVE) or has(obj, state.ENABLED),
            }
            if has(obj, state.CHECKED):
                element["state"] = "checked"
            elif has(obj, state.SELECTED):
                element["state"] = "selected"
            if not password:            # a password entry is never read
                role = normalise_role(role_name)
                if role in ("document", "terminal"):
                    element["text"] = text_of(obj)
                elif role == "edit":
                    element["value"] = text_of(obj)
                elif role in ("text", "heading") and not element["name"]:
                    element["name"] = _one_line(text_of(obj))
            return element

        def walk(obj, depth, elements):
            if depth > 20:
                return
            for child in children(obj):
                counters["visited"] += 1
                if counters["visited"] > max(2000, limit * 8) \
                        or counters["collected"] >= limit:
                    counters["capped"] = True
                    return
                if not has(child, state.SHOWING):
                    continue            # hidden subtree, and everything in it
                element = element_of(child)
                if element:
                    elements.append(element)
                    counters["collected"] += 1
                walk(child, depth + 1, elements)

        windows = []
        desktop = Atspi.get_desktop(0)
        for app in children(desktop):
            app_name = (safely(app.get_name, "") or "").lower()
            for window in children(app):
                role_name = (safely(window.get_role_name, "") or "").lower()
                if role_name not in ("frame", "dialog", "alert", "window",
                                     "file chooser", "color chooser"):
                    continue
                if not has(window, state.SHOWING):
                    continue
                rect = rect_of(window)
                if not rect:
                    continue
                windows.append({
                    "title": safely(window.get_name, "") or "",
                    "app": app_name, "rect": rect,
                    "active": has(window, state.ACTIVE),
                    "_object": window, "elements": []})
        note = None
        windows.sort(key=lambda w: not w["active"])
        if scope == "active" and windows:
            if not windows[0]["active"]:
                note = ("no window reported itself active to AT-SPI, so this "
                        "is the first showing window")
            windows = windows[:1]
        for window in windows[:25]:
            walk(window.pop("_object"), 0, window["elements"])
        for window in windows[25:]:
            window.pop("_object", None)
        return {"source": "atspi", "note": note,
                "capped": counters["capped"] or len(windows) > 25,
                "windows": windows[:25]}

    def _active_window_id(self) -> int | None:
        if not self.xdotool:
            return None
        try:
            out = _decode_output(self._run([self.xdotool, "getactivewindow"],
                                           timeout=5).stdout).strip()
            return int(out)
        except (RuntimeError, ValueError):
            return None

    def _window_list_tree(self, scope: str) -> dict:
        active = self._active_window_id()
        wmctrl = self._which("wmctrl")
        windows = []
        if wmctrl:
            # wmctrl -lxG: id desktop x y w h class host title...
            out = _decode_output(self._run([wmctrl, "-lxG"], timeout=5).stdout)
            for line in out.splitlines():
                parts = line.split(None, 8)
                if len(parts) < 8:
                    continue
                try:
                    window_id, desktop = int(parts[0], 16), int(parts[1])
                    rect = [int(parts[2]), int(parts[3]),
                            int(parts[4]), int(parts[5])]
                except ValueError:
                    continue
                if desktop < 0 and window_id != active:
                    continue        # panels and the desktop itself
                windows.append({
                    "title": parts[8] if len(parts) > 8 else "",
                    "app": parts[6].rsplit(".", 1)[-1].lower(),
                    "rect": rect, "active": window_id == active,
                    "elements": []})
        elif self.xdotool:
            try:
                out = _decode_output(self._run(
                    [self.xdotool, "search", "--onlyvisible", "--name", "."],
                    timeout=10).stdout)
            except RuntimeError:
                out = ""        # xdotool exits 1 for "no window matched"
            for raw in out.split()[:25]:
                if not raw.isdigit():
                    continue
                try:
                    title = _decode_output(self._run(
                        [self.xdotool, "getwindowname", raw],
                        timeout=5).stdout).strip()
                    geometry = _decode_output(self._run(
                        [self.xdotool, "getwindowgeometry", "--shell", raw],
                        timeout=5).stdout)
                    app = _decode_output(self._run(
                        [self.xdotool, "getwindowclassname", raw],
                        timeout=5).stdout).strip().lower()
                except RuntimeError:
                    continue        # a window that closed while we looked
                values = dict(re.findall(r"^(\w+)=(-?\d+)$", geometry,
                                         flags=re.MULTILINE))
                if not title or not {"X", "Y", "WIDTH", "HEIGHT"} <= set(values):
                    continue
                windows.append({
                    "title": title, "app": app,
                    "rect": [int(values["X"]), int(values["Y"]),
                             int(values["WIDTH"]), int(values["HEIGHT"])],
                    "active": int(raw) == active, "elements": []})
        else:
            raise ApiError(501, "neither AT-SPI, wmctrl nor xdotool is "
                                "available, so even the window list cannot "
                                "be read; use /screenshot")
        windows.sort(key=lambda w: not w["active"])
        if scope == "active" and windows:
            windows = windows[:1]
        return {"source": "window-list", "windows": windows[:25]}


    # -- mouse --------------------------------------------------------------
    def mouse_move(self, x, y):
        self._xdotool("mousemove", "--sync", *self._clamp(x, y))

    def mouse_click(self, x, y, button="left", count=1):
        self._xdotool("mousemove", "--sync", *self._clamp(x, y),
                      "click", "--repeat", str(count), "--delay", "80",
                      self.BUTTONS[button])

    def mouse_scroll(self, x, y, amount):
        # X11 wheel: button 4 is up, button 5 is down, once per notch.
        self._xdotool("mousemove", "--sync", *self._clamp(x, y),
                      "click", "--repeat", str(abs(amount)), "--delay", "30",
                      "5" if amount > 0 else "4")

    def mouse_drag(self, x1, y1, x2, y2, button="left"):
        self._require_input()
        args = ["mousemove", "--sync", *self._clamp(x1, y1),
                "mousedown", self.BUTTONS[button], "sleep", "0.05"]
        steps = 20
        for step in range(1, steps + 1):
            args += ["mousemove",
                     *self._clamp(round(x1 + (x2 - x1) * step / steps),
                                  round(y1 + (y2 - y1) * step / steps)),
                     "sleep", "0.015"]
        args += ["sleep", "0.05", "mouseup", self.BUTTONS[button]]
        try:
            self._xdotool(*args)
        except Exception:
            # Never leave the owner's mouse button held down.
            try:
                self._run([self.xdotool, "mouseup", self.BUTTONS[button]],
                          timeout=5)
            except Exception:
                pass
            raise

    # -- keyboard -----------------------------------------------------------
    def type_text(self, text):
        self._require_input()
        # The text goes through stdin, never argv: argv is visible to every
        # local user in `ps`, and typed text may be private.  xdotool types
        # Unicode (Bengali included) by remapping keys as needed, so this
        # does not depend on the owner's keyboard layout.  A small delay
        # keeps slow applications from dropping characters.
        self._xdotool("type", "--clearmodifiers", "--delay", "12",
                      "--file", "-", stdin=text.encode("utf-8"))

    def key_press(self, key, modifiers=()):
        self._require_input()
        keysym = X_KEYSYMS.get(key, key)     # letters and digits are themselves
        combo = "+".join([X_MODIFIERS[m] for m in modifiers] + [keysym])
        self._xdotool("key", "--clearmodifiers", combo)

    # -- opening things -----------------------------------------------------
    def open_target(self, target):
        if re.match(r"(?i)^https?://", target):
            self._launch_xdg_open(target)
            return
        path = Path(os.path.expandvars(target)).expanduser()
        if path.exists():
            self._launch_xdg_open(str(path))
            return
        if "/" not in target:
            found = self._which(target)
            if found:
                self._detach([found])
                return
        raise ApiError(404, f"could not find anything to open for {target!r}")

    def _launch_xdg_open(self, target: str):
        if not self.xdg_open:
            raise ApiError(501, "xdg-open is not installed: "
                                "sudo apt install xdg-utils")
        self._detach([self.xdg_open, target])

    def _detach(self, argv: list[str]):
        # A browser or editor must outlive this request (and xdg-open can
        # block until the application closes), so it is started in its own
        # session and not waited for.
        self._popen(argv, env=self.environ, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True)


def _linux_backend(environ, which, runner=subprocess.run,
                   popen=subprocess.Popen) -> LinuxBackend:
    session = detect_linux_session(environ)
    if session is None:
        raise BackendUnavailable(
            "No graphical desktop session was found (no DISPLAY, no "
            "WAYLAND_DISPLAY, no XDG_SESSION_TYPE).\n"
            "Techseba Bridge controls the desktop you are logged into, so "
            "run it from a terminal inside that desktop -- not over plain "
            "SSH, not as a system service.\n"
            "(For testing without a desktop, explicitly: --fake)")
    backend = LinuxBackend(session, environ=environ, which=which,
                           runner=runner, popen=popen)
    if session == "x11":
        # X11 can do everything, but only with its tools.  Missing tools
        # are a clear, fixable error -- never a silent fake desktop.
        missing = []
        if not backend.xdotool:
            missing.append("xdotool (mouse and keyboard)")
        if not backend.screenshot_tool:
            missing.append("scrot, maim or ImageMagick 'import' (screenshots)")
        if not backend.xdg_open:
            missing.append("xdg-open (opening URLs and files)")
        if missing:
            packages = []
            if not backend.xdotool:
                packages.append("xdotool")
            if not backend.screenshot_tool:
                packages.append("scrot")
            if not backend.xdg_open:
                packages.append("xdg-utils")
            raise BackendUnavailable(
                "This is an X11 session, which Techseba Bridge can control "
                "fully -- but these tools are missing:\n  - "
                + "\n  - ".join(missing)
                + "\nInstall them and run the agent again:\n"
                + f"  sudo apt install {' '.join(packages)} x11-utils\n"
                + "(x11-utils is optional; it only makes the screen size "
                  "known before the first screenshot.)")
    # Wayland starts on purpose, reduced and saying so: files and opening
    # things are still real, and the banner explains the Xorg fix.  What it
    # never does is claim input works.
    return backend


def make_backend(fake: bool = False, platform_name: str | None = None,
                 environ=None, which=shutil.which, runner=subprocess.run,
                 popen=subprocess.Popen):
    """Windows / Linux X11 / Linux Wayland / explicit fake.  Nothing silent."""
    if fake:
        return FakeBackend()
    platform_name = platform_name or sys.platform
    if platform_name == "win32":
        return WindowsBackend()
    if platform_name.startswith("linux"):
        return _linux_backend(os.environ if environ is None else environ,
                              which, runner=runner, popen=popen)
    raise BackendUnavailable(
        f"Techseba Bridge has no {platform_name} backend yet (Windows and "
        "Linux are supported; macOS is a later step).\n"
        "(For testing the protocol itself, explicitly: --fake)")


# --------------------------------------------------------------------------
# Agent state: config, token hash, pairing, audit log
# --------------------------------------------------------------------------


class Agent:
    def __init__(self, state_dir: Path, backend, allow_commands: bool = False,
                 quiet: bool = False, plain_console: bool = False):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.backend = backend
        self.quiet = quiet
        # English/ASCII screen only (legacy Windows console); see
        # console_text().  Files and the HTTP API are unaffected.
        self.plain_console = plain_console
        self._lock = threading.Lock()

        self.config = self._read_json(self.state_dir / "config.json")
        # The owner's four switches.  Screen/input/files: on unless
        # config.json holds an explicit false, so every install that
        # predates the switches behaves exactly as it did.  Commands need
        # the owner's explicit yes: in config.json, or the
        # --allow-commands flag for this one run (which is not persisted).
        # This dict is the live truth; the desktop app's switches change
        # it (and config.json) through local control, and a switch the
        # owner flips there wins over the flag this run was started with.
        self._permissions = {
            name: self.config.get(key) is not False
            for name, key in PERMISSION_CONFIG_KEYS.items()
            if name != "commands"
        }
        self._permissions["commands"] = bool(
            allow_commands or self.config.get("allow_commands") is True)
        self._state = self._read_json(self.state_dir / "state.json")

        # Where this run is listening, set by main() once the bind has
        # really succeeded (record_runtime); None for an agent that was
        # only constructed, which status then says plainly.
        self.host: str | None = None
        self.port: int | None = None
        self.started_at: str | None = None
        # main() puts server.shutdown here.  Without it, a local
        # "shutdown" request is answered with an error instead of
        # pretending -- and tests can put a recorder here, safely.
        self.shutdown_callback = None
        self._control_lock = threading.RLock()
        self._control_stop = threading.Event()
        self._control_thread: threading.Thread | None = None
        self._control_error_seen: str | None = None

        self._perception_lock = threading.Lock()
        self._ui_snapshot: dict | None = None
        self._baseline: dict | None = None
        self._baseline_generation = 0
        self._baseline_thread: threading.Thread | None = None

        self._pairing_code: str | None = None
        self._pairing_expires = 0.0
        self._pairing_attempts = 0

    # -- files on disk -----------------------------------------------------
    @staticmethod
    def _read_json(path: Path) -> dict:
        # utf-8-sig, not utf-8 (0.4.2, the first real Windows PC): Windows
        # PowerShell 5.1's Set-Content -Encoding UTF8 writes a BOM, and
        # json.loads on a BOM raises "Unexpected UTF-8 BOM" -- so the
        # installer's own config.json was silently ignored at startup
        # (the owner's chosen commands/name/port lost) and every switch
        # then failed with "config.json is not valid JSON".  utf-8-sig
        # reads a BOM file and a plain one exactly alike; writing stays
        # plain utf-8, so the first save heals an old file.
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_state(self):
        path = self.state_dir / "state.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._state, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)   # atomic: a crash never leaves half a token

    def _update_config(self, changes: dict) -> dict:
        """Apply *changes* to config.json and to the live config.

        A value of None removes the key.  The file is re-read first, so a
        key somebody else put there since this run started (the desktop
        app, the owner in a text editor) is kept, not overwritten from
        memory; only the named keys move.  A config.json that exists but
        is not a JSON object is refused rather than replaced -- quietly
        discarding the owner's file to save one switch would be worse
        than an error they can read.  The write is atomic, and the live
        config only changes once the file really holds it.
        """
        path = self.state_dir / "config.json"
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            config = {}
        except (OSError, UnicodeDecodeError) as error:
            raise ControlError(f"config.json could not be read: {error}")
        else:
            try:
                config = json.loads(raw) if raw.strip() else {}
            except ValueError:
                raise ControlError(
                    "config.json is not valid JSON, so it was left exactly "
                    "as it is; fix or remove that file, then try again")
            if not isinstance(config, dict):
                raise ControlError(
                    "config.json does not hold a JSON object, so it was "
                    "left exactly as it is; fix or remove that file, then "
                    "try again")
        for key, value in changes.items():
            if value is None:
                config.pop(key, None)
            else:
                config[key] = value
        try:
            write_json_atomic(path, config, private=True)
        except OSError as error:
            raise ControlError(f"config.json could not be written: {error}")
        self.config = config
        return config

    @property
    def audit_path(self) -> Path:
        return self.state_dir / "audit.jsonl"

    @property
    def paused(self) -> bool:
        return (self.state_dir / "PAUSED").exists()

    @property
    def paired(self) -> bool:
        return bool(self._state.get("token_sha256"))

    @property
    def commands_enabled(self) -> bool:
        """The commands switch, under the name it has always had."""
        return self._permissions["commands"]

    @commands_enabled.setter
    def commands_enabled(self, enabled: bool):
        self._permissions["commands"] = bool(enabled)

    def permissions(self) -> dict:
        """{"screen": bool, "input": bool, "files": bool, "commands": bool}"""
        return {name: bool(self._permissions[name])
                for name in PERMISSION_CONFIG_KEYS}

    def permission_enabled(self, name: str) -> bool:
        return bool(self._permissions[name])

    def require_permission(self, *names: str):
        """403, naming the switch, unless the owner has it on.

        The answer also carries ``"permission": name`` so a client can
        tell "the owner turned this off" from any other 403 without
        reading English.  Commands keep their older wording as far as
        possible -- they are off by default, so "turned off" would
        often be a small lie.

        Several names are checked in the order given, and the first one
        that is off is the one named -- so a caller that needs to look
        and then touch passes ``("screen", "input")`` and, with both
        off, is told about the screen.
        """
        for name in names:
            if self._permissions[name]:
                continue
            if name == "commands":
                raise ApiError(
                    403, "commands are off; the owner can enable them in "
                         'Techseba Bridge, or in config.json '
                         '("allow_commands": true)',
                    permission="commands")
            raise ApiError(
                403, f"the owner has turned off {PERMISSION_LABELS[name]} "
                     "in Techseba Bridge",
                permission=name)

    @property
    def assistant_name(self) -> str | None:
        """The owner's name for their assistant, if the installer set one.

        ``assistant_name`` in config.json; absent means every message says
        "your AI assistant" / "আপনার AI সহকারী" -- no name is built in.
        """
        return clean_display_name(self.config.get("assistant_name"))

    def audit(self, action: str, peer: str, outcome: str = "ok", **detail):
        """One JSON line per action, on the owner's own PC.

        Callers must never pass typed text, tokens or pairing codes here;
        /keyboard/type passes a character count only.
        """
        entry = {"time": now_iso(), "peer": peer, "action": action,
                 "outcome": outcome, **detail}
        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            with open(self.audit_path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        self.say(f"[{datetime.now().strftime('%H:%M:%S')}] {action} "
                 f"from {peer} -> {outcome}")

    def say(self, message: str):
        # Screen messages are written in English; in plain mode the
        # dynamic parts (a Bengali folder name in an error, say) are also
        # kept ASCII, while the audit log file keeps the real text.
        if not self.quiet:
            print(console_text(message, self.plain_console), flush=True)

    def recent_log(self, lines: int) -> list[dict]:
        try:
            raw = self.audit_path.read_text(encoding="utf-8-sig").splitlines()
        except OSError:
            return []
        entries = []
        for line in raw[-lines:]:
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
        return entries

    # -- pairing and auth --------------------------------------------------
    def open_pairing(self) -> str:
        code = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(8))
        with self._lock:
            self._pairing_code = f"{code[:4]}-{code[4:]}"
            self._pairing_expires = time.time() + PAIRING_TTL_SECONDS
            self._pairing_attempts = 0
            return self._pairing_code

    def close_pairing(self) -> None:
        """The code, if there was one, stops working now."""
        with self._lock:
            self._pairing_code = None
            self._pairing_expires = 0.0
            self._pairing_attempts = 0

    def revoke_client(self) -> bool:
        """Forget the paired client; True if there was one.

        The token hash leaves state.json, so the old token is refused
        from the next request on and stays refused after a restart, and
        any pairing code still open dies with it -- "disconnect" in the
        app must not leave a live code behind.  The remembered screen
        snapshot and tile baseline go too: they were the old client's
        view of the owner's screen.
        """
        with self._lock:
            was_paired = bool(self._state.get("token_sha256"))
            self._state = {}
            self._write_state()
            self._pairing_code = None
            self._pairing_expires = 0.0
            self._pairing_attempts = 0
        with self._perception_lock:
            self._ui_snapshot = None
            self._baseline = None
            self._baseline_generation += 1
        return was_paired

    @property
    def pairing_open(self) -> bool:
        return (self._pairing_code is not None
                and time.time() < self._pairing_expires
                and self._pairing_attempts < PAIRING_MAX_ATTEMPTS)

    @property
    def pairing_code(self) -> str | None:
        return self._pairing_code if self.pairing_open else None

    def pair(self, code: object, client_name: object, peer: str) -> str:
        """Exchange the one-time code for a token; returns the token once."""
        with self._lock:
            if not self.pairing_open:
                raise ApiError(403, "pairing is not open; ask the owner to "
                                    "open pairing in Techseba Bridge, or to "
                                    "start the agent with --pair")
            supplied = re.sub(r"[\s-]", "", str(code or "")).upper()
            expected = (self._pairing_code or "").replace("-", "")
            if not hmac.compare_digest(supplied, expected):
                self._pairing_attempts += 1
                left = PAIRING_MAX_ATTEMPTS - self._pairing_attempts
                if left <= 0:
                    self._pairing_code = None
                    raise ApiError(429, "too many wrong pairing codes; "
                                        "pairing is now closed")
                raise ApiError(401, f"wrong pairing code ({left} attempts left)")
            # One-time: the code dies the moment it works.
            self._pairing_code = None
            token = secrets.token_hex(32)          # 256 bits, 64 hex chars
            self._state = {
                "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                "client_name": str(client_name or "client")[:100],
                "paired_at": now_iso(),
            }
            self._write_state()   # replaces any old token: old client revoked
            return token

    def check_token(self, header: str | None) -> bool:
        stored = self._state.get("token_sha256")
        if not stored or not header or not header.startswith("Bearer "):
            return False
        presented = header[len("Bearer "):].strip()
        if not presented:
            return False
        digest = hashlib.sha256(presented.encode()).hexdigest()
        return hmac.compare_digest(digest, stored)

    # -- reading the screen cheaply ----------------------------------------
    # Two things are remembered between calls, both in memory only: the
    # last UI snapshot (so "e12" means something, for two minutes) and
    # the last frame's tile hashes (never the frame).  Restarting the
    # agent forgets both, which is the right behaviour for a program the
    # owner stops by closing a window.

    def ui_snapshot(self, scope: str = "active",
                    interactive_only: bool = False,
                    max_elements: int = UI_DEFAULT_MAX) -> dict:
        limit = min(UI_COLLECT_MAX, max(300, max_elements * 3))
        snapshot = normalise_ui(self.backend.ui_tree(scope, limit), scope,
                                interactive_only)
        with self._perception_lock:
            self._ui_snapshot = snapshot
        return snapshot

    def resolve_element(self, body: dict) -> tuple[dict, dict]:
        """{"id": "e12"} or {"name": "Yes", ...} -> (snapshot, element).

        An id only ever means the last snapshot, and only while it is
        fresh: clicking where a button was five minutes ago is how an
        assistant clicks the wrong thing confidently.  A name is looked
        up in a fresh tree, and several matches are a 409 with the
        candidates -- their ids work, because that fresh tree is now the
        stored snapshot -- never a silent guess.
        """
        element_id = body.get("id")
        name = body.get("name")
        if element_id is not None and name is not None:
            raise ApiError(400, "give either id or name, not both")
        if element_id is not None:
            if not isinstance(element_id, str) \
                    or not re.fullmatch(r"e\d{1,6}", element_id):
                raise ApiError(400, "id must look like 'e12', from a /ui answer")
            with self._perception_lock:
                snapshot = self._ui_snapshot
            if snapshot is None:
                raise ApiError(409, "there is no UI snapshot yet, so "
                                    f"{element_id} means nothing; GET /ui first")
            age = time.time() - snapshot["taken_at"]
            if age > UI_SNAPSHOT_TTL:
                raise ApiError(409, f"the UI snapshot is {int(age)} seconds "
                                    "old and its ids may have moved; "
                                    "GET /ui again")
            wanted_hash = body.get("hash")
            if wanted_hash is not None and wanted_hash != snapshot["hash"]:
                raise ApiError(409, "that hash is not the stored snapshot's; "
                                    "GET /ui again and use its ids")
            for window in snapshot["windows"]:
                for element in window["elements"]:
                    if element["id"] == element_id:
                        return snapshot, element
            raise ApiError(404, f"no element {element_id} in the last "
                                "UI snapshot; GET /ui again")
        if not isinstance(name, str) or not name.strip():
            raise ApiError(400, "give id (from a /ui answer) or name")
        if len(name) > 200:
            raise ApiError(400, "name is too long")
        role = body.get("role")
        if role is not None and not isinstance(role, str):
            raise ApiError(400, "role must be a string")
        scope = _scope(body.get("scope"), "active")
        snapshot = self.ui_snapshot(scope)
        matches = find_elements(snapshot, name, role,
                                exact=body.get("exact") is True)
        if not matches:
            raise ApiError(404, f"no element called {_clip(_one_line(name), 60)!r}"
                                + (f" with role {role!r}" if role else "")
                                + f" in the {scope} window(s); GET /ui to see "
                                  "what is there")
        if len(matches) > 1:
            titles = {w["id"]: w["title"] for w in snapshot["windows"]}
            raise ApiError(
                409, f"{len(matches)} elements match "
                     f"{_clip(_one_line(name), 60)!r}; click one by id",
                hash=snapshot["hash"],
                candidates=[element_small(e)
                            | {"window": _clip(titles.get(e["window"], ""), 60)}
                            for e in matches[:10]])
        return snapshot, matches[0]

    def click_element(self, element: dict, button: str = "left",
                      count: int = 1) -> dict:
        if not element["enabled"]:
            raise ApiError(409, f"{element['role']} "
                                f"{_clip(element['name'], 60)!r} is disabled")
        x, y = element["center"]
        self.backend.mouse_click(x, y, button, count)
        return element_small(element)

    # -- tile hashes ---------------------------------------------------------
    @staticmethod
    def _baseline_of(x, y, width, height, bgra) -> dict:
        return {"x": x, "y": y, "width": width, "height": height,
                "cols": SCREEN_TILE_COLS, "rows": SCREEN_TILE_ROWS,
                "tiles": tile_hashes(width, height, bgra),
                "taken_at": time.time()}

    def remember_frame(self, x, y, width, height, bgra) -> None:
        """A screenshot the client has seen is the new baseline."""
        baseline = self._baseline_of(x, y, width, height, bgra)
        with self._perception_lock:
            self._baseline_generation += 1
            self._baseline = baseline

    def remember_png_later(self, png: bytes, x: int, y: int) -> None:
        """Baseline a Linux passthrough screenshot without delaying it.

        The PNG goes to the client at once; decoding it in pure Python
        just to hash tiles happens in a thread, and /screen/changes waits
        for that thread rather than comparing against something older.  A
        generation number stops a slow thread from overwriting a newer
        frame's baseline with its own.
        """
        with self._perception_lock:
            self._baseline_generation += 1
            generation = self._baseline_generation

        def decode_and_remember():
            try:
                width, height, bgra = decode_png_bgra(png)
            except Exception:
                return          # no baseline is an honest, handled state
            baseline = self._baseline_of(x, y, width, height, bgra)
            with self._perception_lock:
                if self._baseline_generation == generation:
                    self._baseline = baseline

        thread = threading.Thread(target=decode_and_remember, daemon=True,
                                  name="techseba-bridge-baseline")
        with self._perception_lock:
            self._baseline_thread = thread
        thread.start()

    def screen_changes(self) -> dict:
        """What moved since the last frame this agent saw, in a few bytes.

        The frame just captured always becomes the new baseline, so a
        second call after a change answers "unchanged" instead of
        reporting the same dialog for ever.
        """
        with self._perception_lock:
            thread = self._baseline_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=30)
        x, y, width, height, bgra = self.backend.capture_pixels()
        current = self._baseline_of(x, y, width, height, bgra)
        with self._perception_lock:
            previous = self._baseline
            self._baseline_generation += 1
            self._baseline = current
        if previous is None:
            return {"changed": False, "baseline_set": True,
                    "note": "no earlier frame to compare with; this frame "
                            "is the baseline now, so the next call can say "
                            "what changed"}
        return compare_tiles(previous, current)

    # -- waiting, here instead of in the client's token budget ---------------
    def _wait_once(self, condition: dict) -> dict | None:
        kind = condition["kind"]
        if kind == "changed":
            changes = self.screen_changes()
            return {"changes": changes} if changes["changed"] else None
        snapshot = self.ui_snapshot(condition["scope"])
        if kind == "window":
            wanted = condition["value"].casefold()
            for window in snapshot["windows"]:
                if wanted in f"{window['title']} {window['app']}".casefold():
                    return {"window": {k: window[k] for k in
                                       ("id", "title", "app", "rect")},
                            "hash": snapshot["hash"]}
            return None
        if kind == "element":
            matches = find_elements(snapshot, condition["value"],
                                    condition.get("role"))
            if not matches:
                return None
            answer = {"element": element_small(matches[0]),
                      "hash": snapshot["hash"]}
            if len(matches) > 1:
                answer["matches"] = len(matches)
            return answer
        wanted = condition["value"].casefold()          # text
        for window, element, haystack in ui_searchable(snapshot):
            if wanted in haystack.casefold():
                if element is not None:
                    return {"element": element_small(element),
                            "hash": snapshot["hash"]}
                return {"window": {k: window[k] for k in
                                   ("id", "title", "app", "rect")},
                        "hash": snapshot["hash"]}
        return None

    def wait_for(self, condition: dict, timeout: float,
                 poll: float) -> dict:
        """Wait on the owner's PC, where looking is free.

        Not finding it is an answer, not an error: the client asked a
        question about the screen and the screen said no.  PAUSED, on the
        other hand, stops a wait in progress at once -- the owner reaching
        for the off switch should not have to wait out somebody's timeout.
        """
        started = time.monotonic()
        deadline = started + timeout
        while True:
            if self.paused:
                raise ApiError(403, "the owner has paused Techseba Bridge")
            # The screen switch, likewise: turning it off mid-wait stops
            # the looking at once, not at somebody's timeout.
            self.require_permission("screen")
            checked_at = time.monotonic()
            found = self._wait_once(condition)
            waited = round((time.monotonic() - started) * 1000)
            if found is not None:
                return {"found": True, "waited_ms": waited, **found}
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {"found": False, "waited_ms": waited,
                        "timeout": timeout}
            # Poll is the gap between looks, and a UI Automation look can
            # itself take longer than the gap asked for.
            time.sleep(max(0.0, min(remaining,
                                    poll - (time.monotonic() - checked_at))))


    # -- what this machine is ----------------------------------------------
    def info(self) -> dict:
        x, y, width, height = self.backend.screen_geometry()
        # Capabilities are what this machine can really do right now --
        # on Wayland, mouse/keyboard are absent and limitations says why.
        capabilities = list(self.backend.capabilities())
        # The owner's switches (0.4.0) are part of "really can do": a
        # capability the owner turned off is not advertised, and the
        # permissions object beside this list says which switch did it.
        # With every switch at its default this list is exactly what it
        # was before the switches existed.
        if not self._permissions["screen"]:
            capabilities = [c for c in capabilities if c != "screenshot"]
        if not self._permissions["input"]:
            capabilities = [c for c in capabilities
                            if c not in ("mouse", "keyboard", "open")]
        # The 0.3.0 reading endpoints, only where they are real: no "ui"
        # on a Wayland session without AT-SPI, no "actions" where input
        # itself is unavailable.  /observe is offered wherever there is
        # anything to observe with, because "you need a screenshot" is
        # one of its honest answers.
        ui_available = self.backend.ui_available()
        can_read_ui = ui_available and self._permissions["screen"]
        if can_read_ui:
            capabilities += ["ui", "text"]
        if can_read_ui or "screenshot" in capabilities:
            capabilities += ["observe", "wait"]
        if "screenshot" in capabilities:
            capabilities.append("screen-changes")
        if self.backend.input_available and (self._permissions["input"]
                                             or self._permissions["screen"]):
            # A batch with input off can still wait and sleep; with the
            # screen off it can still click and type.  With both off,
            # sleep alone is not a capability worth advertising.
            capabilities.append("actions")
            # Clicking an element by name or id looks before it touches,
            # so it needs both switches: can_read_ui already carries the
            # screen one.  A click at plain x/y stays input alone.
            if can_read_ui and self._permissions["input"]:
                capabilities.append("ui-click")
        if self._permissions["files"]:
            capabilities.append("files")
        if self.commands_enabled:
            capabilities.append("command")
        known = width > 0 and height > 0
        return {
            "name": NAME,
            "version": VERSION,
            "hostname": socket.gethostname(),
            # The name the owner typed in the setup form, if any.
            "device_name": self.config.get("device_name") or socket.gethostname(),
            "owner_username": self.config.get("owner_username"),
            "os": platform.platform(),
            "system": platform.system(),
            "user": getpass.getuser(),
            # null, not a made-up number, when the session will not say
            # (Wayland before the first screenshot).
            "screen": ({"x": x, "y": y, "width": width, "height": height}
                       if known else None),
            "screen_width": width if known else None,
            "screen_height": height if known else None,
            "capabilities": capabilities,
            # Additive in 0.4.0; commands_enabled stays, as it always was.
            "permissions": self.permissions(),
            "commands_enabled": self.commands_enabled,
            "paused": self.paused,
            "backend": self.backend.name,
            "session_type": self.backend.session_type,
            "input_available": self.backend.input_available,
            "limitations": list(self.backend.limitations),
            "client_name": self._state.get("client_name"),
        }

    # -- local control: the desktop app, through the state directory -------
    # The app atomically writes state_dir/control-request.json
    # ({"id": str, "action": str, "args": {...}}); a watcher thread here
    # claims it, does the one thing it asks, and atomically writes
    # state_dir/control-result.json ({"id", "ok", "error", "data"}),
    # 0600 where the system supports it, because a result can carry a
    # pairing code.  No new port, no new listener: the file endpoints
    # refuse the state directory, so the paired client cannot reach any
    # of this -- only a program already running as the owner can.
    # process_control_request() is the whole of it without the thread,
    # which is how the tests drive it.

    def control_status(self) -> dict:
        """What the desktop app shows.  No token, no code, ever."""
        return {
            "version": VERSION,
            "pid": os.getpid(),
            "host": self.host,
            "port": self.port,
            "paired": self.paired,
            "client_name": self._state.get("client_name"),
            "paired_at": self._state.get("paired_at"),
            "pairing_open": self.pairing_open,
            "pairing_expires_at": (self._pairing_expires
                                   if self.pairing_open else None),
            "paused": self.paused,
            "permissions": self.permissions(),
            "commands_enabled": self.commands_enabled,
            "started_at": self.started_at,
            # So the app's settings form starts from the truth.
            "assistant_name": self.assistant_name,
            "device_name": (clean_display_name(self.config.get("device_name"))
                            or socket.gethostname()),
        }

    def record_runtime(self, host: str, port: int,
                       started_at: str | None = None) -> dict:
        """Note where this run listens, and say so in runtime.json.

        main() calls this only after the bind has really succeeded, so
        the file means "an agent is listening there", never "an agent
        hoped to".  The desktop app finds the running agent by it.
        """
        self.host = host
        self.port = int(port)
        self.started_at = started_at or now_iso()
        payload = {"pid": os.getpid(), "host": self.host, "port": self.port,
                   "version": VERSION, "started_at": self.started_at}
        write_json_atomic(self.state_dir / "runtime.json", payload,
                          private=True)
        return payload

    def clear_runtime_file(self) -> bool:
        """Remove runtime.json on a clean stop -- only if it is ours.

        If another agent has since written its own pid there, that file
        is that agent's to remove, not ours.
        """
        path = self.state_dir / "runtime.json"
        if self._read_json(path).get("pid") != os.getpid():
            return False
        try:
            path.unlink(missing_ok=True)
        except OSError:
            return False
        return True

    def set_permission(self, name: object, enabled: object) -> dict:
        """Flip one switch: config.json first, then this run, at once.

        Persisting first means a switch that could not be saved is an
        error, not a quiet difference between this run and the next.
        The live dict is what the endpoints check, so the owner's switch
        wins over however this run was started -- --allow-commands
        included.
        """
        if name not in PERMISSION_CONFIG_KEYS:
            raise ControlError(
                "name must be one of "
                + ", ".join(PERMISSION_CONFIG_KEYS)
                + f", not {_clip(_one_line(str(name)), 40)!r}")
        if not isinstance(enabled, bool):
            raise ControlError("enabled must be true or false")
        with self._control_lock:
            self._update_config({PERMISSION_CONFIG_KEYS[name]: enabled})
            self._permissions[name] = enabled
            return self.permissions()

    def update_settings(self, args: dict) -> dict:
        """assistant_name / device_name, live and in config.json.

        An empty string or null clears the name: no assistant name means
        "your AI assistant" again, no device name means the hostname.
        Names go through clean_display_name(), exactly as config names
        always have, so nothing unprintable or endless reaches a screen.
        """
        unknown = sorted(set(args) - {"assistant_name", "device_name"})
        if unknown:
            raise ControlError(
                "set_settings knows assistant_name and device_name, not "
                + ", ".join(_clip(_one_line(key), 40) for key in unknown))
        changes = {}
        for field in ("assistant_name", "device_name"):
            if field not in args:
                continue
            value = args[field]
            if value is None or (isinstance(value, str) and not value.strip()):
                changes[field] = None           # cleared, back to default
                continue
            if not isinstance(value, str):
                raise ControlError(f"{field} must be a string or null")
            cleaned = clean_display_name(value)
            if cleaned is None:
                raise ControlError(f"{field} must contain visible characters")
            changes[field] = cleaned
        if not changes:
            raise ControlError("give assistant_name and/or device_name")
        with self._control_lock:
            self._update_config(changes)
        return {"assistant_name": self.assistant_name,
                "device_name": (clean_display_name(
                                    self.config.get("device_name"))
                                or socket.gethostname())}

    def _control_action(self, action: str, args: dict):
        """(data, after) -- *after* runs only once the result is written.

        That is for shutdown: the app must be able to read "yes, stopping"
        from control-result.json, so the server is stopped after the
        answer exists, never before.  Every action but a successful
        status is audited as peer "local" (status is the app looking,
        perhaps every second, like /info -- the log is for what was done,
        and failures are logged either way).  Codes, tokens and typed
        names never go in the log.
        """
        if action == "status":
            return self.control_status(), None
        if action == "open_pairing":
            code = self.open_pairing()
            self.audit("control.open_pairing", "local")
            return {"code": code,
                    "pairing_expires_at": self._pairing_expires}, None
        if action == "close_pairing":
            self.close_pairing()
            self.audit("control.close_pairing", "local")
            return {"pairing_open": False}, None
        if action == "revoke":
            was_paired = self.revoke_client()
            self.audit("control.revoke", "local", was_paired=was_paired)
            return {"paired": False, "pairing_open": False,
                    "was_paired": was_paired}, None
        if action == "set_permission":
            permissions = self.set_permission(args.get("name"),
                                              args.get("enabled"))
            self.audit("control.set_permission", "local",
                       permission=args.get("name"),
                       enabled=args.get("enabled"))
            return {"permissions": permissions,
                    "commands_enabled": self.commands_enabled}, None
        if action == "set_settings":
            settings = self.update_settings(args)
            self.audit("control.set_settings", "local",
                       fields=sorted(args))
            return settings, None
        if action == "shutdown":
            if self.shutdown_callback is None:
                raise ControlError(
                    "this agent was not started in a way that can be "
                    "stopped from the app; close its window instead")
            self.audit("control.shutdown", "local")
            return {"shutting_down": True}, self.shutdown_callback
        raise ControlError(
            f"unknown action {_clip(_one_line(action), 40)!r}; action must "
            "be one of " + ", ".join(CONTROL_ACTIONS))

    @staticmethod
    def _control_result(request_id, ok: bool, error, data=None) -> dict:
        return {"id": request_id, "ok": ok, "error": error,
                "data": data if data is not None else {}}

    def _audit_control_error(self, action: object, message: str):
        try:
            self.audit("control", "local", outcome=f"error: {message}",
                       control_action=(_clip(_one_line(action), 40)
                                       if isinstance(action, str) else None))
        except Exception:
            pass        # a log that cannot be written must not kill the agent

    def _handle_control(self, request: object):
        """One request object -> (result, after).  Never raises."""
        request_id = None
        action = None
        try:
            if not isinstance(request, dict):
                raise ControlError("the control request must be a JSON "
                                   "object")
            raw_id = request.get("id")
            if not isinstance(raw_id, str) or not 1 <= len(raw_id) <= 200:
                raise ControlError("the control request needs an id: a "
                                   "string of 1 to 200 characters")
            request_id = raw_id
            action = request.get("action")
            if not isinstance(action, str) or not action:
                raise ControlError("the control request needs an action")
            args = request.get("args", {})
            if args is None:
                args = {}
            if not isinstance(args, dict):
                raise ControlError("args must be an object")
            with self._control_lock:
                data, after = self._control_action(action, args)
            return self._control_result(request_id, True, None, data), after
        except ControlError as error:
            message = str(error)
        except Exception as error:      # the agent does not die for a file
            message = f"{type(error).__name__}: {error}"
        self._audit_control_error(action, message)
        return self._control_result(request_id, False, message), None

    def handle_control(self, request: object) -> dict:
        """Do one control request object and return its result object.

        The file watcher is process_control_request(); this is the same
        work without files, for tests and for anything embedding the
        agent.  A shutdown's callback runs here, the result already built.
        """
        result, after = self._handle_control(request)
        if after is not None:
            after()
        return result

    def _read_control_request(self, claimed: Path):
        """A claimed request file -> (result, after).  Never raises."""
        try:
            stat = claimed.stat()
            if stat.st_size > CONTROL_MAX_BYTES:
                message = (f"the control request is larger than "
                           f"{CONTROL_MAX_BYTES} bytes, so it was not read")
                self._audit_control_error(None, message)
                return self._control_result(None, False, message), None
            raw = claimed.read_bytes()
        except OSError as error:
            message = f"the control request could not be read: {error}"
            self._audit_control_error(None, message)
            return self._control_result(None, False, message), None
        try:
            request = json.loads(raw.decode("utf-8-sig"))
        except ValueError:
            message = "the control request is not valid JSON"
            self._audit_control_error(None, message)
            return self._control_result(None, False, message), None
        age = time.time() - stat.st_mtime
        if abs(age) > CONTROL_MAX_AGE_SECONDS:
            # Left over from an earlier run, or a clock that jumped: an
            # old shutdown or revoke must never fire now.  The id still
            # goes back, where there is a usable one, so the app can tell
            # which request this answers and simply ask again.
            request_id = request.get("id") if isinstance(request, dict) else None
            if not isinstance(request_id, str) \
                    or not 1 <= len(request_id) <= 200:
                request_id = None
            message = ("the control request is too old to run safely "
                       f"({int(age)} seconds); ask again")
            self._audit_control_error(
                request.get("action") if isinstance(request, dict) else None,
                message)
            return self._control_result(request_id, False, message), None
        return self._handle_control(request)

    def process_control_request(self) -> bool:
        """Do control-request.json if there is one; True if there was.

        The request is claimed by renaming it first, so a new request the
        app writes while this one is being done is never the file that
        gets deleted.  The result is written atomically, 0600 where the
        system supports it, and only then does a shutdown stop anything.
        """
        path = self.state_dir / "control-request.json"
        claimed = self.state_dir / (
            f"control-request.json.{os.getpid()}."
            f"{secrets.token_hex(4)}.processing")
        try:
            os.replace(path, claimed)
        except FileNotFoundError:
            return False
        try:
            result, after = self._read_control_request(claimed)
        finally:
            claimed.unlink(missing_ok=True)
        write_json_atomic(self.state_dir / "control-result.json", result,
                          private=True)
        if after is not None:
            after()
        return True

    def start_control_watcher(self,
                              poll: float = CONTROL_POLL_SECONDS) -> threading.Thread:
        """Watch for the desktop app's requests, in a daemon thread."""
        if self._control_thread is not None and self._control_thread.is_alive():
            return self._control_thread
        self._control_stop.clear()

        def watch():
            while not self._control_stop.is_set():
                try:
                    self.process_control_request()
                except Exception as error:
                    # A result that could not be written, a folder that
                    # vanished: say it once, keep the agent serving, and
                    # keep watching -- the next request may well work.
                    seen = f"{type(error).__name__}: {error}"
                    if seen != self._control_error_seen:
                        self._control_error_seen = seen
                        self.say(f"local control: {seen}")
                else:
                    self._control_error_seen = None
                self._control_stop.wait(poll)

        self._control_thread = threading.Thread(
            target=watch, daemon=True, name="techseba-bridge-control")
        self._control_thread.start()
        return self._control_thread

    def stop_control_watcher(self) -> None:
        self._control_stop.set()
        thread = self._control_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)

    # -- file-endpoint guard ------------------------------------------------
    def safe_path(self, raw: str | None, default_home: bool = False) -> Path:
        """Resolve a client-supplied path, refusing our own state directory.

        Resolution happens before the check, so ``..`` segments and
        symlinks/junctions pointing into the state directory are refused
        exactly like a direct path.
        """
        if not raw:
            if default_home:
                return Path.home()
            raise ApiError(400, "path is required")
        path = Path(os.path.expandvars(raw)).expanduser()
        if not path.is_absolute():
            raise ApiError(400, "path must be absolute")
        resolved = path.resolve(strict=False)
        state = self.state_dir.resolve(strict=False)
        if resolved == state or state in resolved.parents:
            raise ApiError(403, "the agent's own state directory is not "
                                "available through the file endpoints")
        return resolved

    def is_state_path(self, path: Path) -> bool:
        try:
            resolved = path.resolve(strict=False)
        except OSError:
            return False
        state = self.state_dir.resolve(strict=False)
        return resolved == state or state in resolved.parents


# --------------------------------------------------------------------------
# HTTP layer (docs/PROTOCOL.md, exactly)
# --------------------------------------------------------------------------

# Endpoints that still answer while PAUSED, and endpoints too noisy or too
# self-referential to write into the audit log.  The 0.3.0 reading
# endpoints are deliberately NOT here: a screenshot has always been
# refused while paused, and the text of the owner's screen is the owner's
# screen.  Pausing means stop looking as well as stop touching; /info
# still answers so a client can be told, plainly, that it is paused.
UNPAUSED_PATHS = {"/health", "/info"}
UNLOGGED_ACTIONS = {"health", "info", "log"}
# Errors from these are logged by status only.  "no element called
# 'Salary review - Imran'" is a fine answer to the client that asked and
# a poor thing to leave in a log file for ever.
QUIET_ERROR_ACTIONS = {"ui", "ui.click", "text", "observe", "wait",
                       "actions", "screen.changes"}

# Which of the owner's switches each endpoint answers to (0.4.0).
# /actions is deliberately absent: a batch is checked step by step
# (ACTION_PERMISSIONS below), so input being off does not stop a wait,
# and sleep always works.  /health, /info, /pair and /log answer to no
# switch -- a client must always be able to be told, plainly, what the
# owner has turned off.  /ui/click answers to two switches, screen
# first: finding an element by name reads the owner's screen -- and
# even an id hands back that element's name and place from the stored
# snapshot -- so input alone must not become a way to look with the
# screen switched off.  Only the click itself is input, and a click at
# plain x/y (/mouse/click, or a batch step without id/name) looks at
# nothing, so input alone is enough there.
ENDPOINT_PERMISSIONS = {
    ("GET", "/screenshot"): ("screen",),
    ("GET", "/ui"): ("screen",),
    ("GET", "/text"): ("screen",),
    ("GET", "/screen/changes"): ("screen",),
    ("GET", "/observe"): ("screen",),
    ("POST", "/wait"): ("screen",),
    ("POST", "/mouse/move"): ("input",),
    ("POST", "/mouse/click"): ("input",),
    ("POST", "/mouse/scroll"): ("input",),
    ("POST", "/mouse/drag"): ("input",),
    ("POST", "/keyboard/type"): ("input",),
    ("POST", "/keyboard/key"): ("input",),
    ("POST", "/open"): ("input",),
    ("POST", "/ui/click"): ("screen", "input"),
    ("GET", "/files"): ("files",),
    ("GET", "/files/download"): ("files",),
    ("POST", "/files/upload"): ("files",),
    ("POST", "/command"): ("commands",),
}
# One batch step, one switch -- except a click with an id or a name,
# which _run_action() checks against screen as well, as /ui/click is.
# sleep is absent on purpose (always), and command/screenshot keep
# their own older refusals in _run_action().
ACTION_PERMISSIONS = {
    "click": "input", "type": "input", "key": "input", "scroll": "input",
    "move": "input", "drag": "input", "open": "input", "wait": "screen",
}


def _int_field(body: dict, name: str, default=None,
               minimum: int = -100_000, maximum: int = 100_000) -> int:
    value = body.get(name, default)
    if value is None:
        raise ApiError(400, f"{name} is required")
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        else:
            raise ApiError(400, f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ApiError(400, f"{name} must be between {minimum} and {maximum}")
    return value


def _button(body: dict) -> str:
    button = body.get("button", "left")
    if button not in ("left", "right", "middle"):
        raise ApiError(400, "button must be left, right or middle")
    return button


def _scope(value: object, default: str = "active") -> str:
    if value is None:
        return default
    if value not in ("active", "all"):
        raise ApiError(400, "scope must be 'active' or 'all'")
    return str(value)


def _query_int(query: dict, name: str, default: int, minimum: int,
               maximum: int) -> int:
    raw = query.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ApiError(400, f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ApiError(400, f"{name} must be between {minimum} and {maximum}")
    return value


def _query_bool(query: dict, name: str, default: bool = False) -> bool:
    raw = query.get(name)
    if raw is None or raw == "":
        return default
    if str(raw).lower() in ("1", "true", "yes"):
        return True
    if str(raw).lower() in ("0", "false", "no"):
        return False
    raise ApiError(400, f"{name} must be 0 or 1")


def _answer_format(query: dict) -> str:
    value = query.get("format", "text")
    if value not in ("text", "json"):
        raise ApiError(400, "format must be 'text' or 'json'")
    return value


def _number_field(body: dict, name: str, default: float, minimum: float,
                  maximum: float) -> float:
    value = body.get(name, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(400, f"{name} must be a number")
    if not minimum <= float(value) <= maximum:
        raise ApiError(400, f"{name} must be between {minimum} and {maximum}")
    return float(value)


def _wait_condition(body: dict) -> dict:
    """Exactly one of text / window / element / changed, and its scope."""
    present = [kind for kind in ("text", "window", "element", "changed")
               if body.get(kind) is not None]
    if len(present) != 1:
        raise ApiError(400, "give exactly one of text, window, element "
                            "or changed")
    kind = present[0]
    role = body.get("role")
    if role is not None and not isinstance(role, str):
        raise ApiError(400, "role must be a string")
    if kind == "changed":
        if body["changed"] is not True:
            raise ApiError(400, "changed must be true")
        return {"kind": "changed", "value": None, "role": None,
                "scope": "active"}
    value = body[kind]
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ApiError(400, f"{kind} must be a non-empty string of at most "
                            "200 characters")
    # Looking for a window means looking at all of them; looking for an
    # element or some text usually means the one in front, and that is
    # also much the cheaper tree to gather every half second.
    return {"kind": kind, "value": value.strip(), "role": role,
            "scope": _scope(body.get("scope"),
                            "all" if kind == "window" else "active")}


def _wait_timing(body: dict,
                 max_timeout: float = WAIT_MAX_TIMEOUT) -> tuple[float, float]:
    return (_number_field(body, "timeout", WAIT_DEFAULT_TIMEOUT, 0,
                          max_timeout),
            _number_field(body, "poll", WAIT_DEFAULT_POLL, 0.05, 5))


def _validate_open_target(target: object) -> str:
    """One gate for /open and for a batched open, so they cannot drift."""
    if not isinstance(target, str) or not target.strip():
        raise ApiError(400, "target must be a non-empty string")
    target = target.strip()
    if len(target) > 2048 or any(c in target for c in "\r\n\x00"):
        raise ApiError(400, "target is too long or contains control characters")
    if "://" in target and not re.match(r"(?i)^https?://", target):
        raise ApiError(400, "only http:// and https:// URLs can be opened")
    if re.match(r"(?i)^(javascript|data|vbscript|file|shell):", target):
        raise ApiError(400, "that kind of target cannot be opened")
    return target


def _validate_type_text(text: object) -> str:
    if not isinstance(text, str) or text == "":
        raise ApiError(400, "text must be a non-empty string")
    if len(text) > MAX_TYPE_CHARS:
        raise ApiError(413, f"text is longer than {MAX_TYPE_CHARS} characters")
    return text


def _decode_output(raw: bytes | None) -> str:
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # Windows console tools often speak the legacy code page.
        return raw.decode(locale.getpreferredencoding(False) or "utf-8",
                          errors="replace")


class BridgeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"TechsebaBridge/{VERSION}"

    # -- plumbing ----------------------------------------------------------
    @property
    def agent(self) -> Agent:
        return self.server.agent  # type: ignore[attr-defined]

    @property
    def peer(self) -> str:
        return self.client_address[0]

    def log_message(self, format, *args):   # we print our own, plainer lines
        pass

    def _send(self, status: int, body: bytes, content_type: str,
              headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # One request per connection: a little slower, much harder to get
        # wrong (no unread-body or keep-alive edge cases), and this traffic
        # is a screenshot now and then, not a video stream.
        self.send_header("Connection", "close")
        self.close_connection = True
        for key, value in (headers or {}).items():
            self.send_header(key, str(value))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, status: int, payload: dict):
        self._send(status, json.dumps(payload, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def _ok(self, **extra):
        self._json(200, {"ok": True, **extra})

    def _content_length(self) -> int:
        raw = self.headers.get("Content-Length")
        if raw is None:
            return 0
        try:
            length = int(raw)
        except ValueError:
            raise ApiError(400, "invalid Content-Length")
        if length < 0:
            raise ApiError(400, "invalid Content-Length")
        return length

    def _body_json(self) -> dict:
        length = self._content_length()
        if length > MAX_JSON_BYTES:
            raise ApiError(413, "request body is too large")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "body must be UTF-8 JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "body must be a JSON object")
        return data

    # -- entry points ------------------------------------------------------
    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_DELETE(self):
        self._handle("DELETE")

    def _handle(self, method: str):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = {k: v[0] for k, v in parse_qs(parsed.query).items() if v}
        action = path.lstrip("/").replace("/", ".") or "root"
        try:
            if not peer_allowed(self.peer, self.server.localhost_mode):
                self.agent.say(f"rejected a connection from {self.peer} "
                               "(outside the tailnet)")
                raise ApiError(403, "this agent only talks to its Tailscale "
                                    "tailnet")
            self._dispatch(method, path, query, action)
        except ApiError as error:
            if action not in UNLOGGED_ACTIONS and not getattr(self, "_audited", False):
                self.agent.audit(
                    action, self.peer,
                    outcome=f"error {error.status}" if action in QUIET_ERROR_ACTIONS
                    else f"error {error.status}: {error.message}")
            self._json(error.status, {"error": error.message, **error.extra})
        except (BrokenPipeError, ConnectionResetError):
            pass    # the client went away mid-answer; nothing to fix here
        except Exception as error:      # never leak a traceback to the wire
            self.agent.audit(
                action, self.peer,
                outcome=f"error 500: {type(error).__name__}"
                if action in QUIET_ERROR_ACTIONS
                else f"error 500: {type(error).__name__}: {error}")
            try:
                self._json(500, {"error": f"{type(error).__name__}: {error}"})
            except OSError:
                pass

    def _dispatch(self, method: str, path: str, query: dict, action: str):
        agent = self.agent

        if method == "GET" and path == "/health":
            # Deliberately no device details before auth.
            self._json(200, {"name": NAME, "version": VERSION,
                             "paired": agent.paired,
                             "pairing_open": agent.pairing_open})
            return

        if agent.paused and path not in UNPAUSED_PATHS:
            raise ApiError(403, "the owner has paused Techseba Bridge")

        if method == "POST" and path == "/pair":
            body = self._body_json()
            token = agent.pair(body.get("code"), body.get("client_name"), self.peer)
            agent.audit("pair", self.peer,
                        client_name=agent._state.get("client_name"))
            agent.say("Paired. The pairing code is now closed.")
            self._json(200, {"token": token, "device": agent.info()})
            return

        if not agent.check_token(self.headers.get("Authorization")):
            raise ApiError(401, "missing or wrong bearer token; pair first")

        routes = {
            ("GET", "/info"): lambda: self._json(200, agent.info()),
            ("GET", "/screenshot"): lambda: self._screenshot(query),
            ("POST", "/mouse/move"): lambda: self._mouse_move(),
            ("POST", "/mouse/click"): lambda: self._mouse_click(),
            ("POST", "/mouse/scroll"): lambda: self._mouse_scroll(),
            ("POST", "/mouse/drag"): lambda: self._mouse_drag(),
            ("POST", "/keyboard/type"): lambda: self._keyboard_type(),
            ("POST", "/keyboard/key"): lambda: self._keyboard_key(),
            ("POST", "/open"): lambda: self._open(),
            ("GET", "/files"): lambda: self._files(query),
            ("GET", "/files/download"): lambda: self._download(query),
            ("POST", "/files/upload"): lambda: self._upload(query),
            ("POST", "/command"): lambda: self._command(),
            ("GET", "/log"): lambda: self._log(query),
            ("GET", "/ui"): lambda: self._ui(query),
            ("POST", "/ui/click"): lambda: self._ui_click(),
            ("GET", "/text"): lambda: self._screen_text(query),
            ("GET", "/screen/changes"): lambda: self._screen_changes(),
            ("POST", "/wait"): lambda: self._wait(),
            ("POST", "/actions"): lambda: self._actions(),
            ("GET", "/observe"): lambda: self._observe(query),
        }
        handler = routes.get((method, path))
        if handler is None:
            raise ApiError(404, f"no such endpoint: {method} {path}")
        # After auth and after the route is known to exist, so an unpaired
        # caller learns nothing and a typo is still a 404.  The body has
        # not been read yet; the connection closes with the answer, as
        # it does for PAUSED.
        permissions = ENDPOINT_PERMISSIONS.get((method, path))
        if permissions is not None:
            agent.require_permission(*permissions)
        handler()

    # -- screen and input --------------------------------------------------
    def _screenshot(self, query: dict):
        """The whole screen, a preview, or one region at full resolution.

        ``preview=1`` is about 640 pixels wide -- enough to see what kind
        of thing is on screen.  ``region=x,y,w,h`` is that rectangle of
        the virtual screen and nothing else, which is what an AI wants
        after /screen/changes has told it where to look; it is clamped to
        the screen, and X-Region-* says what was really sent, so a click
        in the picture can be turned back into a click on the PC.
        ``max_width`` behaves exactly as it always has, and combines with
        either.  Every screenshot also becomes the change-detection
        baseline, because it is the last frame the client has seen.
        """
        max_width = None
        if query.get("max_width"):
            max_width = _query_int(query, "max_width", 0, 50, 20_000)
        preview = _query_bool(query, "preview")
        if preview:
            max_width = min(max_width, PREVIEW_WIDTH) if max_width \
                else PREVIEW_WIDTH
        region = None
        if query.get("region"):
            parts = str(query["region"]).split(",")
            try:
                region = [int(part) for part in parts]
            except ValueError:
                region = []
            if len(region) != 4 or region[2] <= 0 or region[3] <= 0 \
                    or any(abs(part) > 100_000 for part in region):
                raise ApiError(400, "region must be x,y,w,h with a positive "
                                    "width and height, in virtual-screen "
                                    "pixels")
        backend = self.agent.backend
        headers = {}
        if region is None and max_width is None and not backend.cheap_pixels:
            # Linux, plain screenshot: the tool's own PNG, at once, with
            # the tile hashes worked out behind it (see remember_png_later).
            (x, y, width, height, image_w, image_h, png) = backend.screenshot()
            self.agent.remember_png_later(png, x, y)
            origin_x, origin_y = x, y
        else:
            x, y, width, height, bgra = backend.capture_pixels()
            self.agent.remember_frame(x, y, width, height, bgra)
            if region is None:
                origin_x, origin_y = x, y
                image_w, image_h, png = screenshot_png(width, height, bgra,
                                                       max_width)
            else:
                left = max(region[0], x)
                top = max(region[1], y)
                right = min(region[0] + region[2], x + width)
                bottom = min(region[1] + region[3], y + height)
                if right <= left or bottom <= top:
                    raise ApiError(400, f"that region is outside the screen "
                                        f"({width}x{height} at {x},{y})")
                crop_w, crop_h = right - left, bottom - top
                cropped = crop_bgra(width, height, bgra, left - x, top - y,
                                    crop_w, crop_h)
                origin_x, origin_y = left, top
                headers = {"X-Region-X": left, "X-Region-Y": top,
                           "X-Region-Width": crop_w,
                           "X-Region-Height": crop_h}
                image_w, image_h, png = screenshot_png(crop_w, crop_h, cropped,
                                                       max_width)
        self.agent.audit("screenshot", self.peer,
                         screen=f"{width}x{height}",
                         image=f"{image_w}x{image_h}",
                         **({"region": region} if region else {}),
                         **({"preview": True} if preview else {}))
        self._send(200, png, "image/png", {
            "X-Screen-Width": width, "X-Screen-Height": height,
            "X-Image-Width": image_w, "X-Image-Height": image_h,
            "X-Screen-X": x, "X-Screen-Y": y,
            "X-Image-Origin-X": origin_x, "X-Image-Origin-Y": origin_y,
            **headers,
        })

    def _mouse_move(self):
        body = self._body_json()
        x, y = _int_field(body, "x"), _int_field(body, "y")
        self.agent.backend.mouse_move(x, y)
        self.agent.audit("mouse.move", self.peer, x=x, y=y)
        self._ok()

    def _mouse_click(self):
        body = self._body_json()
        x, y = _int_field(body, "x"), _int_field(body, "y")
        button = _button(body)
        count = _int_field(body, "count", default=1, minimum=1, maximum=3)
        self.agent.backend.mouse_click(x, y, button, count)
        self.agent.audit("mouse.click", self.peer, x=x, y=y,
                         button=button, count=count)
        self._ok()

    def _mouse_scroll(self):
        body = self._body_json()
        x, y = _int_field(body, "x"), _int_field(body, "y")
        amount = _int_field(body, "amount", minimum=-100, maximum=100)
        if amount == 0:
            raise ApiError(400, "amount must not be 0")
        self.agent.backend.mouse_scroll(x, y, amount)
        self.agent.audit("mouse.scroll", self.peer, x=x, y=y, amount=amount)
        self._ok()

    def _mouse_drag(self):
        body = self._body_json()
        coords = [_int_field(body, name) for name in ("x1", "y1", "x2", "y2")]
        button = _button(body)
        self.agent.backend.mouse_drag(*coords, button)
        self.agent.audit("mouse.drag", self.peer,
                         **dict(zip(("x1", "y1", "x2", "y2"), coords)), button=button)
        self._ok()

    def _keyboard_type(self):
        body = self._body_json()
        text = _validate_type_text(body.get("text"))
        self.agent.backend.type_text(text)
        # Character count only.  The text itself never reaches the log,
        # the console, or an error message.
        self.agent.audit("keyboard.type", self.peer, characters=len(text))
        self._ok(characters=len(text))

    def _keyboard_key(self):
        body = self._body_json()
        key = normalise_key(body.get("key"))
        modifiers = normalise_modifiers(body.get("modifiers"))
        self.agent.backend.key_press(key, modifiers)
        self.agent.audit("keyboard.key", self.peer, key=key, modifiers=modifiers)
        self._ok()

    def _open(self):
        body = self._body_json()
        target = _validate_open_target(body.get("target"))
        self.agent.backend.open_target(target)
        self.agent.audit("open", self.peer, target=target)
        self._ok()

    # -- reading the screen cheaply (0.3.0) --------------------------------
    # Audit lines for all of these carry counts, roles and coordinates --
    # never the text that was on the screen, never what was waited for,
    # never an element's name.  The log should show the owner that the
    # assistant looked, and where it clicked, without becoming a second
    # copy of everything it saw.

    def _send_text(self, text: str):
        self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")

    def _ui(self, query: dict):
        scope = _scope(query.get("scope"))
        max_elements = _query_int(query, "max", UI_DEFAULT_MAX, 1,
                                  UI_MAX_ELEMENTS)
        interactive = _query_bool(query, "interactive")
        answer_format = _answer_format(query)
        snapshot = self.agent.ui_snapshot(scope, interactive, max_elements)
        since = query.get("since")
        if since and since == snapshot["hash"]:
            # The cheapest useful answer there is.
            self.agent.audit("ui", self.peer, scope=scope,
                             source=snapshot["source"], unchanged=True)
            if answer_format == "json":
                self._json(200, {"changed": False, "hash": snapshot["hash"]})
            else:
                self._send_text(f"unchanged {snapshot['hash']}\n")
            return
        self.agent.audit("ui", self.peer, scope=scope,
                         source=snapshot["source"],
                         elements=snapshot["count"],
                         windows=len(snapshot["windows"]))
        if answer_format == "json":
            self._json(200, {"changed": True}
                       | ui_json(snapshot, max_elements))
        else:
            self._send_text(ui_text(snapshot, max_elements))

    def _ui_click(self):
        body = self._body_json()
        button = _button(body)
        count = _int_field(body, "count", default=1, minimum=1, maximum=3)
        snapshot, element = self.agent.resolve_element(body)
        clicked = self.agent.click_element(element, button, count)
        self.agent.audit("ui.click", self.peer, role=element["role"],
                         x=element["center"][0], y=element["center"][1],
                         button=button, count=count,
                         by="id" if body.get("id") else "name")
        self._json(200, {"ok": True, "clicked": clicked,
                         "hash": snapshot["hash"]})

    def _screen_text(self, query: dict):
        scope = _scope(query.get("scope"))
        max_chars = _query_int(query, "max_chars", TEXT_DEFAULT_MAX_CHARS,
                               100, MAX_TEXT_CHARS)
        snapshot = self.agent.ui_snapshot(scope)
        text = ui_plain_text(snapshot, max_chars)
        self.agent.audit("text", self.peer, scope=scope,
                         source=snapshot["source"], characters=len(text))
        self._send_text(text)

    def _screen_changes(self):
        changes = self.agent.screen_changes()
        self.agent.audit("screen.changes", self.peer,
                         changed=changes["changed"],
                         percent=changes.get("percent", 0))
        self._json(200, changes)

    def _wait(self):
        body = self._body_json()
        condition = _wait_condition(body)
        timeout, poll = _wait_timing(body)
        answer = self.agent.wait_for(condition, timeout, poll)
        self.agent.audit("wait", self.peer, kind=condition["kind"],
                         found=answer["found"],
                         waited_ms=answer["waited_ms"])
        self._json(200, answer)

    def _observe(self, query: dict):
        """The default first call: elements if they are enough, and an
        honest "you need a screenshot" if they are not.

        A machine that cannot read elements at all is not an error here --
        it is exactly the case this endpoint exists to route around.
        """
        scope = _scope(query.get("scope"))
        max_chars = _query_int(query, "max_chars", OBSERVE_DEFAULT_MAX_CHARS,
                               200, MAX_TEXT_CHARS)
        max_elements = _query_int(query, "max", UI_DEFAULT_MAX, 1,
                                  UI_MAX_ELEMENTS)
        answer_format = _answer_format(query)
        snapshot, reason = None, None
        try:
            snapshot = self.agent.ui_snapshot(scope, False, max_elements)
        except ApiError as error:
            if error.status != 501:
                raise
            reason = error.message
        hint = ("GET /screenshot?preview=1 first, then "
                "/screenshot?region=x,y,w,h for the part that matters")

        if snapshot is not None and ui_is_rich(snapshot):
            text = "mode: ui\n" + ui_text(snapshot, max_elements)
            if len(text) > max_chars:
                marker = ("# truncated to max_chars; GET /ui with "
                          "interactive=1, or a larger max_chars\n")
                cut = text.rfind("\n", 0, max(0, max_chars - len(marker)))
                text = text[:cut + 1 if cut > 0 else max_chars] + marker
            self.agent.audit("observe", self.peer, mode="ui",
                             source=snapshot["source"],
                             elements=snapshot["count"])
            if answer_format == "json":
                self._json(200, {"mode": "ui", "hash": snapshot["hash"],
                                 "source": snapshot["source"],
                                 "count": snapshot["count"],
                                 "ui": text.split("\n", 1)[1]})
            else:
                self._send_text(text)
            return

        if reason is None:
            reason = ("the window exposes almost no accessibility elements "
                      "(a canvas, a game, video, or a custom-drawn program), "
                      "so elements would be a guess")
            if snapshot is not None and snapshot.get("note"):
                reason += "; " + snapshot["note"]
        windows = [{k: w[k] for k in ("id", "title", "app", "rect", "active")}
                   for w in (snapshot["windows"] if snapshot else [])]
        self.agent.audit("observe", self.peer, mode="screenshot-needed",
                         windows=len(windows))
        if answer_format == "json":
            self._json(200, {"mode": "screenshot-needed", "reason": reason,
                             "windows": windows, "hint": hint})
            return
        lines = ["mode: screenshot-needed", f"reason: {reason}"]
        for window in windows:
            lines.append(
                f"{window['id']} {_quoted(window['title'], 120)}"
                + (f" app={window['app']}" if window["app"] else "")
                + f" {_rect_text(window['rect'])}"
                + (" active" if window["active"] else ""))
        lines.append(f"hint: {hint}")
        self._send_text("\n".join(lines) + "\n")

    # -- batched actions ------------------------------------------------------
    def _run_action(self, action: dict, deadline: float) -> dict:
        do = action.get("do")
        backend = self.agent.backend
        # The owner's switch for this step, checked as the step is reached
        # -- a switch flipped mid-batch stops the steps it covers, and
        # only those: sleep always runs, and an unknown step keeps its
        # own 400 below.  A click with an id or a name has to find its
        # element first, so it needs the screen as well as the input,
        # screen first, exactly as /ui/click does; a click at plain x/y
        # looks at nothing and stays input alone.
        element_click = do == "click" and (action.get("id") is not None
                                            or action.get("name") is not None)
        permission = ACTION_PERMISSIONS.get(do) if isinstance(do, str) else None
        if element_click:
            self.agent.require_permission("screen", "input")
        elif permission is not None:
            self.agent.require_permission(permission)
        if do == "click":
            button = _button(action)
            count = _int_field(action, "count", default=1, minimum=1,
                               maximum=3)
            if element_click:
                _, element = self.agent.resolve_element(action)
                return {"clicked": self.agent.click_element(element, button,
                                                            count)}
            backend.mouse_click(_int_field(action, "x"),
                                _int_field(action, "y"), button, count)
            return {}
        if do == "type":
            text = _validate_type_text(action.get("text"))
            backend.type_text(text)
            return {"chars": len(text)}     # the text itself, never
        if do == "key":
            backend.key_press(normalise_key(action.get("key")),
                              normalise_modifiers(action.get("modifiers")))
            return {}
        if do == "scroll":
            amount = _int_field(action, "amount", minimum=-100, maximum=100)
            if amount == 0:
                raise ApiError(400, "amount must not be 0")
            if action.get("x") is None and action.get("y") is None:
                x, y, width, height = backend.screen_geometry()
                if width <= 0 or height <= 0:
                    raise ApiError(400, "give x and y to scroll at; the "
                                        "screen size is not known yet")
                x, y = x + width // 2, y + height // 2
            else:
                x, y = _int_field(action, "x"), _int_field(action, "y")
            backend.mouse_scroll(x, y, amount)
            return {}
        if do == "move":
            backend.mouse_move(_int_field(action, "x"),
                               _int_field(action, "y"))
            return {}
        if do == "drag":
            backend.mouse_drag(
                *[_int_field(action, name)
                  for name in ("x1", "y1", "x2", "y2")], _button(action))
            return {}
        if do == "open":
            backend.open_target(_validate_open_target(action.get("target")))
            return {}
        if do == "sleep":
            # ms is the protocol's field; seconds is accepted too, under
            # the same cap, because half the world writes it that way and
            # failing a batch over it helps nobody.
            if action.get("ms") is None and action.get("seconds") is not None:
                milliseconds = round(_number_field(
                    action, "seconds", 0, 0, SLEEP_MAX_MS / 1000) * 1000)
            else:
                milliseconds = _int_field(action, "ms", minimum=0,
                                          maximum=SLEEP_MAX_MS)
            time.sleep(min(milliseconds / 1000,
                           max(0.0, deadline - time.monotonic())))
            return {}
        if do == "wait":
            condition = _wait_condition(action)
            timeout, poll = _wait_timing(action)
            timeout = min(timeout, max(0.0, deadline - time.monotonic()))
            answer = self.agent.wait_for(condition, timeout, poll)
            if not answer["found"]:
                raise ApiError(408, f"wait timed out after "
                                    f"{answer['waited_ms']} ms "
                                    f"({condition['kind']} not found)")
            return {k: answer[k] for k in ("waited_ms", "element", "window",
                                           "changes") if k in answer}
        if do == "command":
            # Commands keep their own door, with the owner's own switch on
            # it and their own audit line.  A batch must never become a
            # second, quieter way in.
            raise ApiError(400, "command is not allowed in a batch; "
                                "POST /command separately")
        if do == "screenshot":
            raise ApiError(400, "screenshot is not allowed in a batch (it "
                                "would come back as base64 and cost more "
                                "than it saves); use \"return\": \"ui\" or "
                                "\"changes\", or GET /screenshot after")
        raise ApiError(400, "unknown action "
                            f"{_clip(_one_line(str(do)), 30)!r}; do must be "
                            "click, type, key, scroll, move, drag, open, "
                            "wait or sleep")

    def _actions(self):
        """Several steps, one round trip, one small answer.

        The answer is 200 even when a step failed, because the batch is
        the thing that was asked for and each step says how it went.  A
        failed wait counts as a failed step, so stop_on_error does the
        obvious thing with "wait for the dialog, then click Yes".
        """
        body = self._body_json()
        actions = body.get("actions")
        if not isinstance(actions, list) or not actions:
            raise ApiError(400, "actions must be a non-empty list")
        if len(actions) > ACTIONS_MAX:
            raise ApiError(400, f"at most {ACTIONS_MAX} actions in one batch")
        if not all(isinstance(action, dict) for action in actions):
            raise ApiError(400, "every action must be an object")
        wanted = body.get("return", "none")
        if wanted not in ("ui", "changes", "none"):
            raise ApiError(400, "return must be 'ui', 'changes' or 'none'")
        stop_on_error = body.get("stop_on_error", True)
        if not isinstance(stop_on_error, bool):
            raise ApiError(400, "stop_on_error must be true or false")

        deadline = time.monotonic() + ACTIONS_MAX_SECONDS
        results = []
        for index, action in enumerate(actions):
            if self.agent.paused:
                results.append({"i": index, "ok": False, "status": 403,
                                "error": "the owner has paused "
                                         "Techseba Bridge"})
                break
            if time.monotonic() > deadline:
                results.append({"i": index, "ok": False, "status": 408,
                                "error": f"the batch reached its "
                                         f"{ACTIONS_MAX_SECONDS} second limit"})
                break
            try:
                extra = self._run_action(action, deadline)
                results.append({"i": index, "ok": True, **extra})
            except ApiError as error:
                results.append({"i": index, "ok": False,
                                "status": error.status,
                                "error": error.message, **error.extra})
            except Exception as error:
                # A backend error while typing is reported by type only:
                # nothing that was typed may travel back in a message.
                detail = (type(error).__name__ if action.get("do") == "type"
                          else f"{type(error).__name__}: {error}")
                results.append({"i": index, "ok": False, "status": 500,
                                "error": _clip(detail, 300)})
            if not results[-1]["ok"] and stop_on_error:
                break

        answer = {"ok": all(result["ok"] for result in results)
                  and len(results) == len(actions), "results": results}
        # Looking afterwards is screen access.  With that switch off the
        # batch still stands -- the steps that ran, ran -- and the look
        # is refused in ui_error/changes_error, exactly as a backend that
        # cannot read elements already was.
        if wanted == "ui":
            try:
                self.agent.require_permission("screen")
                snapshot = self.agent.ui_snapshot(_scope(body.get("scope")))
                answer["ui"] = ui_text(snapshot)
                answer["hash"] = snapshot["hash"]
            except ApiError as error:
                answer["ui_error"] = error.message
        elif wanted == "changes":
            try:
                self.agent.require_permission("screen")
                answer["changes"] = self.agent.screen_changes()
            except ApiError as error:
                answer["changes_error"] = error.message
        self.agent.audit(
            "actions", self.peer, actions=len(actions),
            kinds=[_clip(_one_line(str(a.get("do"))), 20) for a in actions],
            succeeded=sum(1 for r in results if r["ok"]),
            typed_characters=sum(r.get("chars", 0) for r in results),
            returned=wanted)
        self._json(200, answer)


    # -- files -------------------------------------------------------------
    def _files(self, query: dict):
        path = self.agent.safe_path(query.get("path"), default_home=True)
        if not path.exists():
            raise ApiError(404, f"no such folder: {path}")
        if not path.is_dir():
            raise ApiError(400, f"not a folder: {path}")
        entries = []
        try:
            children = list(path.iterdir())
        except OSError as error:
            raise ApiError(403, f"cannot read that folder: {error.strerror or error}")
        for child in children:
            if self.agent.is_state_path(child):
                continue        # our own folder does not even show up
            try:
                stat = child.stat()
                is_dir = child.is_dir()
                entries.append({
                    "name": child.name,
                    "path": str(child),
                    "is_dir": is_dir,
                    "size": 0 if is_dir else stat.st_size,
                    "modified": datetime.fromtimestamp(
                        stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
                    "modified_epoch": stat.st_mtime,
                })
            except OSError:
                continue        # a locked or vanishing entry is not fatal
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
        self.agent.audit("files", self.peer, path=str(path), entries=len(entries))
        self._json(200, {"path": str(path), "entries": entries})

    def _download(self, query: dict):
        path = self.agent.safe_path(query.get("path"))
        if not path.exists():
            raise ApiError(404, f"no such file: {path}")
        if not path.is_file():
            raise ApiError(400, f"not a file: {path}")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ApiError(413, f"file is larger than {MAX_FILE_BYTES} bytes")
        self.agent.audit("files.download", self.peer, path=str(path), bytes=size)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition",
                         f"attachment; filename*=UTF-8''{quote(path.name)}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        with open(path, "rb") as handle:
            shutil.copyfileobj(handle, self.wfile, length=64 * 1024)

    def _upload(self, query: dict):
        path = self.agent.safe_path(query.get("path"))
        overwrite = query.get("overwrite") in ("1", "true", "yes")
        length = self._content_length()
        if "Content-Length" not in self.headers:
            raise ApiError(400, "Content-Length is required for an upload")
        if length > MAX_FILE_BYTES:
            raise ApiError(413, f"upload is larger than {MAX_FILE_BYTES} bytes")
        if path.is_dir():
            raise ApiError(400, f"that path is a folder: {path}")
        if not path.parent.is_dir():
            raise ApiError(404, f"the destination folder does not exist: {path.parent}")
        if path.exists() and not overwrite:
            raise ApiError(409, "that file already exists; send overwrite=1 "
                                "only if replacing it is really intended")

        # Overwriting goes through a temporary file in the same folder, so
        # a dropped connection can never leave half of the owner's file.
        tmp = path.with_name(path.name + ".techseba-bridge-part") if overwrite else None
        destination = tmp or path
        received = 0
        try:
            with open(destination, "wb" if overwrite else "xb") as handle:
                while received < length:
                    chunk = self.rfile.read(min(64 * 1024, length - received))
                    if not chunk:
                        break
                    handle.write(chunk)
                    received += len(chunk)
        except FileExistsError:
            raise ApiError(409, "that file already exists")
        if received != length:
            destination.unlink(missing_ok=True)
            raise ApiError(400, f"upload stopped early ({received} of {length} bytes)")
        if tmp is not None:
            os.replace(tmp, path)
        self.agent.audit("files.upload", self.peer, path=str(path),
                         bytes=received, overwrite=overwrite)
        self._ok(path=str(path), bytes=received)

    # -- command and log ---------------------------------------------------
    def _command(self):
        # Checked in _dispatch too; kept here so this door has its own lock.
        self.agent.require_permission("commands")
        body = self._body_json()
        command = body.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ApiError(400, "command must be a non-empty string")
        timeout = _int_field(body, "timeout", default=DEFAULT_COMMAND_TIMEOUT,
                             minimum=1, maximum=MAX_COMMAND_TIMEOUT)
        cwd = body.get("cwd")
        if cwd is not None:
            if not isinstance(cwd, str) or not Path(cwd).expanduser().is_dir():
                raise ApiError(400, "cwd must be an existing folder")
            cwd = str(Path(cwd).expanduser())
        try:
            result = subprocess.run(command, shell=True, cwd=cwd,
                                    capture_output=True, timeout=timeout,
                                    creationflags=_no_window_flags())
        except subprocess.TimeoutExpired as error:
            self.agent.audit("command", self.peer, outcome="timeout",
                             command=command[:500], timeout=timeout)
            self._audited = True
            raise ApiError(500, f"command timed out after {timeout} seconds",
                           stdout=_decode_output(error.stdout),
                           stderr=_decode_output(error.stderr))
        # The command itself IS logged (unlike typed text): the owner turned
        # commands on, and a log that hides what ran would be worthless.
        self.agent.audit("command", self.peer, command=command[:500],
                         exit_code=result.returncode)
        self._json(200, {"exit_code": result.returncode,
                         "stdout": _decode_output(result.stdout),
                         "stderr": _decode_output(result.stderr)})

    def _log(self, query: dict):
        raw = query.get("lines", "50")
        try:
            lines = int(raw)
        except ValueError:
            raise ApiError(400, "lines must be an integer")
        if not 1 <= lines <= 500:
            raise ApiError(400, "lines must be between 1 and 500")
        self._json(200, {"entries": self.agent.recent_log(lines)})


class BridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # POSIX: SO_REUSEADDR only skips TIME_WAIT; a port somebody is really
    # listening on still refuses to bind.  Windows is different and
    # dangerous: SO_REUSEADDR there can let a second program bind an
    # address/port already in use, so "we started" could be a lie while
    # another program answers.  On Windows we therefore ask for exclusive
    # use instead (see server_bind), which makes a taken port a clean,
    # visible failure -- the whole point of exit code 3.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, host: str, port: int, agent: Agent):
        self.localhost_mode = check_bind_address(host)   # refuses anything else
        self.agent = agent
        super().__init__((host, port), BridgeHandler)

    def server_bind(self):
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET,
                                   socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def create_server(host: str, port: int, agent: Agent) -> BridgeHTTPServer:
    return BridgeHTTPServer(host, port, agent)


# --------------------------------------------------------------------------
# Finding the Tailscale address
# --------------------------------------------------------------------------


def find_tailscale_ip() -> str | None:
    """This machine's Tailscale IPv4 address, or None.

    ``tailscale ip -4`` is the authoritative answer when the CLI is there;
    otherwise look at the addresses this hostname resolves to.  Either way
    the result must be inside 100.64.0.0/10 or it is not used.
    """
    candidates = []
    exe = shutil.which("tailscale")
    if exe:
        candidates.append(exe)
    if sys.platform == "win32":
        for folder in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                       os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            path = Path(folder) / "Tailscale" / "tailscale.exe"
            if path.exists():
                candidates.append(str(path))
    for exe in dict.fromkeys(candidates):
        try:
            result = subprocess.run([exe, "ip", "-4"], capture_output=True,
                                    text=True, timeout=5,
                                    creationflags=_no_window_flags())
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in result.stdout.splitlines():
            if is_tailscale_ip(line.strip()):
                return line.strip()

    addresses = []
    try:
        addresses += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    try:
        addresses += [info[4][0] for info in socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    for address in addresses:
        if is_tailscale_ip(address):
            return address
    return None


# --------------------------------------------------------------------------
# Console banner and command line
# --------------------------------------------------------------------------


def bind_error_message(host: str, port: int, error: OSError,
                       plain_console: bool = False) -> str:
    """Why we did not start, and exactly what the owner can do.

    Exit code 3 (EXIT_BIND_FAILED) goes with this.  The wording must never
    sound like a warning on a running agent: nothing is listening, no
    pairing code exists, and --code-file was not created.  That clarity is
    the fix for a real first setup where another program already held the
    port and the owner was told everything was done.
    """
    taken = error.errno in (errno.EADDRINUSE, 10048)   # 10048: Windows
    if taken:
        reason = (f"Port {port} is already in use on this PC.  Another "
                  "program is using it -- quite possibly an earlier "
                  "Techseba Bridge window that is still open.")
    else:
        reason = (f"Port {port} could not be listened on.  Another program "
                  "may be using it, an earlier Techseba Bridge window may "
                  "still be open, or the address may not be available on "
                  "this PC any more.")
    lines = [
        "",
        "  TECHSEBA BRIDGE HAS NOT STARTED.",
        "",
        f"  It could not listen on {host}:{port}.",
    ]
    lines += [f"  {wrapped}" for wrapped in textwrap.wrap(reason, width=64)]
    lines += [
        "",
        "  What to do:",
        "    1. Close the other Techseba Bridge window (or the program",
        f"       using port {port}), then start this again.  Or:",
        "    2. Start it on a different port, for example:",
        f"           --port {port + 1 if port < 65535 else port - 1}",
        "       and give that same port to the installer / your AI",
        "       assistant, so both ends agree.",
        "",
        "  No pairing code was made, and nothing is running hidden.",
    ]
    if not plain_console:
        lines += [
            "",
            f"  Techseba Bridge চালু হয়নি। {port} নম্বর port-টা সম্ভবত অন্য",
            "  কোনো প্রোগ্রাম বা আগের খোলা জানালা দখল করে আছে।",
            "  ওই জানালা/প্রোগ্রাম বন্ধ করে আবার চালান, অথবা অন্য port",
            "  দিয়ে চালিয়ে installer / আপনার AI সহকারীকে সেই port-টাই দিন।",
            "  কোনো pairing code তৈরি হয়নি, লুকিয়ে কিছু চলছেও না।",
        ]
    lines += ["", f"  Technical detail: {error}", ""]
    return console_text("\n".join(lines), plain_console)


def banner_text(agent: Agent, host: str, port: int,
                pairing_code: str | None,
                plain_console: bool | None = None) -> str:
    """The console banner as text (so it can be tested, not just printed).

    Default: English with the important lines in Bengali too.  Plain mode
    (``--plain-console``, for the legacy Windows console, which breaks
    Bengali conjuncts): clear English only, ASCII only.

    No assistant name is built in.  ``assistant_name`` in config.json --
    set by the installer when the owner gives one -- is used when present;
    otherwise this says "your AI assistant" / "আপনার AI সহকারী".  A
    non-ASCII name falls back to that wording in plain mode rather than
    showing a row of question marks.
    """
    plain = agent.plain_console if plain_console is None else plain_console

    def displayable(name: str | None) -> str | None:
        return None if (plain and name and not name.isascii()) else name

    assistant = displayable(agent.assistant_name)
    who = assistant or "your AI assistant"
    line, thin = "=" * 68, "-" * 68
    out = [
        line,
        "",
        "  TECHSEBA BRIDGE",
        f"  A Techseba product by Md Imran Hossain   |   version {VERSION}",
        "",
        f"  Your own door to your own PC, for {who}.",
    ]
    if not plain:
        out.append(
            f"  আপনার নিজের PC-তে {assistant}-এর জন্য দরজা — চাবি আপনার হাতেই।"
            if assistant else
            "  আপনার নিজের PC-তে আপনার AI সহকারীর দরজা — চাবি আপনার হাতেই।")
    out += [
        "",
        line,
        "",
        f"  Listening on : http://{host}:{port}",
        ("                 (localhost only -- development mode)"
         if host in LOOPBACK_IPS else
         "                 (your Tailscale tailnet only, never the internet)"),
        f"  This PC      : {socket.gethostname()}  "
        f"({agent.backend.name} backend, {agent.backend.session_type} session)",
        f"  Assistant    : {who}",
        f"  Can do       : {', '.join(agent.info()['capabilities'])}",
        "  Commands     : " + (
            "ON -- the paired client can run shell commands"
            if agent.commands_enabled else "off"),
        f"  Audit log    : {agent.audit_path}",
    ]
    turned_off = [name for name in ("screen", "input", "files")
                  if not agent.permission_enabled(name)]
    if turned_off:
        out.append(f"  Turned off   : {', '.join(turned_off)} "
                   "(your switches in Techseba Bridge)")
    if agent.paused:
        out.append("  PAUSED       : a PAUSED file is present, so actions "
                   "are refused.")
    for limitation in agent.backend.limitations:
        out += ["", "  PLEASE NOTE:"]
        out += [f"    {wrapped}"
                for wrapped in textwrap.wrap(limitation, width=64)]
    if agent.backend.session_type == "wayland" and not plain:
        out.append("    পুরো নিয়ন্ত্রণ চাইলে লগআউট করে লগইন পর্দার গিয়ার মেনু থেকে")
        out.append('    "Ubuntu on Xorg" বেছে আবার ঢুকুন, তারপর agent আবার চালান।')
    out.append("")
    if pairing_code:
        # A console cannot make the font bigger, so the code gets space,
        # a box and nothing else on its lines -- readable from across the
        # desk, and from a photo of the screen.
        out += [
            thin,
            "",
            f"  PAIRING CODE  --  give this to {who}:",
            "",
            "        +" + "-" * 34 + "+",
            "        |" + " " * 34 + "|",
            "        |" + pairing_code.center(34) + "|",
            "        |" + " " * 34 + "|",
            "        +" + "-" * 34 + "+",
            "",
            f"  It works once, for {PAIRING_TTL_SECONDS // 60} minutes, "
            f"with {PAIRING_MAX_ATTEMPTS} tries.",
        ]
        if not plain:
            out.append(
                f"  এই কোডটা {assistant}-কে দিন। একবারই কাজ করবে।"
                if assistant else
                "  এই কোডটা আপনার AI সহকারীকে দিন। একবারই কাজ করবে।")
    elif agent.paired:
        paired_with = (displayable(clean_display_name(
                           agent._state.get("client_name")))
                       or assistant or "your AI assistant")
        out += [
            thin,
            "",
            f"  Already paired with: {paired_with}",
            "  To pair a different client (and revoke this one), stop the",
            "  agent and start it again with  --pair",
        ]
    out += [
        "",
        thin,
        "",
        "  TO STOP: press Ctrl+C, or simply close this window.",
    ]
    if not plain:
        out.append("  বন্ধ করতে: Ctrl+C চাপুন, অথবা এই জানালাটা বন্ধ করে দিন।")
    out += [
        "  Access ends the moment this window closes. Nothing runs hidden.",
        "",
        line,
        "",
    ]
    return console_text("\n".join(out), plain)


def print_banner(agent: Agent, host: str, port: int, pairing_code: str | None,
                 plain_console: bool | None = None):
    print(banner_text(agent, host, port, pairing_code, plain_console),
          flush=True)

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="techseba-bridge-agent",
        description="Techseba Bridge agent: lets one paired client on your "
                    "Tailscale tailnet use this PC, visibly and with your "
                    "permission. Close the window to stop it.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"port to listen on (default {DEFAULT_PORT})")
    parser.add_argument("--pair", action="store_true",
                        help="show a new pairing code (revokes the old client "
                             "once the new one pairs)")
    parser.add_argument("--localhost", action="store_true",
                        help="listen on 127.0.0.1 instead of the Tailscale "
                             "address (development only)")
    parser.add_argument("--fake", action="store_true",
                        help="do not touch the real screen/mouse/keyboard; "
                             "record actions instead (testing/demo)")
    parser.add_argument("--state-dir", type=Path, default=None,
                        help="where config, token hash and audit log live "
                             "(default: %%APPDATA%%\\TechsebaBridge on Windows, "
                             "~/.techseba-bridge elsewhere)")
    parser.add_argument("--allow-commands", action="store_true",
                        help="allow the paired client to run shell commands "
                             "for this run only (off by default; see "
                             "config.json to make it permanent)")
    parser.add_argument("--code-file", type=Path, default=None, metavar="PATH",
                        help="for installers: after the server has bound "
                             "successfully, and only if a pairing code "
                             "exists, write just that code plus a newline "
                             "to PATH, atomically (0600 where the system "
                             "supports it). If the port cannot be listened "
                             "on, no file is created and the exit code is 3; "
                             "with no pairing code, no file is created "
                             "either. Never scrape the console for the code")
    parser.add_argument("--plain-console", action="store_true",
                        help="screen messages in clear English only, ASCII "
                             "only (the legacy Windows console breaks "
                             "Bengali conjuncts). Default: English with "
                             "the important lines in Bengali too. The audit "
                             "log file and the API are unaffected")
    parser.add_argument("--quiet-banner", action="store_true",
                        help="for the desktop app, which starts the agent "
                             "without a terminal and keeps its output in a "
                             "log file: no banner (so no pairing code in "
                             "that log -- the app asks for codes through "
                             "the state directory), just one line saying "
                             "where the agent listens. Action lines and "
                             "the audit log are unchanged. Default: the "
                             "full banner, as always")
    parser.add_argument("--version", action="version",
                        version=f"techseba-bridge-agent {VERSION}")
    return parser


def main(argv: list[str] | None = None) -> int:
    # A Windows console still defaults to a legacy code page, on which
    # printing the Bengali banner lines would crash the agent.  UTF-8 with
    # replacement means worst case a glyph is missing, never a crash.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass

    args = build_parser().parse_args(argv)
    if not 1 <= args.port <= 65535:
        print("Port must be between 1 and 65535.", file=sys.stderr)
        return 2

    if args.localhost:
        host = "127.0.0.1"
    else:
        host = find_tailscale_ip()
        if host is None:
            print("Could not find a Tailscale address (100.64.0.0/10) on this PC.\n"
                  "Techseba Bridge will not listen on your LAN or the internet, "
                  "so it is stopping.\n"
                  "Please install Tailscale, sign in, and make sure it shows "
                  "as connected -- then run this again.\n"
                  + ("" if args.plain_console else
                     "Tailscale চালু আছে কিনা দেখে আবার চালান।\n")
                  + "(For development on this machine only: --localhost)",
                  file=sys.stderr)
            return 1

    try:
        backend = make_backend(fake=args.fake)
    except BackendUnavailable as error:
        # Missing tools, no desktop, unsupported system: say exactly what
        # to do and stop.  Never a silent fake desktop.
        print(console_text(f"{error}\n", args.plain_console), file=sys.stderr)
        return 1
    agent = Agent(args.state_dir or default_state_dir(), backend,
                  allow_commands=args.allow_commands,
                  plain_console=args.plain_console)

    if args.code_file is not None:
        # A leftover file from an earlier run must never be mistaken for
        # this run's code.  This path is the installer's own output file,
        # which a successful start would replace anyway; after this, the
        # file existing means exactly one thing -- we bound, and pairing
        # is open with that code.
        try:
            args.code_file.unlink(missing_ok=True)
        except OSError as error:
            print(console_text(
                "TECHSEBA BRIDGE HAS NOT STARTED.\n"
                f"An old pairing code file could not be removed: "
                f"{args.code_file}\nTechnical detail: {error}",
                args.plain_console), file=sys.stderr)
            return EXIT_CODE_FILE_FAILED

    # Bind FIRST.  No pairing code is even made, and --code-file is not
    # created, until this PC is really listening -- so a taken port can
    # never look like a successful setup, and the code's 10 minutes start
    # when it can actually be used.
    try:
        server = create_server(host, args.port, agent)
    except OSError as error:
        print(bind_error_message(host, args.port, error, args.plain_console),
              file=sys.stderr)
        return EXIT_BIND_FAILED

    # Listening, really: runtime.json may say so now, and local control
    # may stop this server -- through the callback, after its answer is
    # written.  A runtime file that cannot be written is said out loud
    # but does not stop a console run that needs no app to find it.
    agent.shutdown_callback = server.shutdown
    try:
        agent.record_runtime(host, server.server_address[1])
    except OSError as error:
        agent.host, agent.port = host, server.server_address[1]
        agent.started_at = agent.started_at or now_iso()
        print(console_text(
            f"Please note: runtime.json could not be written ({error}), "
            "so the desktop app may not find this agent. The agent itself "
            "is listening.", args.plain_console), file=sys.stderr)

    pairing_code = None
    if args.pair or not agent.paired:
        pairing_code = agent.open_pairing()

    if args.code_file is not None and pairing_code:
        try:
            write_pairing_code_file(args.code_file, pairing_code)
        except OSError as error:
            # The installer asked for the code this way and cannot have it.
            # Stop and free the port so a retry is clean, instead of
            # running on in a half-set-up state.  The code itself is never
            # printed in this error.
            agent.clear_runtime_file()      # not running; do not claim to be
            server.server_close()
            message = (
                "TECHSEBA BRIDGE HAS NOT STARTED.\n"
                f"The pairing code file could not be written: "
                f"{args.code_file}\n"
                "Check that the folder exists and this PC's user can write "
                "to it, then start this again.\n")
            if not args.plain_console:
                message += ("Techseba Bridge চালু হয়নি — pairing code-এর ফাইলটা "
                            "লেখা যায়নি। ফোল্ডারটা আছে কিনা ও লেখার অনুমতি "
                            "আছে কিনা দেখে আবার চালান।\n")
            print(console_text(message + f"Technical detail: {error}",
                               args.plain_console), file=sys.stderr)
            return EXIT_CODE_FILE_FAILED

    # The desktop app's requests, from here on.  Started after setup, so
    # a request can never race the pairing code or the code file; one
    # already waiting in the state directory is picked up at once.
    agent.start_control_watcher()
    if args.quiet_banner:
        # No banner and, above all, no pairing code: this output is a log
        # file.  The app gets codes through local control instead.
        print(f"Techseba Bridge {VERSION} listening on "
              f"http://{host}:{server.server_address[1]}", flush=True)
    else:
        print_banner(agent, host, server.server_address[1], pairing_code)
    agent.audit("agent.start", "local", host=host, port=server.server_address[1],
                commands_enabled=agent.commands_enabled,
                backend=agent.backend.name)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nStopping. Access to this PC has ended."
              + ("" if args.plain_console else " / বন্ধ হলো।"))
    else:                       # stopped from the desktop app
        print("Stopping. Access to this PC has ended."
              + ("" if args.plain_console else " / বন্ধ হলো।"), flush=True)
    finally:
        agent.stop_control_watcher()
        agent.clear_runtime_file()          # ours only; see the method
        agent.audit("agent.stop", "local")
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
