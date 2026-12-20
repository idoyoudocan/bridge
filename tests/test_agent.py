#!/usr/bin/env python3
"""Tests for the Techseba Bridge agent.

Everything here runs on Linux (or anywhere) against the fake backend over
real HTTP on 127.0.0.1 with an ephemeral port.  What this cannot prove is
the Windows backend itself -- GDI capture, SendInput, os.startfile -- which
needs a real Windows PC; the Win32 structure layouts and the Unicode code
units that backend sends ARE pinned down here.

Run:  python3 -m unittest discover -s tests -v
"""

import ctypes
import http.client
import json
import struct
import sys
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))
import techseba_bridge_agent as bridge  # noqa: E402


class RunningAgent:
    """An agent + fake backend serving on 127.0.0.1:<ephemeral>."""

    def __init__(self, allow_commands=False, config=None, backend=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state_dir = self.root / "state"
        self.state_dir.mkdir()
        if config is not None:
            (self.state_dir / "config.json").write_text(json.dumps(config))
        self.backend = backend if backend is not None else bridge.FakeBackend()
        self.agent = bridge.Agent(self.state_dir, self.backend,
                                  allow_commands=allow_commands, quiet=True)
        self.server = bridge.create_server("127.0.0.1", 0, self.agent)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.token = None

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, token="current", headers=None,
                raw=None):
        payload, hdrs = raw, dict(headers or {})
        if body is not None:
            payload = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        if token == "current":
            token = self.token
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=payload, headers=hdrs)
            response = conn.getresponse()
            data = response.read()
            return response.status, dict(response.getheaders()), data
        finally:
            conn.close()

    def json(self, method, path, **kwargs):
        status, headers, data = self.request(method, path, **kwargs)
        return status, headers, json.loads(data.decode()) if data else {}

    def pair(self):
        code = self.agent.open_pairing()
        status, _, payload = self.json("POST", "/pair", token=None,
                                       body={"code": code, "client_name": "AI assistant"})
        assert status == 200, payload
        self.token = payload["token"]
        return payload


class AgentTestCase(unittest.TestCase):
    allow_commands = False
    config = None
    pair_first = True

    def setUp(self):
        self.r = RunningAgent(allow_commands=self.allow_commands, config=self.config)
        self.addCleanup(self.r.close)
        if self.pair_first:
            self.r.pair()


# --------------------------------------------------------------------------
# Network rules: the agent must never be reachable from the wrong place
# --------------------------------------------------------------------------

class TestNetworkRules(unittest.TestCase):
    def test_tailscale_range(self):
        for good in ("100.64.0.1", "100.100.5.5", "100.127.255.254"):
            self.assertTrue(bridge.is_tailscale_ip(good), good)
        for bad in ("100.63.255.255", "100.128.0.1", "192.168.1.5", "10.0.0.1",
                    "8.8.8.8", "127.0.0.1", "0.0.0.0", "::1", "nonsense", ""):
            self.assertFalse(bridge.is_tailscale_ip(bad), bad)

    def test_bind_gate(self):
        self.assertTrue(bridge.check_bind_address("127.0.0.1"))    # localhost mode
        self.assertFalse(bridge.check_bind_address("100.101.2.3"))
        for refused in ("0.0.0.0", "192.168.1.5", "10.0.0.2", "203.0.113.9", ""):
            with self.assertRaises(ValueError, msg=refused):
                bridge.check_bind_address(refused)

    def test_server_refuses_to_bind_anywhere_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = bridge.Agent(Path(tmp), bridge.FakeBackend(), quiet=True)
            for refused in ("0.0.0.0", "192.168.1.5"):
                with self.assertRaises(ValueError, msg=refused):
                    bridge.create_server(refused, 0, agent)

    def test_peer_rules(self):
        self.assertTrue(bridge.peer_allowed("100.99.1.2", localhost_mode=False))
        self.assertFalse(bridge.peer_allowed("192.168.1.5", localhost_mode=False))
        self.assertFalse(bridge.peer_allowed("127.0.0.1", localhost_mode=False))
        self.assertTrue(bridge.peer_allowed("127.0.0.1", localhost_mode=True))
        self.assertFalse(bridge.peer_allowed("100.99.1.2", localhost_mode=True))


# --------------------------------------------------------------------------
# Win32 layouts and Unicode (testable without Windows, vital on it)
# --------------------------------------------------------------------------

