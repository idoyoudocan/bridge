"""Client tests against a mock agent and a mock HTTP CONNECT proxy.

Run:  python3 -m unittest tests.test_client -v     (from the repo root)
or:   python3 tests/test_client.py

No Windows, no Tailscale and no network beyond 127.0.0.1 are involved.
The mock implements docs/PROTOCOL.md shapes only; it is not the agent.
"""

import base64
import importlib.util
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIDGE = ROOT / "client" / "bridge.py"

_spec = importlib.util.spec_from_file_location("bridge", BRIDGE)
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)

TOKEN = "ab" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"fake-but-a-png-header"


class MockAgent(BaseHTTPRequestHandler):
    requests = []          # (method, path, headers dict, body bytes)
    commands_enabled = False
    pairing_open = True

    def log_message(self, *a):  # keep test output readable
        pass

    def _send(self, status, body, content_type="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _handle(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        type(self).requests.append(
            (method, self.path, dict(self.headers), body))
        parsed = urllib.parse.urlsplit(self.path)
        path, query = parsed.path, dict(urllib.parse.parse_qsl(parsed.query))

        if path == "/health":
            return self._send(200, {"name": "techseba-bridge",
                                    "version": "1.0.0", "paired": False,
                                    "pairing_open": type(self).pairing_open})
        if path == "/pair":
            payload = json.loads(body)
            if payload.get("code") != "K7QX-4M2P":
                return self._send(401, {"error": "wrong pairing code"})
            return self._send(200, {"token": TOKEN,
                                    "device": {"hostname": "IMRAN-PC2"}})
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._send(401, {"error": "unauthorized"})

        if path == "/info":
            return self._send(200, {"hostname": "IMRAN-PC2", "os": "Windows",
                                    "user": "Imran", "screen_width": 1920,
                                    "screen_height": 1080,
                                    "capabilities": ["screenshot", "mouse"],
                                    "commands_enabled": type(self).commands_enabled})
        if path == "/screenshot":
            # 1920x1080 screen, origin (-1920, 0) = second monitor on the
            # left, downscaled to 960x540: scale exactly 2.
            return self._send(200, PNG, "image/png", {
                "X-Screen-Width": "1920", "X-Screen-Height": "1080",
                "X-Screen-X": "-1920", "X-Screen-Y": "0",
                "X-Image-Width": "960", "X-Image-Height": "540"})
        if path == "/files":
            return self._send(200, {"path": query.get("path", r"C:\Users\Imran"),
                                    "entries": [
                                        {"name": "note.txt", "is_dir": False,
                                         "size": 12, "modified": "2026-12-20"},
                                        {"name": "Desktop", "is_dir": True,
                                         "size": None, "modified": None}]})
        if path == "/files/download":
            return self._send(200, b"file-bytes", "application/octet-stream")
        if path == "/files/upload":
            if query.get("overwrite") != "1" and "exists" in query.get("path", ""):
                return self._send(409, {"error": "file exists"})
            return self._send(200, {"ok": True})
        if path == "/command":
            if not type(self).commands_enabled:
                return self._send(403, {"error": "commands are disabled"})
            return self._send(200, {"exit_code": 3, "stdout": "hello\n",
                                    "stderr": "oops\n"})
        if path == "/log":
            return self._send(200, {"entries": [
                {"time": "2026-12-20T10:00:00", "action": "screenshot",
                 "peer": "100.64.0.2", "outcome": "ok"}]})
        if method == "POST":
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "no such endpoint"})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


class ConnectProxy(threading.Thread):
    """A tiny HTTP CONNECT proxy that records what it was asked to do."""

    def __init__(self, upstream_port):
        super().__init__(daemon=True)
        self.upstream_port = upstream_port
        self.seen = []       # raw request heads, for auth assertions
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]

    def run(self):
        while True:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,),
                             daemon=True).start()

    def _serve(self, client):
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = client.recv(4096)
            if not chunk:
                return client.close()
            head += chunk
        self.seen.append(head.decode("latin-1"))
        upstream = socket.create_connection(("127.0.0.1", self.upstream_port))
        client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")

        def pump(src, dst):
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        threading.Thread(target=pump, args=(upstream, client),
                         daemon=True).start()
        pump(client, upstream)


class ClientCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockAgent)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.proxy = ConnectProxy(cls.port)
        cls.proxy.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        MockAgent.requests = []
        MockAgent.commands_enabled = False
        MockAgent.pairing_open = True
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profiles = Path(self.tmp.name) / "cfg" / "profiles.json"
        self.env = {**os.environ,
                    "TECHSEBA_BRIDGE_PROFILES": str(self.profiles)}
        # The test machine may itself sit behind a proxy; tests that want
        # one say so explicitly.
        for key in ("HTTPS_PROXY", "https_proxy", "TECHSEBA_BRIDGE_PROXY",
                    "TECHSEBA_BRIDGE_PROXY_PORT"):
            self.env.pop(key, None)

    def run_cli(self, *argv, env=None):
        return subprocess.run([sys.executable, str(BRIDGE), *argv],
                              capture_output=True, text=True,
                              env=env or self.env, cwd=self.tmp.name)

    def pair(self, *extra):
        result = self.run_cli("pair", "pc2", f"127.0.0.1:{self.port}",
                              "k7qx-4m2p", *extra)  # lower case: normalised
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def sent(self, path):
        return [(m, h, b) for m, p, h, b in MockAgent.requests
                if urllib.parse.urlsplit(p).path == path]


class TestPairingAndProfiles(ClientCase):
    def test_pair_saves_0600_profile_and_never_prints_token(self):
        result = self.pair()
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        self.assertEqual(stat.S_IMODE(self.profiles.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.profiles.parent.stat().st_mode),
                         0o700)
        data = json.loads(self.profiles.read_text())
        self.assertEqual(data["default"], "pc2")
        self.assertEqual(data["devices"]["pc2"]["token"], TOKEN)
        self.assertEqual(data["devices"]["pc2"]["connection"], "direct")
        _, _, body = self.sent("/pair")[0]
        self.assertEqual(json.loads(body),
                         {"code": "K7QX-4M2P", "client_name": "AI assistant"})

    def test_pairing_closed_is_explained(self):
        MockAgent.pairing_open = False
        result = self.run_cli("pair", "pc2", f"127.0.0.1:{self.port}",
                              "K7QX-4M2P")
        self.assertEqual(result.returncode, 1)
        self.assertIn("pairing is not open", result.stderr)
        self.assertFalse(self.profiles.exists())

    def test_devices_and_default(self):
        self.pair()
        result = self.run_cli("devices")
        self.assertIn("* pc2", result.stdout)
        self.assertNotIn(TOKEN, result.stdout)
        self.assertEqual(self.run_cli("info").returncode, 0)  # default used
        _, headers, _ = self.sent("/info")[0]
        self.assertEqual(headers["Authorization"], f"Bearer {TOKEN}")

    def test_unreachable_hints(self):
        result = self.run_cli("health", "127.0.0.1:9", "--timeout", "2")
        self.assertEqual(result.returncode, 1)
        for hint in ("asleep", "Tailscale", "not running"):
            self.assertIn(hint, result.stderr)


