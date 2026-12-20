#!/usr/bin/env python3
"""Techseba Bridge client -- control your own paired Windows PC over Tailscale.

Pure standard library, Python 3.10+.  Implements protocol v1
(docs/PROTOCOL.md) exactly: plain HTTP inside a Tailscale tailnet,
bearer-token auth after a one-time pairing code.

Profiles
--------
Paired devices live in ``~/.config/techseba-bridge/profiles.json``
(override with ``TECHSEBA_BRIDGE_PROFILES``).  The file contains the
bearer token for each PC, so it is created mode 0600 inside a 0700
directory -- treat it like an SSH key: never commit it, never share it.
Tokens and proxy credentials are never printed by this client.

Connection: no manual proxy / forwarder setup
---------------------------------------------
You should never have to hand-configure a proxy, an SSH tunnel or a
forwarder process just to reach your own PC.  In order of precedence:

1. ``--no-proxy``                -- direct connection only.
2. ``--proxy URL``               -- that HTTP CONNECT proxy only.
3. ``TECHSEBA_BRIDGE_PROXY``     -- same, from the environment
                                    (``none``/``direct`` disables).
4. A proxy saved for the device  -- only if you gave ``--proxy`` when
                                    pairing that device.
5. **Auto (the normal case).**  Try a direct connection first -- that
   is all an ordinary machine on the tailnet needs.  If the direct
   connection cannot be opened *and* the target is a Tailscale address
   (100.64.0.0/10 or *.ts.net) *and* ``HTTPS_PROXY`` is set in the
   environment, retry through an HTTP CONNECT proxy derived from
   ``HTTPS_PROXY``: same host and credentials, port
   ``TECHSEBA_BRIDGE_PROXY_PORT`` if set, otherwise **3130** (the
   tailnet-proxy port in the VM setup this was built for).  Whichever route worked is
   remembered per device, so later commands try it first and only
   fall back if it stops working.  No forwarder process is involved;
   the CONNECT tunnel is opened by this client itself, per request.

Fallback happens only when *opening* the connection fails.  Once a
request has been sent it is never replayed on another route, so a
click or a keystroke can never happen twice.

Screenshots and coordinates (made for an AI)
--------------------------------------------
``screenshot`` saves the PNG plus a small sidecar ``<file>.png.json``
with the real screen size/origin and the image size.  If you are
looking at that image, do not do arithmetic: pass the pixel you see
in the image and let the client convert it::

    bridge.py screenshot -o shot.png
    bridge.py click --from-image shot.png 412 288

``--from-image`` works the same way for move / scroll / drag.
Without it, coordinates are absolute virtual-screen pixels.

Token-efficient first (for an AI assistant)
-------------------------------------------
A screenshot is the expensive way to look at a screen, and most of the
time it is also the least exact.  Since 0.3.0 the cheap path is::

    bridge.py observe            # UI as short text, or "screenshot-needed"
    bridge.py click-name "Yes"   # by name, no coordinates at all
    bridge.py ui --since         # "unchanged <hash>" if nothing moved
    bridge.py wait --text "Done" --timeout 60   # the PC waits, not you
    bridge.py batch actions.json --return ui    # many actions, one call

Take a picture only when the UI tree cannot answer (canvas, games, text
inside an image), and then take the smallest one that can:
``screenshot --preview`` to see where you are, ``screenshot
--region x,y,w,h`` to read one corner.  See docs/AI-GUIDE.md.

Output of these commands is deliberately terse: the server's short text
or one line of compact JSON, no commentary.  Every line this client
prints is a line an AI pays tokens to read.
"""

from __future__ import annotations

import argparse
import base64
import http.client
import ipaddress
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path

VERSION = "0.4.2"
DEFAULT_PORT = 8765
DEFAULT_TAILNET_PROXY_PORT = 3130
TAILNET = ipaddress.ip_network("100.64.0.0/10")
MAX_FILE_BYTES = 100 * 1024 * 1024
CONNECT_TIMEOUT = 2.5  # seconds, for the first (possibly doomed) attempt


class BridgeError(Exception):
    """An error worth showing the user as one clear message."""


# --------------------------------------------------------------------------
# Profiles
# --------------------------------------------------------------------------

def profiles_path() -> Path:
    override = os.environ.get("TECHSEBA_BRIDGE_PROFILES")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / "techseba-bridge" / "profiles.json"