class TestWin32Layouts(unittest.TestCase):
    def test_sendinput_struct_sizes(self):
        if ctypes.sizeof(ctypes.c_size_t) == 8:      # 64-bit Windows/Linux
            self.assertEqual(ctypes.sizeof(bridge.INPUT), 40)
            self.assertEqual(ctypes.sizeof(bridge.MOUSEINPUT), 32)
            self.assertEqual(ctypes.sizeof(bridge.KEYBDINPUT), 24)
        else:                                        # 32-bit
            self.assertEqual(ctypes.sizeof(bridge.INPUT), 28)
            self.assertEqual(ctypes.sizeof(bridge.MOUSEINPUT), 24)
            self.assertEqual(ctypes.sizeof(bridge.KEYBDINPUT), 16)
        self.assertEqual(ctypes.sizeof(bridge.BITMAPINFOHEADER), 40)

    def test_keyboard_input_fields(self):
        item = bridge._keyboard_input(scan=0x09AE, flags=0x0004)
        self.assertEqual(item.type, 1)
        self.assertEqual(item.u.ki.wVk, 0)
        self.assertEqual(item.u.ki.wScan, 0x09AE)   # Bengali ঠ
        self.assertEqual(item.u.ki.dwFlags, 0x0004)

    def test_utf16_bengali_and_surrogate_pair(self):
        # "ঠিক আছে" is all in the BMP: one code unit per character,
        # combining marks included.
        text = "ঠিক আছে"
        self.assertEqual(bridge.utf16_code_units(text), [ord(c) for c in text])
        # An astral character becomes a high+low surrogate pair.
        self.assertEqual(bridge.utf16_code_units("\U0001F600"), [0xD83D, 0xDE00])
        self.assertEqual(bridge.utf16_code_units(""), [])

    def test_key_vocabulary(self):
        self.assertEqual(bridge.normalise_key("Enter"), "enter")
        self.assertEqual(bridge.normalise_key("page down"), "pagedown")
        self.assertEqual(bridge.normalise_key("F5"), "f5")
        self.assertEqual(bridge.normalise_key("a"), "a")
        self.assertEqual(bridge.normalise_key("-"), "-")
        self.assertEqual(bridge.normalise_modifiers(["Ctrl", "SHIFT", "ctrl"]),
                         ["ctrl", "shift"])
        with self.assertRaises(bridge.ApiError):
            bridge.normalise_key("banana")
        with self.assertRaises(bridge.ApiError):
            bridge.normalise_modifiers(["hyper"])


class TestPng(unittest.TestCase):
    def test_png_is_real_and_decodable(self):
        width, height, png = bridge.screenshot_png(
            4, 2, bytes([0, 0, 255, 255] * 8), None)   # BGRA red
        self.assertEqual((width, height), (4, 2))
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        # Walk the chunks, inflate IDAT, check the pixels came out RGB red.
        pos, idat, ihdr = 8, b"", None
        while pos < len(png):
            size = struct.unpack(">I", png[pos:pos + 4])[0]
            kind = png[pos + 4:pos + 8]
            data = png[pos + 8:pos + 8 + size]
            self.assertEqual(struct.unpack(">I", png[pos + 8 + size:pos + 12 + size])[0],
                             zlib.crc32(kind + data) & 0xFFFFFFFF)
            if kind == b"IHDR":
                ihdr = struct.unpack(">IIBBBBB", data)
            if kind == b"IDAT":
                idat += data
            pos += 12 + size
        self.assertEqual(ihdr[:4], (4, 2, 8, 2))
        self.assertEqual(zlib.decompress(idat),
                         (b"\x00" + b"\xff\x00\x00" * 4) * 2)

    def test_downscale_keeps_aspect_and_never_upscales(self):
        w, h, _ = bridge.downscale_bgra(1920, 1080, bytes(1920 * 1080 * 4), 1600)
        self.assertEqual((w, h), (1600, 900))
        w, h, _ = bridge.downscale_bgra(800, 600, bytes(800 * 600 * 4), 1600)
        self.assertEqual((w, h), (800, 600))


# --------------------------------------------------------------------------
# Pairing and auth
# --------------------------------------------------------------------------

class TestPairing(AgentTestCase):
    pair_first = False

    def test_health_before_auth_hides_device(self):
        status, _, payload = self.r.json("GET", "/health", token=None)
        self.assertEqual(status, 200)
        self.assertEqual(set(payload), {"name", "version", "paired", "pairing_open"})
        self.assertFalse(payload["paired"])

    def test_pairing_success_stores_only_the_hash(self):
        payload = self.r.pair()
        token = payload["token"]
        self.assertEqual(len(token), 64)
        int(token, 16)                                   # hex
        self.assertEqual(payload["device"]["name"], "techseba-bridge")
        on_disk = (self.r.state_dir / "state.json").read_text()
        self.assertNotIn(token, on_disk)
        self.assertIn("token_sha256", on_disk)
        # The code was one-time: pairing is closed now.
        status, _, payload = self.r.json("GET", "/health", token=None)
        self.assertTrue(payload["paired"])
        self.assertFalse(payload["pairing_open"])
        status, _, _ = self.r.json("POST", "/pair", token=None,
                                   body={"code": "AAAA-AAAA"})
        self.assertEqual(status, 403)

    def test_code_is_forgiving_about_case_and_hyphen(self):
        code = self.r.agent.open_pairing()
        status, _, payload = self.r.json(
            "POST", "/pair", token=None,
            body={"code": code.replace("-", " ").lower(), "client_name": "AI assistant"})
        self.assertEqual(status, 200, payload)

    def test_wrong_code_then_attempts_exhausted(self):
        self.r.agent.open_pairing()
        for attempt in range(4):
            status, _, payload = self.r.json("POST", "/pair", token=None,
                                             body={"code": "ZZZZ-ZZZZ"})
            self.assertEqual(status, 401, (attempt, payload))
        status, _, _ = self.r.json("POST", "/pair", token=None,
                                   body={"code": "ZZZZ-ZZZZ"})
        self.assertEqual(status, 429)                    # 5th try closes it
        self.assertFalse(self.r.agent.pairing_open)
        status, _, _ = self.r.json("POST", "/pair", token=None,
                                   body={"code": "ZZZZ-ZZZZ"})
        self.assertEqual(status, 403)

    def test_expired_code(self):
        code = self.r.agent.open_pairing()
        self.r.agent._pairing_expires = time.time() - 1
        status, _, _ = self.r.json("POST", "/pair", token=None, body={"code": code})
        self.assertEqual(status, 403)

    def test_repairing_revokes_the_old_client(self):
        self.r.pair()
        old = self.r.token
        self.r.pair()
        self.assertNotEqual(old, self.r.token)
        status, _, _ = self.r.json("GET", "/info", token=old)
        self.assertEqual(status, 401)
        status, _, _ = self.r.json("GET", "/info")
        self.assertEqual(status, 200)