class TestScreenshotCoordinates(ClientCase):
    def test_sidecar_and_click_from_image(self):
        self.pair()
        shot = Path(self.tmp.name) / "shot.png"
        result = self.run_cli("screenshot", "-o", str(shot),
                              "--max-width", "960")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("scale 2", result.stdout)
        meta = json.loads(Path(str(shot) + ".json").read_text())
        self.assertEqual((meta["screen_width"], meta["image_width"],
                          meta["screen_x"]), (1920, 960, -1920))
        self.assertIn("max_width=960", MockAgent.requests[-1][1])

        # Image pixel (100, 50) at scale 2, origin (-1920, 0):
        # screen = (-1920 + 200, 100) = (-1720, 100). No arithmetic for the AI.
        result = self.run_cli("click", "--from-image", str(shot), "100", "50",
                              "--right")
        self.assertEqual(result.returncode, 0, result.stderr)
        _, _, body = self.sent("/mouse/click")[0]
        self.assertEqual(json.loads(body),
                         {"x": -1720, "y": 100, "button": "right", "count": 1})

    def test_drag_and_scroll_convert_both_points(self):
        self.pair()
        shot = Path(self.tmp.name) / "s.png"
        self.run_cli("screenshot", "-o", str(shot))
        self.run_cli("drag", "--from-image", str(shot), "0", "0", "960", "540")
        _, _, body = self.sent("/mouse/drag")[0]
        self.assertEqual(json.loads(body),
                         {"x1": -1920, "y1": 0, "x2": 0, "y2": 1080,
                          "button": "left"})
        self.run_cli("scroll", "10", "20", "-3")
        _, _, body = self.sent("/mouse/scroll")[0]
        self.assertEqual(json.loads(body), {"x": 10, "y": 20, "amount": -3})

    def test_missing_sidecar_is_clear(self):
        self.pair()
        result = self.run_cli("click", "--from-image", "nope.png", "1", "2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("screenshot", result.stderr)


class TestActions(ClientCase):
    def test_type_bengali_not_echoed(self):
        self.pair()
        result = self.run_cli("type", "হ্যালো ইমরান")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("হ্যালো", result.stdout)
        _, _, body = self.sent("/keyboard/type")[0]
        self.assertEqual(json.loads(body.decode("utf-8"))["text"],
                         "হ্যালো ইমরান")

    def test_key_modifiers_and_open(self):
        self.pair()
        self.run_cli("key", "S", "--ctrl", "--shift")
        _, _, body = self.sent("/keyboard/key")[0]
        self.assertEqual(json.loads(body),
                         {"key": "s", "modifiers": ["ctrl", "shift"]})
        self.run_cli("open", "https://example.com")
        _, _, body = self.sent("/open")[0]
        self.assertEqual(json.loads(body)["target"], "https://example.com")

    def test_files(self):
        self.pair()
        result = self.run_cli("ls", r"C:\Users\Imran")
        self.assertIn("[dir]", result.stdout)
        self.assertIn("note.txt", result.stdout)

        local = Path(self.tmp.name) / "got.txt"
        self.run_cli("download", r"C:\Users\Imran\note.txt", str(local))
        self.assertEqual(local.read_bytes(), b"file-bytes")

        source = Path(self.tmp.name) / "up.bin"
        source.write_bytes(b"\x00\x01\x02")
        result = self.run_cli("upload", str(source), r"C:\exists.bin")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--overwrite", result.stderr)
        result = self.run_cli("upload", str(source), r"C:\exists.bin",
                              "--overwrite")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.sent("/files/upload")[-1][2], b"\x00\x01\x02")

    def test_run_disabled_then_enabled(self):
        self.pair()
        result = self.run_cli("run", "whoami")
        self.assertEqual(result.returncode, 1)
        self.assertIn("off on that PC", result.stderr)

        MockAgent.commands_enabled = True
        result = self.run_cli("run", "whoami", "--command-timeout", "5")
        self.assertEqual(result.returncode, 3)      # the PC's exit code
        self.assertIn("hello", result.stdout)
        self.assertIn("oops", result.stderr)
        _, _, body = self.sent("/command")[-1]
        self.assertEqual(json.loads(body),
                         {"command": "whoami", "timeout": 5, "cwd": None})

    def test_log(self):
        self.pair()
        result = self.run_cli("log", "--lines", "5")
        self.assertIn("screenshot", result.stdout)


