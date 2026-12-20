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

VERSION = "0.2.0"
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

    def capabilities(self) -> list[str]:
        return ["screenshot", "mouse", "keyboard", "open"]

    def screenshot(self, max_width: int | None = None):
        """Default path for backends that produce raw pixels (Windows, fake)."""
        x, y, width, height, bgra = self.screenshot_bgra()
        image_w, image_h, png = screenshot_png(width, height, bgra, max_width)
        return (x, y, width, height, image_w, image_h, png)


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
        self.actions.append(("screenshot",))
        return (0, 0, w, h, bytes(buf))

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
        # Commands need the owner's explicit yes: in config.json, or the
        # --allow-commands flag for this one run (which is not persisted).
        self.commands_enabled = bool(allow_commands or
                                     self.config.get("allow_commands") is True)
        self._state = self._read_json(self.state_dir / "state.json")

        self._pairing_code: str | None = None
        self._pairing_expires = 0.0
        self._pairing_attempts = 0

    # -- files on disk -----------------------------------------------------
    @staticmethod
    def _read_json(path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_state(self):
        path = self.state_dir / "state.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._state, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)   # atomic: a crash never leaves half a token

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
            raw = self.audit_path.read_text(encoding="utf-8").splitlines()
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
        self._pairing_code = f"{code[:4]}-{code[4:]}"
        self._pairing_expires = time.time() + PAIRING_TTL_SECONDS
        self._pairing_attempts = 0
        return self._pairing_code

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

    # -- what this machine is ----------------------------------------------
    def info(self) -> dict:
        x, y, width, height = self.backend.screen_geometry()
        # Capabilities are what this machine can really do right now --
        # on Wayland, mouse/keyboard are absent and limitations says why.
        capabilities = self.backend.capabilities() + ["files"]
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
            "commands_enabled": self.commands_enabled,
            "paused": self.paused,
            "backend": self.backend.name,
            "session_type": self.backend.session_type,
            "input_available": self.backend.input_available,
            "limitations": list(self.backend.limitations),
            "client_name": self._state.get("client_name"),
        }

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
# self-referential to write into the audit log.
UNPAUSED_PATHS = {"/health", "/info"}
UNLOGGED_ACTIONS = {"health", "info", "log"}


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
            data = json.loads(raw.decode("utf-8"))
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
                self.agent.audit(action, self.peer,
                                 outcome=f"error {error.status}: {error.message}")
            self._json(error.status, {"error": error.message, **error.extra})
        except (BrokenPipeError, ConnectionResetError):
            pass    # the client went away mid-answer; nothing to fix here
        except Exception as error:      # never leak a traceback to the wire
            self.agent.audit(action, self.peer,
                             outcome=f"error 500: {type(error).__name__}: {error}")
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
        }
        handler = routes.get((method, path))
        if handler is None:
            raise ApiError(404, f"no such endpoint: {method} {path}")
        handler()

    # -- screen and input --------------------------------------------------
    def _screenshot(self, query: dict):
        max_width = None
        if query.get("max_width"):
            try:
                max_width = int(query["max_width"])
            except ValueError:
                raise ApiError(400, "max_width must be an integer")
            if not 50 <= max_width <= 20_000:
                raise ApiError(400, "max_width must be between 50 and 20000")
        (x, y, width, height, image_w, image_h, png) = \
            self.agent.backend.screenshot(max_width)
        self.agent.audit("screenshot", self.peer,
                         screen=f"{width}x{height}", image=f"{image_w}x{image_h}")
        self._send(200, png, "image/png", {
            "X-Screen-Width": width, "X-Screen-Height": height,
            "X-Image-Width": image_w, "X-Image-Height": image_h,
            "X-Screen-X": x, "X-Screen-Y": y,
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
        text = body.get("text")
        if not isinstance(text, str) or text == "":
            raise ApiError(400, "text must be a non-empty string")
        if len(text) > MAX_TYPE_CHARS:
            raise ApiError(413, f"text is longer than {MAX_TYPE_CHARS} characters")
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
        target = body.get("target")
        if not isinstance(target, str) or not target.strip():
            raise ApiError(400, "target must be a non-empty string")
        target = target.strip()
        if len(target) > 2048 or any(c in target for c in "\r\n\x00"):
            raise ApiError(400, "target is too long or contains control characters")
        if "://" in target and not re.match(r"(?i)^https?://", target):
            raise ApiError(400, "only http:// and https:// URLs can be opened")
        if re.match(r"(?i)^(javascript|data|vbscript|file|shell):", target):
            raise ApiError(400, "that kind of target cannot be opened")
        self.agent.backend.open_target(target)
        self.agent.audit("open", self.peer, target=target)
        self._ok()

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
        if not self.agent.commands_enabled:
            raise ApiError(403, "commands are off; the owner can enable them "
                                'in config.json ("allow_commands": true)')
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
                                    capture_output=True, timeout=timeout)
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
                                    text=True, timeout=5)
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
        f"  Can do       : {', '.join(agent.backend.capabilities() + ['files'])}",
        "  Commands     : " + (
            "ON -- the paired client can run shell commands"
            if agent.commands_enabled else "off"),
        f"  Audit log    : {agent.audit_path}",
    ]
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

    print_banner(agent, host, server.server_address[1], pairing_code)
    agent.audit("agent.start", "local", host=host, port=server.server_address[1],
                commands_enabled=agent.commands_enabled,
                backend=agent.backend.name)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nStopping. Access to this PC has ended."
              + ("" if args.plain_console else " / বন্ধ হলো।"))
    finally:
        agent.audit("agent.stop", "local")
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