class TestAuth(AgentTestCase):
    def test_everything_except_health_needs_the_token(self):
        for method, path in [("GET", "/info"), ("GET", "/screenshot"),
                             ("POST", "/mouse/click"), ("POST", "/keyboard/type"),
                             ("GET", "/files"), ("POST", "/command"), ("GET", "/log")]:
            for token in (None, "0" * 64, "not-a-token"):
                status, _, payload = self.r.json(method, path, token=token, body={})
                self.assertEqual(status, 401, (method, path, token, payload))
                self.assertIn("error", payload)

    def test_unknown_endpoint_is_404_after_auth(self):
        status, _, _ = self.r.json("GET", "/nope")
        self.assertEqual(status, 404)
        status, _, _ = self.r.json("DELETE", "/info")
        self.assertEqual(status, 404)

    def test_info(self):
        status, _, info = self.r.json("GET", "/info")
        self.assertEqual(status, 200)
        for key in ("hostname", "os", "user", "screen", "capabilities",
                    "commands_enabled", "version"):
            self.assertIn(key, info)
        self.assertEqual(info["screen"]["width"], 800)
        self.assertFalse(info["commands_enabled"])
        self.assertNotIn("command", info["capabilities"])


# --------------------------------------------------------------------------
# Screen, mouse, keyboard, open
# --------------------------------------------------------------------------

class TestActions(AgentTestCase):
    def test_screenshot_png_and_headers(self):
        status, headers, data = self.r.request("GET", "/screenshot")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/png")
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(headers["X-Screen-Width"], "800")
        self.assertEqual(headers["X-Screen-Height"], "600")
        self.assertEqual(headers["X-Image-Width"], "800")
        self.assertEqual(headers["X-Image-Height"], "600")
        self.assertEqual(headers["X-Screen-X"], "0")
        self.assertEqual(headers["X-Screen-Y"], "0")
        self.assertEqual(int(headers["Content-Length"]), len(data))
        self.assertEqual(struct.unpack(">II", data[16:24]), (800, 600))

    def test_screenshot_downscaled(self):
        status, headers, data = self.r.request("GET", "/screenshot?max_width=400")
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Screen-Width"], "800")   # real screen
        self.assertEqual(headers["X-Image-Width"], "400")    # sent image
        self.assertEqual(headers["X-Image-Height"], "300")
        self.assertEqual(struct.unpack(">II", data[16:24]), (400, 300))
        status, _, _ = self.r.json("GET", "/screenshot?max_width=banana")
        self.assertEqual(status, 400)

    def test_mouse_actions_recorded(self):
        self.assertEqual(self.r.json("POST", "/mouse/move",
                                     body={"x": 10, "y": -20})[0], 200)
        self.assertEqual(self.r.json("POST", "/mouse/click",
                                     body={"x": 100, "y": 200})[0], 200)
        self.assertEqual(self.r.json("POST", "/mouse/click",
                                     body={"x": 1, "y": 2, "button": "right",
                                           "count": 2})[0], 200)
        self.assertEqual(self.r.json("POST", "/mouse/scroll",
                                     body={"x": 5, "y": 6, "amount": -3})[0], 200)
        self.assertEqual(self.r.json("POST", "/mouse/drag",
                                     body={"x1": 0, "y1": 0, "x2": 50, "y2": 60})[0], 200)
        self.assertEqual(self.r.backend.actions, [
            ("move", 10, -20),
            ("click", 100, 200, "left", 1),
            ("click", 1, 2, "right", 2),
            ("scroll", 5, 6, -3),
            ("drag", 0, 0, 50, 60, "left"),
        ])

    def test_mouse_validation(self):
        for body in ({"x": 1}, {"x": "1", "y": 2}, {"x": True, "y": 2},
                     {"x": 1, "y": 2, "button": "side"},
                     {"x": 1, "y": 2, "count": 9}):
            self.assertEqual(self.r.json("POST", "/mouse/click", body=body)[0],
                             400, body)
        self.assertEqual(self.r.json("POST", "/mouse/scroll",
                                     body={"x": 1, "y": 2, "amount": 0})[0], 400)

    def test_type_bengali_and_key(self):
        text = "আসসালামু আলাইকুম! ঠিক আছে 🙂\nদ্বিতীয় লাইন"
        status, _, payload = self.r.json("POST", "/keyboard/type", body={"text": text})
        self.assertEqual(status, 200)
        self.assertEqual(payload["characters"], len(text))
        self.assertEqual(self.r.json("POST", "/keyboard/key",
                                     body={"key": "s", "modifiers": ["ctrl"]})[0], 200)
        self.assertEqual(self.r.json("POST", "/keyboard/key",
                                     body={"key": "enter"})[0], 200)
        self.assertEqual(self.r.backend.actions,
                         [("type", text), ("key", "s", ("ctrl",)),
                          ("key", "enter", ())])
        self.assertEqual(self.r.json("POST", "/keyboard/key",
                                     body={"key": "banana"})[0], 400)
        self.assertEqual(self.r.json("POST", "/keyboard/type", body={"text": ""})[0], 400)

    def test_open(self):
        for target in ("https://example.com", "notepad", r"C:\Users\owner\Desktop"):
            self.assertEqual(self.r.json("POST", "/open", body={"target": target})[0],
                             200, target)
        for target in ("javascript:alert(1)", "file:///etc/passwd",
                       "ftp://example.com", "", "a\nb"):
            self.assertEqual(self.r.json("POST", "/open", body={"target": target})[0],
                             400, target)

    def test_audit_log_never_holds_text_or_secrets(self):
        secret_text = "আমার গোপন কথা 12345"
        self.r.json("POST", "/keyboard/type", body={"text": secret_text})
        self.r.json("POST", "/mouse/click", body={"x": 3, "y": 4})
        log = self.r.agent.audit_path.read_text(encoding="utf-8")
        self.assertNotIn(secret_text, log)
        self.assertNotIn(self.r.token, log)
        status, _, payload = self.r.json("GET", "/log?lines=10")
        self.assertEqual(status, 200)
        typed = [e for e in payload["entries"] if e["action"] == "keyboard.type"]
        self.assertEqual(typed[-1]["characters"], len(secret_text))
        self.assertEqual(typed[-1]["peer"], "127.0.0.1")
        self.assertIn("time", typed[-1])


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------