def load_profiles() -> dict:
    path = profiles_path()
    if not path.exists():
        return {"default": None, "devices": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BridgeError(f"Cannot read profiles file {path}: {exc}") from exc
    data.setdefault("default", None)
    data.setdefault("devices", {})
    return data


def save_profiles(data: dict) -> None:
    path = profiles_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    # Write via a temp file in the same directory, 0600 from the start,
    # so the token is never briefly world-readable and a crash cannot
    # leave a half-written profiles file.
    tmp = path.with_suffix(".json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def get_device(data: dict, name: str | None) -> tuple[str, dict]:
    devices = data["devices"]
    if name is None:
        name = data.get("default")
        if name is None or name not in devices:
            if len(devices) == 1:
                name = next(iter(devices))
            elif not devices:
                raise BridgeError(
                    "No PC paired yet. Run the installer on the Windows PC, "
                    "then:  bridge.py pair <name> <tailscale-ip> <code>"
                )
            else:
                raise BridgeError(
                    "Several PCs are paired and no default is set. "
                    "Use --device <name> or:  bridge.py use <name>\n"
                    "Paired: " + ", ".join(sorted(devices))
                )
    if name not in devices:
        raise BridgeError(
            f"No paired PC named {name!r}. "
            + ("Paired: " + ", ".join(sorted(devices)) if devices
               else "Nothing is paired yet.")
        )
    return name, devices[name]


# --------------------------------------------------------------------------
# Addresses and proxies
# --------------------------------------------------------------------------

def parse_host(value: str, default_port: int = DEFAULT_PORT) -> tuple[str, int]:
    """Accept ``100.101.102.103``, ``host:8766``, ``http://host:8766/``.

    A port written in the address is always the port used -- that is what
    makes "the default port was taken, so the PC is on 8766 now" a working
    address, not a silent fall back to 8765.  A bad port is a clear error
    here, not a crash or a connection to somewhere else.
    """
    def checked(host: str, port: object) -> tuple[str, int]:
        host = host.strip()
        if not host:
            raise BridgeError(f"Cannot understand address {value!r}: no host")
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise BridgeError(f"Cannot understand port in {value!r}") from None
        if not 1 <= port <= 65535:
            raise BridgeError(
                f"Port {port} in {value!r} is not between 1 and 65535")
        return host, port

    text = value.strip()
    if "://" in text:
        parsed = urllib.parse.urlsplit(text)
        if not parsed.hostname:
            raise BridgeError(f"Cannot understand address {value!r}")
        try:
            port = parsed.port          # raises on ":banana" or ":99999"
        except ValueError:
            raise BridgeError(f"Cannot understand port in {value!r}") from None
        return checked(parsed.hostname, default_port if port is None else port)
    text = text.rstrip("/")
    if text.startswith("["):  # [ipv6] or [ipv6]:port
        end = text.find("]")
        if end == -1:
            raise BridgeError(f"Cannot understand address {value!r}")
        host, rest = text[1:end], text[end + 1:]
        if rest and not rest.startswith(":"):
            raise BridgeError(f"Cannot understand address {value!r}")
        return checked(host, rest[1:] if rest.startswith(":") and rest[1:]
                       else default_port)
    if text.count(":") == 1:
        host, _, port_text = text.partition(":")
        return checked(host, port_text)
    if not text:
        raise BridgeError("Empty address")
    return checked(text, default_port)

class Proxy:
    def __init__(self, host: str, port: int, username: str | None = None,
                 password: str | None = None):
        self.host = host
        self.port = port
        self.username = username
        self.password = password

    def describe(self) -> str:
        """Host:port only -- credentials are never printed."""
        return f"{self.host}:{self.port}"

    def auth_header(self) -> dict:
        if self.username is None:
            return {}
        raw = f"{self.username}:{self.password or ''}".encode()
        return {"Proxy-Authorization": "Basic " + base64.b64encode(raw).decode()}


def parse_proxy(value: str) -> Proxy:
    text = value.strip()
    if "://" not in text:
        text = "http://" + text
    parsed = urllib.parse.urlsplit(text)
    if not parsed.hostname:
        raise BridgeError("Cannot understand the proxy address "
                          "(expected http://[user:pass@]host:port)")
    return Proxy(
        parsed.hostname,
        parsed.port or 3128,
        urllib.parse.unquote(parsed.username) if parsed.username else None,
        urllib.parse.unquote(parsed.password) if parsed.password else None,
    )


def is_tailnet_host(host: str) -> bool:
    try:
        return ipaddress.ip_address(host) in TAILNET
    except ValueError:
        return host.lower().endswith(".ts.net")


def derived_tailnet_proxy(host: str, environ=None) -> Proxy | None:
    """The VM case: HTTPS_PROXY exists, tailnet traffic goes to port 3130.

    Same proxy host and credentials as HTTPS_PROXY; the port is
    TECHSEBA_BRIDGE_PROXY_PORT if set, otherwise 3130.  Returns None
    when there is nothing sensible to derive.
    """
    env = os.environ if environ is None else environ
    if not is_tailnet_host(host):
        return None
    raw = env.get("HTTPS_PROXY") or env.get("https_proxy")
    if not raw:
        return None
    try:
        proxy = parse_proxy(raw)
    except BridgeError:
        return None
    port_text = env.get("TECHSEBA_BRIDGE_PROXY_PORT")
    if port_text:
        try:
            proxy.port = int(port_text)
        except ValueError:
            raise BridgeError(
                f"TECHSEBA_BRIDGE_PROXY_PORT is not a number: {port_text!r}"
            ) from None
    else:
        proxy.port = DEFAULT_TAILNET_PROXY_PORT
    return proxy


# --------------------------------------------------------------------------
# HTTP client
# --------------------------------------------------------------------------

class Client:
    def __init__(self, host: str, port: int = DEFAULT_PORT,
                 token: str | None = None, timeout: float = 30.0,
                 explicit_proxy: Proxy | None = None,
                 proxy_disabled: bool = False,
                 preferred_mode: str | None = None,
                 on_mode=None):
        self.host = host
        self.port = port
        self.token = token
        self.timeout = timeout
        self.explicit_proxy = explicit_proxy
        self.proxy_disabled = proxy_disabled
        self.preferred_mode = preferred_mode
        self.on_mode = on_mode          # called with the route that worked
        self.last_mode: str | None = None

    # -- route selection ---------------------------------------------------

    def _attempts(self) -> list[tuple[str, Proxy | None]]:
        if self.proxy_disabled:
            return [("direct", None)]
        if self.explicit_proxy is not None:
            return [("proxy", self.explicit_proxy)]
        attempts: list[tuple[str, Proxy | None]] = [("direct", None)]
        auto = derived_tailnet_proxy(self.host)
        if auto is not None:
            attempts.append(("proxy-auto", auto))
        if self.preferred_mode == "proxy-auto" and len(attempts) > 1:
            attempts.reverse()  # known-good route first, other as fallback
        return attempts

    def _connect(self, mode: str, proxy: Proxy | None,
                 connect_timeout: float) -> http.client.HTTPConnection:
        if proxy is None:
            conn = http.client.HTTPConnection(self.host, self.port,
                                              timeout=connect_timeout)
        else:
            conn = http.client.HTTPConnection(proxy.host, proxy.port,
                                              timeout=connect_timeout)
            # HTTP CONNECT tunnel, opened by us -- no forwarder process.
            conn.set_tunnel(self.host, self.port, headers=proxy.auth_header())
        conn.connect()  # raises here, before any request bytes are sent
        if conn.sock is not None:
            conn.sock.settimeout(self.timeout)
        return conn

    def _open(self) -> http.client.HTTPConnection:
        attempts = self._attempts()
        problems = []
        for index, (mode, proxy) in enumerate(attempts):
            # A doomed first attempt should fail fast; the last one gets
            # the caller's full timeout.
            connect_timeout = (self.timeout if index == len(attempts) - 1
                               else min(self.timeout, CONNECT_TIMEOUT))
            try:
                conn = self._connect(mode, proxy, connect_timeout)
            except (OSError, http.client.HTTPException) as exc:
                where = ("direct" if proxy is None
                         else f"via proxy {proxy.describe()}")
                problems.append(f"{where}: {exc.__class__.__name__}: {exc}")
                continue
            self.last_mode = mode
            if self.on_mode is not None:
                self.on_mode(mode)
            return conn
        raise BridgeError(
            f"Cannot reach the PC at {self.host}:{self.port}.\n"
            + "\n".join("  - " + p for p in problems)
            + "\nMost likely, in order:\n"
              "  1. The PC is off, asleep, or not logged in to Windows.\n"
              "  2. Tailscale is off on the PC (or signed in to another account).\n"
              "  3. Techseba Bridge is not running there -- the owner can "
              "double-click\n     'Techseba Bridge - Start' on the desktop.\n"
              "  4. The Tailscale IP changed -- check it in the Tailscale app "
              "on the PC."
        )

    # -- requests ----------------------------------------------------------

    def request(self, method: str, path: str, body: bytes | None = None,
                json_body=None, auth: bool = True,
                content_type: str | None = None):
        headers = {"Accept": "application/json, */*",
                   "User-Agent": f"techseba-bridge-client/{VERSION}"}
        if auth:
            if not self.token:
                raise BridgeError("This PC is not paired yet (no token).")
            headers["Authorization"] = f"Bearer {self.token}"
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            content_type = "application/json; charset=utf-8"
        if content_type:
            headers["Content-Type"] = content_type
        if body is not None:
            headers["Content-Length"] = str(len(body))

        conn = self._open()
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            data = response.read()
            response_headers = {k.lower(): v for k, v in response.getheaders()}
            status = response.status
        except (OSError, http.client.HTTPException) as exc:
            # The request may already have reached the PC, so this is
            # reported, never silently retried.
            raise BridgeError(
                f"Connection to {self.host}:{self.port} broke during the "
                f"request ({exc.__class__.__name__}: {exc}). The action may "
                "or may not have happened -- take a screenshot to check "
                "before repeating it."
            ) from exc
        finally:
            conn.close()

        if status >= 400:
            message = ""
            try:
                payload = json.loads(data.decode("utf-8-sig", "replace"))
                message = str(payload.get("error", ""))
                # Keep the useful rest: a 409 from /ui/click carries the
                # elements that matched, and that list is exactly what
                # the caller needs to pick one -- dropping it would force
                # another whole look at the screen.
                extra = {k: v for k, v in payload.items() if k != "error"}
                if extra:
                    message += "\n" + json.dumps(
                        extra, ensure_ascii=False, separators=(",", ":"))
            except (json.JSONDecodeError, AttributeError):
                message = data.decode("utf-8", "replace").strip()[:300]
            raise BridgeError(self._explain(status, message, path))
        return status, response_headers, data

    def _explain(self, status: int, message: str, path: str) -> str:
        hint = ""
        if status == 401:
            hint = ("\nThe token was not accepted. Pairing again on the PC "
                    "revokes the old client -- ask the owner to start the "
                    "bridge in pairing mode and give you the new code, then "
                    "run 'bridge.py pair' again.")
        elif status == 403 and path.startswith("/command"):
            hint = ("\nCommands are off on that PC (the safe default). Only "
                    "the owner can turn them on, in the installer or in "
                    "config.json on the PC itself.")
        elif status == 403:
            hint = ("\nThe owner may have paused the bridge "
                    "('Techseba Bridge - Pause' on the desktop). Health and "
                    "info still answer while paused; actions wait until the "
                    "owner resumes it.")
        elif status == 409 and path.startswith("/ui/click"):
            hint = ("\nSeveral elements match that name. Narrow it with "
                    "--role, or click one of the ids above:  "
                    "bridge.py click-id e12")
        elif status == 404 and path.startswith("/ui/click"):
            hint = ("\nNo such element now -- the screen may have moved on. "
                    "Look again cheaply:  bridge.py observe")
        elif status == 409:
            hint = "\nUse --overwrite if replacing the file is really intended."
        elif status == 413:
            hint = "\nThe limit is 100 MB per file."
        elif status == 429:
            hint = ("\nToo many attempts. Pairing closes after 5 wrong "
                    "codes; the owner starts pairing again on the PC.")
        return f"PC said {status}: {message or '(no message)'}{hint}"

    def get_json(self, path: str, auth: bool = True):
        _, _, data = self.request("GET", path, auth=auth)
        return _decode_json(data, path)

    def post_json(self, path: str, payload: dict, auth: bool = True):
        _, _, data = self.request("POST", path, json_body=payload, auth=auth)
        return _decode_json(data, path) if data.strip() else {"ok": True}

    def get_text(self, path: str, auth: bool = True) -> tuple[dict, str]:
        _, headers, data = self.request("GET", path, auth=auth)
        return headers, data.decode("utf-8", "replace")


def _decode_json(data: bytes, path: str):
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BridgeError(f"The PC answered {path} with something that is "
                          f"not JSON ({len(data)} bytes). Is something else "
                          "listening on that port?") from exc


def make_client(args, device: dict | None = None, host: str | None = None,
                port: int | None = None, on_mode=None) -> Client:
    """Resolve proxy precedence (see module docstring) and build a Client."""
    device = device or {}
    explicit: Proxy | None = None
    disabled = bool(getattr(args, "no_proxy", False))

    if not disabled:
        if getattr(args, "proxy", None):
            explicit = parse_proxy(args.proxy)
        elif os.environ.get("TECHSEBA_BRIDGE_PROXY"):
            raw = os.environ["TECHSEBA_BRIDGE_PROXY"].strip()
            if raw.lower() in ("none", "direct", "off", "0"):
                disabled = True
            else:
                explicit = parse_proxy(raw)
        elif device.get("proxy"):
            explicit = parse_proxy(device["proxy"])

    return Client(
        host=host or device["host"],
        port=port or device.get("port", DEFAULT_PORT),
        token=device.get("token"),
        timeout=args.timeout if getattr(args, "timeout", None) else 30.0,
        explicit_proxy=explicit,
        proxy_disabled=disabled,
        preferred_mode=device.get("connection"),
        on_mode=on_mode,
    )


def client_for(args) -> tuple[str, dict, Client]:
    data = load_profiles()
    name, device = get_device(data, args.device)

    def remember(mode: str) -> None:
        # Only the auto routes are remembered, and only the route name --
        # never proxy credentials derived from the environment.
        if mode in ("direct", "proxy-auto") and device.get("connection") != mode:
            device["connection"] = mode
            try:
                save_profiles(data)
            except OSError:
                pass  # a read-only config must not break the command

    return name, device, make_client(args, device, on_mode=remember)


# --------------------------------------------------------------------------
# Screenshot coordinates
# --------------------------------------------------------------------------

def sidecar_path(image: Path) -> Path:
    return image.with_name(image.name + ".json")


def load_sidecar(value: str) -> dict:
    path = Path(value).expanduser()
    candidate = path if path.suffix == ".json" else sidecar_path(path)
    if not candidate.exists():
        raise BridgeError(
            f"No screenshot metadata at {candidate}. Take the screenshot "
            "with 'bridge.py screenshot -o shot.png' (it writes "
            "shot.png.json beside the image), then use --from-image shot.png."
        )
    try:
        meta = json.loads(candidate.read_text(encoding="utf-8-sig"))
        for key in ("screen_width", "screen_height", "image_width",
                    "image_height"):
            meta[key] = int(meta[key])
        meta["screen_x"] = int(meta.get("screen_x", 0))
        meta["screen_y"] = int(meta.get("screen_y", 0))
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise BridgeError(f"Bad screenshot metadata {candidate}: {exc}") from exc
    if meta["image_width"] <= 0 or meta["image_height"] <= 0:
        raise BridgeError(f"Bad screenshot metadata {candidate}: image size is zero")
    return meta


def image_to_screen(meta: dict, x: float, y: float) -> tuple[int, int]:
    """Pixel seen in the (possibly downscaled) image -> screen pixel."""
    return (
        meta["screen_x"] + round(x * meta["screen_width"] / meta["image_width"]),
        meta["screen_y"] + round(y * meta["screen_height"] / meta["image_height"]),
    )


def coords(args, *pairs: tuple[float, float]) -> list[tuple[int, int]]:
    if not getattr(args, "from_image", None):
        return [(round(x), round(y)) for x, y in pairs]
    meta = load_sidecar(args.from_image)
    converted = []
    for x, y in pairs:
        if not (0 <= x <= meta["image_width"] and 0 <= y <= meta["image_height"]):
            print(f"warning: ({x:g}, {y:g}) is outside the "
                  f"{meta['image_width']}x{meta['image_height']} image",
                  file=sys.stderr)
        converted.append(image_to_screen(meta, x, y))
    return converted


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


def not_bridge_message(host: str, port: int, detail: str) -> str:
    return (
        f"Something answered at {host}:{port}, but it is NOT Techseba "
        f"Bridge. {detail}\n"
        f"Most likely another program on that PC is using port {port}, "
        "and Techseba Bridge itself never started (its window says so, "
        "and it exits with code 3). Nothing was paired and no code was "
        "sent.\n"
        "What to do: close the program or old Bridge window holding that "
        "port and start Techseba Bridge again -- or start it on a "
        f"different port and use that same port here, e.g.  "
        f"{host}:{port + 1 if port < 65535 else port - 1}"
    )


def verified_health(client: "Client", host: str, port: int) -> dict:
    """GET /health, and insist the answer really is Techseba Bridge.

    "Something is listening" is not success: on a real first setup the
    default port belonged to another program.  Identity is the exact
    health shape -- name ``techseba-bridge``, a version, and boolean
    paired/pairing_open.  Another program's answer (wrong name, not JSON,
    an HTTP error) becomes one clear message; its body is never dumped
    back, since it is not ours to show.  A PC that cannot be reached at
    all keeps its own, different explanation.
    """
    try:
        health = client.get_json("/health", auth=False)
    except BridgeError as exc:
        text = str(exc)
        if text.startswith("Cannot reach"):
            raise
        # Only the shape of the answer, never its body: that program is
        # not ours, and its error text is not ours to repeat.
        if text.startswith("PC said ") and ":" in text:
            detail = (f"It answered /health with HTTP "
                      f"{text[len('PC said '):].split(':', 1)[0]}.")
        elif "not JSON" in text:
            detail = "Its /health answer was not even JSON."
        else:
            detail = "Its /health answer was not Techseba Bridge's."
        raise BridgeError(not_bridge_message(host, port, detail)) from None
    if not isinstance(health, dict) or health.get("name") != "techseba-bridge":
        name = health.get("name") if isinstance(health, dict) else None
        said = (f"It calls itself {str(name)[:60]!r}."
                if isinstance(name, str) and name else
                "It did not identify itself as techseba-bridge.")
        raise BridgeError(not_bridge_message(host, port, said))
    if (not isinstance(health.get("version"), str)
            or not isinstance(health.get("paired"), bool)
            or not isinstance(health.get("pairing_open"), bool)):
        raise BridgeError(not_bridge_message(
            host, port, "It used the techseba-bridge name but its /health "
                        "answer is missing the version / paired / "
                        "pairing_open fields, so it is not a Techseba "
                        "Bridge agent this client can trust."))
    return health


def cmd_pair(args) -> int:
    host, port = parse_host(args.host)
    client = make_client(args, {}, host=host, port=port)
    health = verified_health(client, host, port)
    if not health.get("pairing_open"):
        raise BridgeError(
            "The PC is reachable but pairing is not open. The code lasts "
            "10 minutes and closes after 5 wrong attempts -- ask the owner "
            "to start 'Techseba Bridge - Pair' (or restart the bridge with "
            "--pair) and send the fresh code."
        )
    result = client.post_json("/pair", {"code": args.code.strip().upper(),
                                        "client_name": args.client_name},
                              auth=False)
    token = result.get("token")
    if not token:
        raise BridgeError("Pairing answered without a token; nothing saved.")

    data = load_profiles()
    device = {"host": host, "port": port, "token": token,
              "paired_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "device": result.get("device") or {}}
    if client.last_mode in ("direct", "proxy-auto"):
        device["connection"] = client.last_mode
    if args.proxy:
        # Only a proxy the user typed themselves is saved (0600 file).
        # The auto route is re-derived from the environment each time,
        # so VM proxy credentials never land on disk here.
        device["proxy"] = args.proxy
    data["devices"][args.name] = device
    if not args.no_default:
        data["default"] = args.name
    save_profiles(data)

    info = device["device"]
    label = info.get("hostname") or host
    print(f"Paired {args.name!r} -> {label} ({host}:{port})"
          + ("  [default]" if data["default"] == args.name else ""))
    print(f"Route that worked: {client.last_mode or 'direct'}"
          + (" (auto tailnet proxy; nothing to configure)"
             if client.last_mode == "proxy-auto" else ""))
    print("Try:  bridge.py info   then   bridge.py screenshot -o shot.png")
    return 0


def cmd_devices(args) -> int:
    data = load_profiles()
    if not data["devices"]:
        print("No PC paired yet.  bridge.py pair <name> <tailscale-ip> <code>")
        return 0
    for name in sorted(data["devices"]):
        d = data["devices"][name]
        mark = "*" if data.get("default") == name else " "
        hostname = (d.get("device") or {}).get("hostname", "")
        route = d.get("connection") or ("proxy (saved)" if d.get("proxy") else "auto")
        print(f"{mark} {name:<16} {d['host']}:{d.get('port', DEFAULT_PORT)}"
              f"  {hostname}  route={route}")
    print("\n* = default. Tokens are in "
          f"{profiles_path()} (0600) and are never shown.")
    return 0


def cmd_use(args) -> int:
    data = load_profiles()
    name, _ = get_device(data, args.name)
    data["default"] = name
    save_profiles(data)
    print(f"Default PC is now {name!r}.")
    return 0


def cmd_forget(args) -> int:
    data = load_profiles()
    name, _ = get_device(data, args.name)
    del data["devices"][name]
    if data.get("default") == name:
        data["default"] = next(iter(data["devices"]), None)
    save_profiles(data)
    print(f"Forgot {name!r} locally. The PC still trusts that token until "
          "the owner pairs again or uninstalls -- pairing again is the "
          "real revoke.")
    return 0


def cmd_health(args) -> int:
    if args.host:
        host, port = parse_host(args.host)
        client = make_client(args, {}, host=host, port=port)
        label = f"{host}:{port}"
    else:
        name, device, client = client_for(args)
        label = f"{name} ({device['host']}:{device.get('port', DEFAULT_PORT)})"
    health = verified_health(client, client.host, client.port)
    print(f"{label}: Techseba Bridge {health['version']}, reachable via "
          f"{client.last_mode or 'direct'}")
    print(json.dumps(health, indent=2, ensure_ascii=False))
    return 0


def cmd_info(args) -> int:
    name, _, client = client_for(args)
    info = client.get_json("/info")
    print(f"# {name} (via {client.last_mode or 'direct'})")
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def parse_region(value: str) -> tuple[int, int, int, int]:
    """``x,y,w,h`` in screen pixels; a clear error, never a guess."""
    parts = [p.strip() for p in value.replace(" ", ",").split(",") if p.strip()]
    try:
        x, y, w, h = (int(p) for p in parts)
    except (ValueError, TypeError):
        raise BridgeError(
            f"Cannot understand --region {value!r}: expected x,y,w,h in "
            "screen pixels, e.g. --region 100,200,600,400") from None
    if w <= 0 or h <= 0:
        raise BridgeError(f"--region {value!r}: width and height must be "
                          "positive")
    return x, y, w, h


def cmd_screenshot(args) -> int:
    name, _, client = client_for(args)
    query = {}
    region = parse_region(args.region) if getattr(args, "region", None) else None
    if region:
        query["region"] = ",".join(str(n) for n in region)
    if getattr(args, "preview", False):
        query["preview"] = "1"
    if args.max_width:
        query["max_width"] = args.max_width
    path = "/screenshot" + ("?" + urllib.parse.urlencode(query) if query else "")
    _, headers, data = client.request("GET", path)
    if not data.startswith(b"\x89PNG"):
        raise BridgeError(f"The PC sent {len(data)} bytes that are not a PNG.")

    out = Path(args.output).expanduser() if args.output else Path(
        time.strftime("bridge-screenshot-%Y%m%d-%H%M%S.png"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)

    def header(key, default=None):
        value = headers.get(key)
        return int(value) if value is not None else default

    meta = {
        "device": name,
        "taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "screen_width": header("x-screen-width"),
        "screen_height": header("x-screen-height"),
        "screen_x": header("x-screen-x", 0),
        "screen_y": header("x-screen-y", 0),
        "image_width": header("x-image-width"),
        "image_height": header("x-image-height"),
    }
    # A region shot must map back to the region, not the whole screen.
    # The protocol: X-Screen-* always describe the whole virtual screen,
    # X-Region-* (region shots only) the rectangle actually sent, after
    # clipping, and X-Image-Origin-* where the image's top-left sits.
    # So X-Region-* win for the mapping; the full screen is kept aside.
    if header("x-region-width") is not None:
        meta["full_screen"] = {k: meta[k] for k in
                               ("screen_width", "screen_height",
                                "screen_x", "screen_y")}
        meta["screen_width"] = header("x-region-width")
        meta["screen_height"] = header("x-region-height")
        meta["screen_x"] = header("x-region-x", 0)
        meta["screen_y"] = header("x-region-y", 0)
    if region:
        meta["region"] = list(region)
    if getattr(args, "preview", False):
        meta["preview"] = True
    if None in (meta["screen_width"], meta["screen_height"],
                meta["image_width"], meta["image_height"]):
        print(f"Saved {out} ({len(data)} bytes), but the agent sent no "
              "size headers, so no sidecar was written and --from-image "
              "cannot be used for this shot.")
        return 0
    meta["scale"] = meta["screen_width"] / meta["image_width"]
    sidecar_path(out).write_text(json.dumps(meta, indent=2) + "\n",
                                 encoding="utf-8")
    # One line: an AI reads this, and the sidecar holds the rest.
    # Click what you see with:  bridge.py click --from-image FILE <x> <y>
    print(f"{out} image {meta['image_width']}x{meta['image_height']} "
          f"of {meta['screen_width']}x{meta['screen_height']} "
          f"at ({meta['screen_x']},{meta['screen_y']}) "
          f"scale {meta['scale']:.4g}")
    return 0


def _button(args) -> str:
    if getattr(args, "right", False):
        return "right"
    if getattr(args, "middle", False):
        return "middle"
    return "left"


def cmd_click(args) -> int:
    _, _, client = client_for(args)
    (x, y), = coords(args, (args.x, args.y))
    count = 2 if args.double else args.count
    client.post_json("/mouse/click", {"x": x, "y": y,
                                      "button": _button(args), "count": count})
    print(f"Clicked {_button(args)} x{count} at screen ({x}, {y})")
    return 0


def cmd_move(args) -> int:
    _, _, client = client_for(args)
    (x, y), = coords(args, (args.x, args.y))
    client.post_json("/mouse/move", {"x": x, "y": y})
    print(f"Moved to screen ({x}, {y})")
    return 0


def cmd_scroll(args) -> int:
    _, _, client = client_for(args)
    (x, y), = coords(args, (args.x, args.y))
    client.post_json("/mouse/scroll", {"x": x, "y": y, "amount": args.amount})
    direction = "down" if args.amount > 0 else "up"
    print(f"Scrolled {direction} {abs(args.amount)} notch(es) at ({x}, {y})")
    return 0


def cmd_drag(args) -> int:
    _, _, client = client_for(args)
    (x1, y1), (x2, y2) = coords(args, (args.x1, args.y1), (args.x2, args.y2))
    client.post_json("/mouse/drag", {"x1": x1, "y1": y1, "x2": x2, "y2": y2,
                                     "button": _button(args)})
    print(f"Dragged ({x1}, {y1}) -> ({x2}, {y2})")
    return 0


def cmd_type(args) -> int:
    _, _, client = client_for(args)
    text = " ".join(args.text)
    client.post_json("/keyboard/type", {"text": text})
    print(f"Typed {len(text)} character(s)")  # never echo the text itself
    return 0


def cmd_key(args) -> int:
    _, _, client = client_for(args)
    modifiers = [m for m in ("ctrl", "shift", "alt", "win")
                 if getattr(args, m)]
    client.post_json("/keyboard/key", {"key": args.key.lower(),
                                       "modifiers": modifiers})
    print("Pressed " + "+".join(modifiers + [args.key.lower()]))
    return 0


def cmd_open(args) -> int:
    _, _, client = client_for(args)
    target = " ".join(args.target)
    client.post_json("/open", {"target": target})
    print(f"Opened {target}")
    return 0


def cmd_ls(args) -> int:
    _, _, client = client_for(args)
    path = "/files"
    if args.path:
        path += "?" + urllib.parse.urlencode({"path": args.path})
    result = client.get_json(path)
    print(result.get("path", args.path or "(home)"))
    entries = result.get("entries") or []
    for entry in sorted(entries, key=lambda e: (not e.get("is_dir"),
                                                str(e.get("name", "")).lower())):
        if entry.get("is_dir"):
            print(f"  [dir]  {entry.get('name')}\\")
        else:
            size = entry.get("size")
            shown = f"{size:>12,}" if isinstance(size, int) else " " * 12
            print(f"  {shown}  {entry.get('name')}"
                  + (f"   {entry['modified']}" if entry.get("modified") else ""))
    print(f"({len(entries)} entries)")
    return 0


def cmd_download(args) -> int:
    _, _, client = client_for(args)
    local = Path(args.local).expanduser()
    if local.is_dir():
        # Windows paths use backslashes; take the last component either way.
        local = local / args.remote.replace("\\", "/").rstrip("/").split("/")[-1]
    _, _, data = client.request(
        "GET", "/files/download?" + urllib.parse.urlencode({"path": args.remote}))
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(data)
    print(f"Downloaded {args.remote} -> {local} ({len(data):,} bytes)")
    return 0


def cmd_upload(args) -> int:
    local = Path(args.local).expanduser()
    if not local.is_file():
        raise BridgeError(f"No such local file: {local}")
    size = local.stat().st_size
    if size > MAX_FILE_BYTES:
        raise BridgeError(f"{local} is {size:,} bytes; the limit is 100 MB.")
    _, _, client = client_for(args)
    query = {"path": args.remote}
    if args.overwrite:
        query["overwrite"] = "1"
    client.request("POST", "/files/upload?" + urllib.parse.urlencode(query),
                   body=local.read_bytes(),
                   content_type="application/octet-stream")
    print(f"Uploaded {local} -> {args.remote} ({size:,} bytes)")
    return 0


def cmd_run(args) -> int:
    name, device, _ = client_for(args)
    if not args.timeout:
        args.timeout = args.command_timeout + 15  # outlive the command
    client = make_client(args, device)
    result = client.post_json("/command", {
        "command": " ".join(args.command),
        "timeout": args.command_timeout,
        "cwd": args.cwd,
    })
    if result.get("stdout"):
        sys.stdout.write(result["stdout"])
        if not result["stdout"].endswith("\n"):
            sys.stdout.write("\n")
    if result.get("stderr"):
        sys.stderr.write(result["stderr"])
        if not result["stderr"].endswith("\n"):
            sys.stderr.write("\n")
    code = result.get("exit_code")
    print(f"# {name}: exit code {code}", file=sys.stderr)
    return int(code) if isinstance(code, int) and 0 <= code <= 125 else (
        0 if code == 0 else 1)


def cmd_log(args) -> int:
    _, _, client = client_for(args)
    result = client.get_json("/log?" + urllib.parse.urlencode(
        {"lines": args.lines}))
    entries = result if isinstance(result, list) else (
        result.get("entries") or result.get("log") or result.get("lines")
        or [])
    if not entries:
        print(json.dumps(result, indent=2, ensure_ascii=False)
              if result else "(log is empty)")
        return 0
    for entry in entries:
        print(entry if isinstance(entry, str)
              else json.dumps(entry, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------
# Token-efficient commands (0.3.0): look with text, act by name, let the
# PC do the waiting, and send many actions in one call.
#
# Output rule for everything below: the server's own short text exactly
# as sent, or one line of compact JSON.  No headings, no commentary, no
# "successfully" -- the reader is usually an AI paying per token.
# --------------------------------------------------------------------------

_UI_HASH = re.compile(r"^(?:#\s*ui|unchanged)\s+(\S+)", re.MULTILINE)


def _emit(text: str) -> None:
    """Print server text verbatim, with exactly one trailing newline."""
    sys.stdout.write(text if text.endswith("\n") or not text else text + "\n")


def _compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _print_result(result) -> None:
    """One line of compact JSON, plus any UI text as real text.

    A UI tree escaped inside JSON (``\\n`` everywhere) costs more tokens
    and reads worse than the tree itself, so a multi-line ``ui``/``text``
    field is printed after the JSON, verbatim.
    """
    if not isinstance(result, dict):
        print(_compact(result))
        return
    result = dict(result)
    blocks = []
    for key in ("ui", "text", "observation"):
        value = result.get(key)
        if isinstance(value, str) and "\n" in value:
            blocks.append(result.pop(key))
    if result:
        print(_compact(result))
    for block in blocks:
        _emit(block)


# -- remembering the last UI hash -----------------------------------------
# One small file beside the profiles: {"<device>|<query>": "<hash>"}.
# A hash is not a secret and losing the file costs one full UI fetch, so
# every failure here is silent.  The query is part of the key on purpose:
# the hash of the active window must never be offered as the hash of all
# windows, or a real change could be answered "unchanged".

def _hashes_path() -> Path:
    return profiles_path().parent / "ui-hashes.json"


def _remembered_hash(key: str) -> str | None:
    try:
        return json.loads(_hashes_path().read_text(encoding="utf-8-sig")).get(key)
    except (OSError, json.JSONDecodeError, AttributeError):
        return None


def _remember_hash(key: str, value: str | None) -> None:
    if not value:
        return
    try:
        path = _hashes_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, json.JSONDecodeError):
            data = {}
        if data.get(key) == value:
            return
        data[key] = value
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    except OSError:
        pass  # a read-only config must not break the command


def _hash_in(text: str) -> str | None:
    match = _UI_HASH.search(text or "")
    return match.group(1) if match else None


def cmd_ui(args) -> int:
    name, _, client = client_for(args)
    scope = "all" if args.all else "active"
    query = {"scope": scope, "max": args.max,
             "interactive": "1" if args.interactive else "0",
             "format": "json" if args.json else "text"}
    key = f"{name}|ui|{scope}|{args.max}|{query['interactive']}"
    since = args.since
    if since == "auto":
        since = _remembered_hash(key)   # nothing remembered: just fetch
    if since:
        query["since"] = since
    _, body = client.get_text("/ui?" + urllib.parse.urlencode(query))
    found = _hash_in(body)
    if found is None and args.json:
        try:
            payload = json.loads(body)
            found = payload.get("hash") or payload.get("ui_hash")
        except (json.JSONDecodeError, AttributeError):
            pass
    _remember_hash(key, found if isinstance(found, str) else None)
    _emit(body)
    return 0


def cmd_observe(args) -> int:
    _, _, client = client_for(args)
    _, body = client.get_text("/observe?" + urllib.parse.urlencode(
        {"max_chars": args.max_chars}))
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        _emit(body)                     # plain UI text
        return 0
    if isinstance(payload, dict) and isinstance(payload.get("text"), str):
        # The tree already says what it is ("# ui <hash> ..."); a JSON
        # wrapper around it would only add tokens.
        _emit(payload["text"])
    else:
        _print_result(payload)          # e.g. {"mode":"screenshot-needed",...}
    return 0


def cmd_text(args) -> int:
    _, _, client = client_for(args)
    _, body = client.get_text("/text?" + urllib.parse.urlencode(
        {"scope": "all" if args.all else "active",
         "max_chars": args.max_chars}))
    _emit(body)
    return 0


def cmd_click_name(args) -> int:
    _, _, client = client_for(args)
    payload = {"name": " ".join(args.name),
               "scope": "all" if args.all else "active"}
    if args.role:
        payload["role"] = args.role
    _print_result(client.post_json("/ui/click", payload))
    return 0


def cmd_click_id(args) -> int:
    _, _, client = client_for(args)
    _print_result(client.post_json("/ui/click", {"id": args.id}))
    return 0


def cmd_changes(args) -> int:
    _, _, client = client_for(args)
    _print_result(client.get_json("/screen/changes"))
    return 0


def cmd_wait(args) -> int:
    # --timeout here is how long the PC waits; the HTTP request must
    # outlive it, or the client would hang up on its own wait.
    wait_for = args.timeout
    args.timeout = wait_for + 15
    _, _, client = client_for(args)
    if args.changed:
        payload = {"changed": True}
    elif args.text:
        payload = {"text": args.text}
    elif args.window:
        payload = {"window": args.window}
    else:
        payload = {"element": args.element}
    payload["timeout"] = int(wait_for) if float(wait_for).is_integer() \
        else wait_for
    result = client.post_json("/wait", payload)
    _print_result(result)
    # Not found is a real answer, printed above -- and a non-zero exit,
    # so `wait --text Done && next-step` does the obvious thing.
    return 0 if isinstance(result, dict) and result.get("found") else 1


def _batch_request_timeout(actions: list) -> float:
    """Outlive the waits and sleeps inside the batch, plus room to work."""
    total = 30.0
    for action in actions:
        if not isinstance(action, dict):
            continue
        if action.get("do") == "wait":
            total += float(action.get("timeout") or 30)
        elif action.get("do") == "sleep":
            total += float(action.get("seconds") or action.get("timeout")
                           or 0) + float(action.get("ms") or 0) / 1000
    return total


def cmd_batch(args) -> int:
    if args.json:
        raw, where = args.json, "--json"
    elif args.file and args.file != "-":
        path = Path(args.file).expanduser()
        try:
            raw, where = path.read_text(encoding="utf-8-sig"), str(path)
        except OSError as exc:
            raise BridgeError(f"Cannot read batch file {path}: {exc}") from exc
    else:
        raw, where = sys.stdin.read(), "stdin"
    try:
        # A BOM can ride in on stdin/--json too (0.4.2); files are read
        # utf-8-sig above.
        payload = json.loads(raw.removeprefix("\ufeff"))
    except json.JSONDecodeError as exc:
        raise BridgeError(
            f"Batch from {where} is not JSON ({exc}). Expected a list like "
            '[{"do":"click","name":"Yes"},{"do":"wait","text":"Done"}] '
            'or {"actions":[...],"return":"ui"}') from None
    if isinstance(payload, list):
        payload = {"actions": payload}
    if not isinstance(payload, dict) or not isinstance(
            payload.get("actions"), list) or not payload["actions"]:
        raise BridgeError(
            f"Batch from {where} has no actions. Expected a non-empty list "
            'of {"do": ...} steps, or {"actions":[...]}')
    if args.return_mode:
        payload["return"] = args.return_mode
    payload.setdefault("return", "ui")
    if args.continue_on_error:
        payload["stop_on_error"] = False
    else:
        payload.setdefault("stop_on_error", True)

    if not args.timeout:
        args.timeout = _batch_request_timeout(payload["actions"])
    _, _, client = client_for(args)
    result = client.post_json("/actions", payload)
    _print_result(result)
    if isinstance(result, dict) and (
            result.get("ok") is False or result.get("error")
            or any(isinstance(step, dict)
                   and (step.get("ok") is False or step.get("error"))
                   for step in result.get("results") or [])):
        return 1
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    base = argparse.ArgumentParser(add_help=False)
    base.add_argument("--device", metavar="NAME",
                      help="paired PC to use (default: the remembered one)")
    base.add_argument("--proxy", metavar="URL",
                      help="HTTP CONNECT proxy, e.g. http://host:3130. "
                           "Normally unnecessary: direct is tried first, "
                           "then the tailnet proxy derived from HTTPS_PROXY")
    base.add_argument("--no-proxy", action="store_true",
                      help="direct connection only, never a proxy")
    common = argparse.ArgumentParser(add_help=False, parents=[base])
    common.add_argument("--timeout", type=float, metavar="SECONDS",
                        help="request timeout (default 30)")

    from_image = argparse.ArgumentParser(add_help=False)
    from_image.add_argument(
        "--from-image", metavar="SHOT.PNG",
        help="coordinates are pixels in this screenshot image, not screen "
             "pixels; converted using SHOT.PNG.json (written by "
             "'screenshot'). This is the easy, exact way to click what "
             "you see")

    parser = argparse.ArgumentParser(
        prog="bridge.py",
        description="Techseba Bridge client: control your own paired "
                    "Windows PC over Tailscale. No proxy, tunnel or "
                    "forwarder to set up by hand -- direct is tried first, "
                    "and on a VM that only reaches the tailnet through a "
                    "proxy, the tailnet proxy is derived automatically "
                    "from HTTPS_PROXY (port 3130, or "
                    "TECHSEBA_BRIDGE_PROXY_PORT).",
        epilog="Typical first run:\n"
               "  bridge.py pair pc2 100.101.102.103 K7QX-4M2P\n"
               "  bridge.py info\n"
               "Cheap way to work (an AI pays per token -- docs/AI-GUIDE.md):\n"
               "  bridge.py observe                 # UI as short text\n"
               "  bridge.py click-name \"Yes\"        # no coordinates\n"
               "  bridge.py wait --text Done        # the PC waits\n"
               "  bridge.py ui --since              # 'unchanged' if still\n"
               "  bridge.py batch steps.json --return ui\n"
               "A picture only when text cannot answer, smallest first:\n"
               "  bridge.py screenshot --preview -o shot.png\n"
               "  bridge.py screenshot --region 100,200,600,400 -o part.png\n"
               "  bridge.py click --from-image shot.png 412 288\n",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version=f"techseba-bridge client {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("pair", parents=[common],
                       help="pair with a PC using the code on its screen")
    p.add_argument("name", help="short name you choose, e.g. pc2")
    p.add_argument("host", help="Tailscale IP or name, optionally :port "
                                "(default port 8765)")
    p.add_argument("code", help="one-time code shown on the PC, e.g. K7QX-4M2P")
    # No assistant name is built in: the owner (or their assistant) may
    # pass one, and without it the PC simply sees "AI assistant".
    p.add_argument("--client-name", default="AI assistant",
                   help="name shown in the PC's window and log "
                        "(default: 'AI assistant')")
    p.add_argument("--no-default", action="store_true",
                   help="do not make this the default PC")
    p.set_defaults(func=cmd_pair)

    p = sub.add_parser("devices", parents=[common], help="list paired PCs")
    p.set_defaults(func=cmd_devices)
    p = sub.add_parser("use", parents=[common], help="make a PC the default")
    p.add_argument("name"); p.set_defaults(func=cmd_use)
    p = sub.add_parser("forget", parents=[common],
                       help="forget a PC locally (pair again on the PC to "
                            "really revoke)")
    p.add_argument("name"); p.set_defaults(func=cmd_forget)

    p = sub.add_parser("health", parents=[common],
                       help="is it reachable? (no auth; optional host "
                            "before pairing)")
    p.add_argument("host", nargs="?", help="host[:port]; default: paired PC")
    p.set_defaults(func=cmd_health)

    p = sub.add_parser("info", parents=[common],
                       help="hostname, screen, capabilities")
    p.set_defaults(func=cmd_info)

    # -- token-efficient: text first, pictures last ----------------------
    p = sub.add_parser("observe", parents=[common],
                       help="look at the screen cheaply: the UI as short "
                            "text, or screenshot-needed when text cannot "
                            "describe it. Start here")
    p.add_argument("--max-chars", type=int, default=3000, metavar="N")
    p.set_defaults(func=cmd_observe)

    p = sub.add_parser("ui", parents=[common],
                       help="windows and elements as short text, with ids "
                            "(e12), names and positions")
    p.add_argument("--all", action="store_true",
                   help="all windows (default: the active one)")
    p.add_argument("--interactive", action="store_true",
                   help="only things that can be clicked or typed into")
    p.add_argument("--max", type=int, default=200, metavar="N",
                   help="at most this many elements (default 200)")
    p.add_argument("--json", action="store_true",
                   help="JSON instead of the shorter text")
    p.add_argument("--since", nargs="?", const="auto", metavar="HASH",
                   help="answer 'unchanged <hash>' if the UI still has "
                        "this hash. With no value (or 'auto') the hash "
                        "remembered from your last look at the same view "
                        "is used")
    p.set_defaults(func=cmd_ui)

    p = sub.add_parser("text", parents=[common],
                       help="the readable text on screen, plain")
    p.add_argument("--all", action="store_true",
                   help="all windows (default: the active one)")
    p.add_argument("--max-chars", type=int, default=4000, metavar="N")
    p.set_defaults(func=cmd_text)

    p = sub.add_parser("click-name", parents=[common],
                       help="click an element by its name, e.g. "
                            "click-name \"Yes\" -- no coordinates")
    p.add_argument("name", nargs="+", help="element name, as shown by ui")
    p.add_argument("--role", metavar="ROLE",
                   help="button, link, edit, ... when a name matches "
                        "several things")
    p.add_argument("--all", action="store_true",
                   help="search all windows (default: the active one)")
    p.set_defaults(func=cmd_click_name)

    p = sub.add_parser("click-id", parents=[common],
                       help="click an element id from ui/observe, e.g. e12")
    p.add_argument("id")
    p.set_defaults(func=cmd_click_id)

    p = sub.add_parser("changes", parents=[common],
                       help="did the screen change since the last look? "
                            "Percent and regions, no picture")
    p.set_defaults(func=cmd_changes)

    p = sub.add_parser("wait", parents=[base],
                       help="let the PC wait for text / a window / an "
                            "element / any change, instead of polling "
                            "with screenshots. Exit 1 if it never came")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--text", metavar="TEXT", help="text appears on screen")
    what.add_argument("--window", metavar="TITLE", help="a window appears")
    what.add_argument("--element", metavar="NAME", help="an element appears")
    what.add_argument("--changed", action="store_true",
                      help="the screen changes at all")
    p.add_argument("--timeout", type=float, default=30, metavar="SECONDS",
                   help="how long the PC waits (default 30)")
    p.set_defaults(func=cmd_wait)

    p = sub.add_parser("batch", parents=[common],
                       help="many actions in one call, then one look. "
                            "JSON list of {\"do\":\"click\"|\"type\"|\"key\"|"
                            "\"scroll\"|\"move\"|\"drag\"|\"open\"|\"wait\"|"
                            "\"sleep\", ...}")
    p.add_argument("file", nargs="?",
                   help="JSON file; '-' or nothing reads stdin")
    p.add_argument("--json", metavar="JSON",
                   help="the JSON itself, instead of a file")
    p.add_argument("--return", dest="return_mode",
                   choices=("ui", "changes", "none"),
                   help="what to send back after the actions "
                        "(default ui, or whatever the JSON said)")
    p.add_argument("--continue-on-error", action="store_true",
                   help="keep going after a failed step "
                        "(default: stop there)")
    p.set_defaults(func=cmd_batch)

    p = sub.add_parser("screenshot", aliases=["shot"], parents=[common],
                       help="save a PNG + .json sidecar for --from-image. "
                            "The expensive way to look: try observe first, "
                            "then --preview or --region")
    p.add_argument("-o", "--output", metavar="FILE.PNG")
    p.add_argument("--region", metavar="X,Y,W,H",
                   help="only this rectangle of the screen, in screen "
                        "pixels -- usually all you need to read")
    p.add_argument("--preview", action="store_true",
                   help="small whole-screen picture: enough to see where "
                        "you are, far cheaper than full size")
    p.add_argument("--max-width", type=int, metavar="PX",
                   help="ask the PC to downscale to at most this width "
                        "(e.g. 1600); --from-image still clicks exactly")
    p.set_defaults(func=cmd_screenshot)

    p = sub.add_parser("click", parents=[common, from_image], help="click")
    p.add_argument("x", type=float); p.add_argument("y", type=float)
    p.add_argument("--right", action="store_true")
    p.add_argument("--middle", action="store_true")
    p.add_argument("--double", action="store_true")
    p.add_argument("--count", type=int, default=1)
    p.set_defaults(func=cmd_click)

    p = sub.add_parser("move", parents=[common, from_image],
                       help="move the mouse without clicking")
    p.add_argument("x", type=float); p.add_argument("y", type=float)
    p.set_defaults(func=cmd_move)

    p = sub.add_parser("scroll", parents=[common, from_image],
                       help="scroll at a point (positive amount = down, "
                            "in wheel notches)")
    p.add_argument("x", type=float); p.add_argument("y", type=float)
    p.add_argument("amount", type=int, help="notches; 3 = a few lines down, "
                                             "-3 = up")
    p.set_defaults(func=cmd_scroll)

    p = sub.add_parser("drag", parents=[common, from_image], help="drag")
    for arg in ("x1", "y1", "x2", "y2"):
        p.add_argument(arg, type=float)
    p.add_argument("--right", action="store_true")
    p.set_defaults(func=cmd_drag)

    p = sub.add_parser("type", parents=[common],
                       help="type Unicode text (Bengali included; the text "
                            "itself is never logged)")
    p.add_argument("text", nargs="+")
    p.set_defaults(func=cmd_type)

    p = sub.add_parser("key", parents=[common],
                       help="press a key: enter, tab, esc, space, f5, a, ...")
    p.add_argument("key")
    for mod in ("ctrl", "shift", "alt", "win"):
        p.add_argument(f"--{mod}", action="store_true")
    p.set_defaults(func=cmd_key)

    p = sub.add_parser("open", parents=[common],
                       help="open a URL, a path, or a program name")
    p.add_argument("target", nargs="+")
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("ls", parents=[common], help="list a folder on the PC")
    p.add_argument("path", nargs="?", help=r"e.g. C:\Users\Imran\Desktop "
                                           "(default: home)")
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("download", parents=[common],
                       help="download a file (max 100 MB)")
    p.add_argument("remote"); p.add_argument("local")
    p.set_defaults(func=cmd_download)

    p = sub.add_parser("upload", parents=[common],
                       help="upload a file (max 100 MB, never overwrites "
                            "unless asked)")
    p.add_argument("local"); p.add_argument("remote")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_upload)

    p = sub.add_parser("run", parents=[common],
                       help="run a command -- only if the owner enabled "
                            "commands on the PC (off by default)")
    p.add_argument("command", nargs="+")
    p.add_argument("--command-timeout", type=int, default=60, metavar="SECONDS")
    p.add_argument("--cwd", help="working folder on the PC")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("log", parents=[common],
                       help="recent audit log from the PC")
    p.add_argument("--lines", type=int, default=50)
    p.set_defaults(func=cmd_log)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BridgeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