class TestProxy(ClientCase):
    def test_explicit_connect_proxy_with_auth(self):
        proxy_url = f"http://user:s3cret@127.0.0.1:{self.proxy.port}"
        result = self.run_cli("pair", "pc2", f"127.0.0.1:{self.port}",
                              "K7QX-4M2P", "--proxy", proxy_url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("s3cret", result.stdout + result.stderr)
        heads = "\n".join(self.proxy.seen)
        self.assertIn(f"CONNECT 127.0.0.1:{self.port}", heads)
        expected = base64.b64encode(b"user:s3cret").decode()
        self.assertIn(f"Proxy-Authorization: Basic {expected}", heads)
        # Saved per device, because the user typed it themselves.
        data = json.loads(self.profiles.read_text())
        self.assertEqual(data["devices"]["pc2"]["proxy"], proxy_url)
        self.assertEqual(self.run_cli("info").returncode, 0)

    def test_derived_tailnet_proxy_defaults_to_3130(self):
        env = {"HTTPS_PROXY": "http://u:p%40ss@proxy.example:3128"}
        proxy = bridge.derived_tailnet_proxy("100.101.102.103", env)
        self.assertEqual((proxy.host, proxy.port, proxy.username,
                          proxy.password),
                         ("proxy.example", 3130, "u", "p@ss"))
        self.assertEqual(proxy.describe(), "proxy.example:3130")

        env["TECHSEBA_BRIDGE_PROXY_PORT"] = "9999"
        self.assertEqual(
            bridge.derived_tailnet_proxy("100.101.102.103", env).port, 9999)
        # Ordinary tailnet machine / non-tailnet target: no proxy at all.
        self.assertIsNone(bridge.derived_tailnet_proxy("100.101.102.103", {}))
        self.assertIsNone(bridge.derived_tailnet_proxy("192.168.1.5", env))
        self.assertIsNotNone(
            bridge.derived_tailnet_proxy("imran-pc.tail123.ts.net", env))

    def test_auto_falls_back_only_when_direct_cannot_connect(self):
        """Direct refused -> CONNECT tunnel; route remembered; no replay."""
        client = bridge.Client("100.101.102.103", self.port, token=TOKEN,
                               timeout=5)
        auto = bridge.Proxy("127.0.0.1", self.proxy.port)
        original = bridge.derived_tailnet_proxy
        bridge.derived_tailnet_proxy = lambda host, environ=None: auto
        real_connect = client._connect
        attempts = []

        def flaky(mode, proxy, timeout):
            attempts.append(mode)
            if mode == "direct":
                raise ConnectionRefusedError("no route from this VM")
            return real_connect(mode, proxy, timeout)

        client._connect = flaky
        modes = []
        client.on_mode = modes.append
        try:
            health = client.get_json("/health", auth=False)
        finally:
            bridge.derived_tailnet_proxy = original
        self.assertEqual(health["name"], "techseba-bridge")
        self.assertEqual(attempts, ["direct", "proxy-auto"])
        self.assertEqual(modes, ["proxy-auto"])
        # The proxy was asked for the real tailnet address, not localhost.
        self.assertIn(f"CONNECT 100.101.102.103:{self.port}",
                      "\n".join(self.proxy.seen))

    def test_remembered_route_is_tried_first(self):
        client = bridge.Client("100.101.102.103", 8765,
                               preferred_mode="proxy-auto")
        original = bridge.derived_tailnet_proxy
        bridge.derived_tailnet_proxy = lambda h, environ=None: bridge.Proxy(
            "127.0.0.1", 3130)
        try:
            self.assertEqual([m for m, _ in client._attempts()],
                             ["proxy-auto", "direct"])
            client.preferred_mode = None
            self.assertEqual([m for m, _ in client._attempts()],
                             ["direct", "proxy-auto"])
            client.proxy_disabled = True
            self.assertEqual([m for m, _ in client._attempts()], ["direct"])
        finally:
            bridge.derived_tailnet_proxy = original

    def test_host_parsing(self):
        self.assertEqual(bridge.parse_host("100.1.2.3"), ("100.1.2.3", 8765))
        self.assertEqual(bridge.parse_host("http://100.1.2.3:9000/"),
                         ("100.1.2.3", 9000))
        self.assertEqual(bridge.parse_host("imran-pc"), ("imran-pc", 8765))


if __name__ == "__main__":
    unittest.main(verbosity=2)