class TestFiles(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.home = self.r.root / "home"
        (self.home / "docs").mkdir(parents=True)
        (self.home / "note.txt").write_text("হ্যালো", encoding="utf-8")
        (self.home / "docs" / "a.bin").write_bytes(b"\x00\x01\x02")

    def q(self, path, **extra):
        query = "path=" + quote(str(path))
        for key, value in extra.items():
            query += f"&{key}={value}"
        return query

    def test_list(self):
        status, _, payload = self.r.json("GET", f"/files?{self.q(self.home)}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["path"], str(self.home.resolve()))
        entries = {e["name"]: e for e in payload["entries"]}
        self.assertTrue(entries["docs"]["is_dir"])
        self.assertFalse(entries["note.txt"]["is_dir"])
        self.assertEqual(entries["note.txt"]["size"],
                         len("হ্যালো".encode()))
        self.assertIn("modified", entries["note.txt"])
        self.assertEqual(self.r.json("GET", f"/files?{self.q(self.home / 'nope')}")[0], 404)
        self.assertEqual(self.r.json("GET", "/files?path=relative/path")[0], 400)

    def test_download(self):
        status, headers, data = self.r.request(
            "GET", f"/files/download?{self.q(self.home / 'docs' / 'a.bin')}")
        self.assertEqual(status, 200)
        self.assertEqual(data, b"\x00\x01\x02")
        self.assertIn("a.bin", headers["Content-Disposition"])
        self.assertEqual(self.r.json(
            "GET", f"/files/download?{self.q(self.home / 'docs')}")[0], 400)
        self.assertEqual(self.r.json(
            "GET", f"/files/download?{self.q(self.home / 'gone')}")[0], 404)

    def test_upload_no_overwrite_by_default(self):
        dest = self.home / "new.txt"
        status, _, _ = self.r.request("POST", f"/files/upload?{self.q(dest)}",
                                      raw="নতুন ফাইল".encode())
        self.assertEqual(status, 200)
        self.assertEqual(dest.read_text(encoding="utf-8"), "নতুন ফাইল")

        status, _, _ = self.r.request("POST", f"/files/upload?{self.q(dest)}",
                                      raw=b"clobber")
        self.assertEqual(status, 409)
        self.assertEqual(dest.read_text(encoding="utf-8"), "নতুন ফাইল")

        status, _, _ = self.r.request(
            "POST", f"/files/upload?{self.q(dest, overwrite=1)}", raw=b"replaced")
        self.assertEqual(status, 200)
        self.assertEqual(dest.read_bytes(), b"replaced")

        status, _, _ = self.r.request(
            "POST", f"/files/upload?{self.q(self.home / 'missing' / 'x.txt')}",
            raw=b"x")
        self.assertEqual(status, 404)      # parent folder must already exist

    def test_state_directory_is_off_limits(self):
        state = self.r.state_dir
        self.assertEqual(self.r.json("GET", f"/files?{self.q(state)}")[0], 403)
        self.assertEqual(self.r.json(
            "GET", f"/files/download?{self.q(state / 'state.json')}")[0], 403)
        self.assertEqual(self.r.request(
            "POST", f"/files/upload?{self.q(state / 'evil.txt')}", raw=b"x")[0], 403)
        # .. tricks and a symlink pointing in are refused just the same.
        sneaky = self.home / ".." / "state" / "state.json"
        self.assertEqual(self.r.json(
            "GET", f"/files/download?{self.q(sneaky)}")[0], 403)
        link = self.home / "shortcut"
        try:
            link.symlink_to(state, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")
        self.assertEqual(self.r.json(
            "GET", f"/files/download?{self.q(link / 'state.json')}")[0], 403)
        # And it does not even appear in its parent's listing.
        _, _, payload = self.r.json("GET", f"/files?{self.q(self.r.root)}")
        self.assertNotIn("state", [e["name"] for e in payload["entries"]])

    def test_size_caps(self):
        original = bridge.MAX_FILE_BYTES
        bridge.MAX_FILE_BYTES = 8
        self.addCleanup(setattr, bridge, "MAX_FILE_BYTES", original)
        big = self.home / "big.bin"
        big.write_bytes(b"123456789")
        self.assertEqual(self.r.json(
            "GET", f"/files/download?{self.q(big)}")[0], 413)
        self.assertEqual(self.r.request(
            "POST", f"/files/upload?{self.q(self.home / 'up.bin')}",
            raw=b"123456789")[0], 413)
        self.assertFalse((self.home / "up.bin").exists())


# --------------------------------------------------------------------------
# Commands and pausing
# --------------------------------------------------------------------------

class TestCommandsOff(AgentTestCase):
    def test_command_is_403_by_default(self):
        status, _, payload = self.r.json("POST", "/command",
                                         body={"command": "echo hello"})
        self.assertEqual(status, 403)
        self.assertIn("off", payload["error"])


class TestCommandsOn(AgentTestCase):
    config = {"allow_commands": True}      # the owner's config.json yes

    def test_command_runs(self):
        self.assertTrue(self.r.agent.commands_enabled)
        status, _, payload = self.r.json(
            "POST", "/command",
            body={"command": f'"{sys.executable}" -c "print(6*7)"'})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["exit_code"], 0)
        self.assertEqual(payload["stdout"].strip(), "42")
        self.assertEqual(payload["stderr"], "")

    def test_command_exit_code_stderr_cwd_and_timeout(self):
        _, _, payload = self.r.json(
            "POST", "/command",
            body={"command": f'"{sys.executable}" -c '
                             '"import sys; print(\'bad\', file=sys.stderr); sys.exit(3)"',
                  "cwd": str(self.r.root)})
        self.assertEqual(payload["exit_code"], 3)
        self.assertIn("bad", payload["stderr"])
        self.assertEqual(self.r.json("POST", "/command",
                                     body={"command": "echo x", "cwd": "/no/such"})[0],
                         400)
        status, _, payload = self.r.json(
            "POST", "/command",
            body={"command": f'"{sys.executable}" -c "import time; time.sleep(10)"',
                  "timeout": 1})
        self.assertEqual(status, 500)
        self.assertIn("timed out", payload["error"])


class TestPaused(AgentTestCase):
    def test_paused_blocks_actions_but_not_health_or_info(self):
        (self.r.state_dir / "PAUSED").write_text("paused by the owner\n")
        self.assertEqual(self.r.json("GET", "/health", token=None)[0], 200)
        status, _, info = self.r.json("GET", "/info")
        self.assertEqual(status, 200)
        self.assertTrue(info["paused"])
        for method, path, body in [
                ("GET", "/screenshot", None),
                ("POST", "/mouse/click", {"x": 1, "y": 2}),
                ("POST", "/keyboard/type", {"text": "x"}),
                ("POST", "/open", {"target": "notepad"}),
                ("GET", "/files", None),
                ("POST", "/command", {"command": "echo x"}),
                ("GET", "/log", None)]:
            self.assertEqual(self.r.json(method, path, body=body)[0], 403, path)
        self.assertEqual(self.r.backend.actions, [])
        # Removing the file hands control back at once.
        (self.r.state_dir / "PAUSED").unlink()
        self.assertEqual(self.r.json("POST", "/mouse/click",
                                     body={"x": 1, "y": 2})[0], 200)


class TestCliAndState(unittest.TestCase):
    def test_parser_defaults(self):
        args = bridge.build_parser().parse_args([])
        self.assertEqual(args.port, 8765)
        self.assertFalse(args.pair or args.localhost or args.fake
                         or args.allow_commands)
        args = bridge.build_parser().parse_args(
            ["--port", "9000", "--pair", "--localhost", "--fake",
             "--allow-commands", "--state-dir", "somewhere"])
        self.assertEqual(args.port, 9000)
        self.assertTrue(args.pair and args.localhost and args.fake
                        and args.allow_commands)
        self.assertEqual(str(args.state_dir), "somewhere")

    def test_fake_backend_only_on_explicit_request(self):
        self.assertIsInstance(bridge.make_backend(fake=True), bridge.FakeBackend)
        # No desktop, no tools, unknown system: a clear error, never fake.
        with self.assertRaises(bridge.BackendUnavailable):
            bridge.make_backend(platform_name="linux", environ={},
                                which=lambda name: None)
        with self.assertRaises(bridge.BackendUnavailable):
            bridge.make_backend(platform_name="darwin", environ={})

    def test_pairing_code_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = bridge.Agent(Path(tmp), bridge.FakeBackend(), quiet=True)
            for _ in range(50):
                code = agent.open_pairing()
                self.assertRegex(code, r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")
                self.assertFalse(set(code) & set("ILO01"))



# --------------------------------------------------------------------------
# Linux backend: session detection, tool choice, command lines, Wayland
# honesty.  No desktop exists in the test environment, so the environment,
# `which` and the subprocess runner are all fakes -- which still pins down
# every decision and every argv this backend builds.  What it cannot prove
# is a real X server obeying xdotool; that needs a real Ubuntu desktop.
# --------------------------------------------------------------------------

def which_of(*tools):
    return lambda name: f"/usr/bin/{name}" if name in tools else None


class FakeRunner:
    """Stands in for subprocess.run: records argv, writes screenshot PNGs."""

    def __init__(self, png=None, xdpyinfo=None, xrandr=None, fail=()):
        self.calls = []
        self.png = png or bridge.encode_png_rgb(
            800, 600, bytes([40, 70, 90]) * 800 * 600)
        self.xdpyinfo = xdpyinfo
        self.xrandr = xrandr
        self.fail = fail

    def __call__(self, argv, capture_output=True, timeout=None, env=None,
                 input=None):
        self.calls.append((list(argv), input, env))
        name = Path(argv[0]).name
        import types
        result = types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if name in self.fail:
            result.returncode = 1
            result.stderr = f"{name}: cannot open display\n".encode()
        elif name in ("scrot", "maim", "import", "grim", "gnome-screenshot"):
            Path(argv[-1]).write_bytes(self.png)
        elif name == "xdpyinfo" and self.xdpyinfo:
            result.stdout = self.xdpyinfo.encode()
        elif name == "xrandr" and self.xrandr:
            result.stdout = self.xrandr.encode()
        return result

    def argv(self, index=-1):
        return self.calls[index][0]


X11_ENV = {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}
WAYLAND_ENV = {"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland",
               "DISPLAY": ":0"}    # XWayland DISPLAY must not fool us


def x11_backend(runner=None, tools=("scrot", "xdotool", "xdg-open", "xdpyinfo")):
    runner = runner or FakeRunner(
        xdpyinfo="  dimensions:    1920x1080 pixels (508x286 millimeters)\n")
    launched = []
    backend = bridge.make_backend(
        platform_name="linux", environ=X11_ENV, which=which_of(*tools),
        runner=runner,
        popen=lambda argv, **kw: launched.append((argv, kw)))
    return backend, runner, launched


class TestLinuxSelection(unittest.TestCase):
    def test_session_detection(self):
        self.assertEqual(bridge.detect_linux_session(X11_ENV), "x11")
        self.assertEqual(bridge.detect_linux_session(WAYLAND_ENV), "wayland")
        self.assertEqual(bridge.detect_linux_session({"DISPLAY": ":0"}), "x11")
        self.assertEqual(bridge.detect_linux_session(
            {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}), "wayland")
        self.assertIsNone(bridge.detect_linux_session({}))
        self.assertIsNone(bridge.detect_linux_session({"XDG_SESSION_TYPE": "tty"}))

    def test_no_desktop_is_a_clear_error_not_a_fake(self):
        with self.assertRaises(bridge.BackendUnavailable) as caught:
            bridge.make_backend(platform_name="linux", environ={},
                                which=which_of("xdotool", "scrot"))
        self.assertIn("desktop", str(caught.exception))
        self.assertIn("--fake", str(caught.exception))

    def test_x11_missing_tools_names_the_packages(self):
        with self.assertRaises(bridge.BackendUnavailable) as caught:
            bridge.make_backend(platform_name="linux", environ=X11_ENV,
                                which=which_of("xdg-open"))
        message = str(caught.exception)
        self.assertIn("xdotool", message)
        self.assertIn("scrot", message)
        self.assertIn("sudo apt install xdotool scrot", message)

    def test_x11_tool_preference_and_alternatives(self):
        backend, _, _ = x11_backend(
            tools=("maim", "import", "xdotool", "xdg-open"))
        self.assertEqual(backend.screenshot_tool, "maim")
        backend, _, _ = x11_backend(tools=("import", "xdotool", "xdg-open"))
        self.assertEqual(backend.screenshot_tool, "import")
        self.assertEqual(backend.session_type, "x11")
        self.assertTrue(backend.input_available)
        self.assertEqual(backend.capabilities(),
                         ["screenshot", "mouse", "keyboard", "open"])
        self.assertEqual(backend.limitations, [])

    def test_state_dir_is_the_one_documented_folder(self):
        if sys.platform != "win32":
            self.assertEqual(bridge.default_state_dir(),
                             Path.home() / ".techseba-bridge")


class TestLinuxX11(unittest.TestCase):
    def test_geometry_from_xdpyinfo_then_xrandr(self):
        backend, _, _ = x11_backend()
        self.assertEqual(backend.screen_geometry(), (0, 0, 1920, 1080))
        runner = FakeRunner(xrandr="Screen 0: minimum 320 x 200, "
                                   "current 3840 x 1080, maximum 16384 x 16384\n")
        backend, _, _ = x11_backend(
            runner=runner, tools=("scrot", "xdotool", "xdg-open", "xrandr"))
        self.assertEqual(backend.screen_geometry(), (0, 0, 3840, 1080))

    def test_screenshot_passthrough_and_downscale(self):
        backend, runner, _ = x11_backend()
        x, y, w, h, iw, ih, png = backend.screenshot()
        self.assertEqual((x, y, w, h, iw, ih), (0, 0, 800, 600, 800, 600))
        self.assertEqual(png, runner.png)       # the tool's own bytes
        self.assertEqual(runner.argv()[:2], ["/usr/bin/scrot", "-z"])
        _, _, w, h, iw, ih, small = backend.screenshot(max_width=400)
        self.assertEqual((w, h, iw, ih), (800, 600, 400, 300))
        self.assertEqual(bridge.png_size(small), (400, 300))

    def test_screenshot_tool_failure_is_an_error(self):
        backend, _, _ = x11_backend(runner=FakeRunner(fail=("scrot",)))
        with self.assertRaises(RuntimeError) as caught:
            backend.screenshot()
        self.assertIn("scrot failed", str(caught.exception))

    def test_mouse_command_lines(self):
        backend, runner, _ = x11_backend()
        backend.mouse_click(100, 200, "right", 2)
        self.assertEqual(runner.argv(),
                         ["/usr/bin/xdotool", "mousemove", "--sync", "100", "200",
                          "click", "--repeat", "2", "--delay", "80", "3"])
        backend.mouse_scroll(5, 6, 3)           # positive = down = button 5
        self.assertEqual(runner.argv()[-6:], ["click", "--repeat", "3",
                                               "--delay", "30", "5"])
        backend.mouse_scroll(5, 6, -2)          # up = button 4
        self.assertEqual(runner.argv()[-1], "4")
        self.assertIn("2", runner.argv())
        backend.mouse_move(-10, 50)             # X11 origin is (0,0): clamp
        self.assertEqual(runner.argv()[-2:], ["0", "50"])
        backend.mouse_drag(0, 0, 100, 50)
        argv = runner.argv()
        self.assertIn("mousedown", argv)
        self.assertEqual(argv[-2:], ["mouseup", "1"])

    def test_drag_failure_still_releases_the_button(self):
        runner = FakeRunner(fail=("xdotool",))
        backend, _, _ = x11_backend(runner=runner)
        with self.assertRaises(RuntimeError):
            backend.mouse_drag(0, 0, 10, 10)
        self.assertEqual(runner.argv(), ["/usr/bin/xdotool", "mouseup", "1"])

    def test_typing_goes_through_stdin_never_argv(self):
        backend, runner, _ = x11_backend()
        text = "আমার গোপন কথা — ঠিক আছে 🙂"
        backend.type_text(text)
        argv, stdin, env = runner.calls[-1]
        self.assertEqual(argv, ["/usr/bin/xdotool", "type", "--clearmodifiers",
                                "--delay", "12", "--file", "-"])
        self.assertNotIn(text, " ".join(argv))   # ps must never see it
        self.assertEqual(stdin, text.encode("utf-8"))
        self.assertEqual(env["DISPLAY"], ":0")

    def test_keysyms(self):
        backend, runner, _ = x11_backend()
        backend.key_press("s", ["ctrl"])
        self.assertEqual(runner.argv()[-1], "ctrl+s")
        backend.key_press("enter", [])
        self.assertEqual(runner.argv()[-1], "Return")
        backend.key_press("pagedown", ["shift"])
        self.assertEqual(runner.argv()[-1], "shift+Next")
        backend.key_press("f5", [])
        self.assertEqual(runner.argv()[-1], "F5")
        backend.key_press("-", ["ctrl"])
        self.assertEqual(runner.argv()[-1], "ctrl+minus")
        backend.key_press("tab", ["alt"])
        self.assertEqual(runner.argv()[-1], "alt+Tab")
        # Every key the server accepts has an X11 answer.
        for key in bridge.VK_CODES:
            if key == " ":
                continue
            self.assertTrue(key in bridge.X_KEYSYMS or len(key) == 1, key)

    def test_open_url_path_and_app(self):
        backend, _, launched = x11_backend(
            tools=("scrot", "xdotool", "xdg-open", "gedit"))
        backend.open_target("https://example.com")
        self.assertEqual(launched[-1][0],
                         ["/usr/bin/xdg-open", "https://example.com"])
        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "note.txt"
            note.write_text("x")
            backend.open_target(str(note))
            self.assertEqual(launched[-1][0], ["/usr/bin/xdg-open", str(note)])
        backend.open_target("gedit")
        self.assertEqual(launched[-1][0], ["/usr/bin/gedit"])
        self.assertTrue(launched[-1][1]["start_new_session"])
        with self.assertRaises(bridge.ApiError) as caught:
            backend.open_target("no-such-app-anywhere")
        self.assertEqual(caught.exception.status, 404)


class TestLinuxWayland(unittest.TestCase):
    def wayland(self, tools=("grim", "xdg-open"), runner=None):
        runner = runner or FakeRunner()
        backend = bridge.make_backend(platform_name="linux", environ=WAYLAND_ENV,
                                      which=which_of(*tools), runner=runner,
                                      popen=lambda argv, **kw: None)
        return backend, runner

    def test_capabilities_and_limitations_are_truthful(self):
        backend, _ = self.wayland()
        self.assertEqual(backend.session_type, "wayland")
        self.assertFalse(backend.input_available)
        self.assertEqual(backend.capabilities(), ["screenshot", "open"])
        self.assertIn("Ubuntu on Xorg", backend.limitations[0])
        self.assertIn("root", backend.limitations[0])
        self.assertEqual(backend.screen_geometry(), (0, 0, 0, 0))

    def test_input_is_501_with_the_reason_never_fake_success(self):
        backend, runner = self.wayland()
        for call in (lambda: backend.mouse_move(1, 2),
                     lambda: backend.mouse_click(1, 2),
                     lambda: backend.mouse_scroll(1, 2, 3),
                     lambda: backend.mouse_drag(0, 0, 1, 1),
                     lambda: backend.type_text("হ্যালো"),
                     lambda: backend.key_press("enter", [])):
            with self.assertRaises(bridge.ApiError) as caught:
                call()
            self.assertEqual(caught.exception.status, 501)
            self.assertIn("Wayland", caught.exception.message)
            self.assertIn("Ubuntu on Xorg", caught.exception.message)
        self.assertEqual(runner.calls, [])      # nothing was even attempted

    def test_screenshot_via_grim_then_size_known(self):
        backend, runner = self.wayland()
        self.assertEqual(backend.screenshot()[2:4], (800, 600))
        self.assertEqual(Path(runner.argv()[0]).name, "grim")
        self.assertEqual(backend.screen_geometry(), (0, 0, 800, 600))

    def test_gnome_screenshot_and_no_tool_at_all(self):
        backend, runner = self.wayland(tools=("gnome-screenshot", "xdg-open"))
        backend.screenshot()
        self.assertEqual(runner.argv()[1], "-f")
        backend, _ = self.wayland(tools=("xdg-open",))
        self.assertEqual(backend.capabilities(), ["open"])
        with self.assertRaises(bridge.ApiError) as caught:
            backend.screenshot()
        self.assertEqual(caught.exception.status, 501)

    def test_wayland_over_http(self):
        backend, _ = self.wayland()
        r = RunningAgent(backend=backend)
        self.addCleanup(r.close)
        r.pair()
        status, _, info = r.json("GET", "/info")
        self.assertEqual(status, 200)
        self.assertEqual(info["session_type"], "wayland")
        self.assertEqual(info["backend"], "linux")
        self.assertFalse(info["input_available"])
        self.assertIsNone(info["screen"])
        self.assertNotIn("mouse", info["capabilities"])
        self.assertNotIn("keyboard", info["capabilities"])
        self.assertIn("files", info["capabilities"])
        self.assertTrue(any("Xorg" in note for note in info["limitations"]))
        for method, path, body in [
                ("POST", "/mouse/click", {"x": 1, "y": 2}),
                ("POST", "/keyboard/type", {"text": "হ্যালো"}),
                ("POST", "/keyboard/key", {"key": "enter"})]:
            status, _, payload = r.json(method, path, body=body)
            self.assertEqual(status, 501, path)
            self.assertIn("Ubuntu on Xorg", payload["error"])
        # What Wayland can do still really works.
        status, headers, data = r.request("GET", "/screenshot")
        self.assertEqual(status, 200)
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(r.json("GET", "/info")[2]["screen"]["width"], 800)
        self.assertEqual(r.json("GET", f"/files?path={quote(str(r.root))}")[0], 200)


# --------------------------------------------------------------------------
# The PNG decoder (Linux downscaling depends on it)
# --------------------------------------------------------------------------

def make_png(width, height, color_type, raw_rows, bit_depth=8, palette=b"",
             interlace=0):
    chunks = [bridge._png_chunk(b"IHDR", struct.pack(
        ">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace))]
    if palette:
        chunks.append(bridge._png_chunk(b"PLTE", palette))
    chunks.append(bridge._png_chunk(b"IDAT", zlib.compress(b"".join(raw_rows))))
    chunks.append(bridge._png_chunk(b"IEND", b""))
    return b"\x89PNG\r\n\x1a\n" + b"".join(chunks)


class TestPngDecoder(unittest.TestCase):
    def test_all_row_filters(self):
        width, height, bpp = 7, 5, 3
        rows = [bytes((x * 37 + y * 61 + c * 13) & 0xFF
                      for x in range(width) for c in range(3))
                for y in range(height)]
        encoded = []
        for y, line in enumerate(rows):
            previous = rows[y - 1] if y else bytes(len(line))
            kind = y                              # 0,1,2,3,4 in turn
            out = bytearray()
            for i, value in enumerate(line):
                a = line[i - bpp] if i >= bpp else 0
                b, c = previous[i], (previous[i - bpp] if i >= bpp else 0)
                if kind == 0:
                    predictor = 0
                elif kind == 1:
                    predictor = a
                elif kind == 2:
                    predictor = b
                elif kind == 3:
                    predictor = (a + b) // 2
                else:
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    predictor = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                out.append((value - predictor) & 0xFF)
            encoded.append(bytes([kind]) + bytes(out))
        w, h, bgra = bridge.decode_png_bgra(make_png(width, height, 2, encoded))
        self.assertEqual((w, h), (width, height))
        self.assertEqual(bridge.bgra_to_rgb(bgra), b"".join(rows))

    def test_rgba_grey_palette_and_16_bit(self):
        _, _, bgra = bridge.decode_png_bgra(
            make_png(1, 1, 6, [b"\x00" + bytes([10, 20, 30, 40])]))
        self.assertEqual(bgra, bytes([30, 20, 10, 255]))
        _, _, bgra = bridge.decode_png_bgra(make_png(2, 1, 0, [b"\x00\x07\x09"]))
        self.assertEqual(bgra, bytes([7, 7, 7, 255, 9, 9, 9, 255]))
        _, _, bgra = bridge.decode_png_bgra(make_png(
            2, 1, 3, [b"\x00\x00\x01"], palette=bytes([255, 0, 0, 0, 0, 255])))
        self.assertEqual(bgra, bytes([0, 0, 255, 255, 255, 0, 0, 255]))
        _, _, bgra = bridge.decode_png_bgra(make_png(
            1, 1, 2, [b"\x00" + struct.pack(">HHH", 0x1234, 0x5678, 0x9ABC)],
            bit_depth=16))
        self.assertEqual(bgra, bytes([0x9A, 0x56, 0x12, 255]))

    def test_interlaced_is_a_clear_error(self):
        with self.assertRaises(RuntimeError) as caught:
            bridge.decode_png_bgra(make_png(1, 1, 2, [b"\x00\x01\x02\x03"],
                                            interlace=1))
        self.assertIn("max_width", str(caught.exception))

    def test_our_own_png_round_trips(self):
        png = bridge.encode_png_rgb(3, 2, bytes(range(18)))
        w, h, bgra = bridge.decode_png_bgra(png)
        self.assertEqual((w, h), (3, 2))
        self.assertEqual(bridge.bgra_to_rgb(bgra), bytes(range(18)))


class TestNoConsoleFlash(unittest.TestCase):
    """0.4.0 on the first real Windows PC: black consoles flashing.

    The app starts the agent under pythonw.exe, so any console child
    without CREATE_NO_WINDOW gets a brand-new window from Windows.
    """

    def test_flags(self):
        self.assertEqual(bridge._no_window_flags("win32"), 0x08000000)
        self.assertEqual(bridge._no_window_flags("linux"), 0)

    def test_every_background_child_asks_for_no_window(self):
        # tailscale.exe at startup, the /command shell, UI Automation's
        # PowerShell: the three subprocess.run sites in the agent, and
        # every one of them must carry the flag.
        source = Path(bridge.__file__).read_text("utf-8")
        self.assertEqual(source.count("subprocess.run("), 3)
        self.assertEqual(source.count("creationflags=_no_window_flags()"), 3)


if __name__ == "__main__":
    unittest.main()
