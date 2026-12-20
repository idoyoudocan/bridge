"""Token-efficient client commands (0.3.0) against a mock agent.

Run:  python3 -m unittest tests.test_client_token -v
or:   python3 tests/test_client_token.py

The mock answers the shapes in docs/PROTOCOL.md only; it is not the agent
(the agent side has its own tests).  What is proven here is the client:
exact queries and bodies, the remembered UI hash, terse output, exit
codes, and that a region screenshot still clicks the right screen pixel.
No network beyond 127.0.0.1.
"""

import json
import os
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
TOKEN = "cd" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"fake-but-a-png-header"

UI_TEXT = ('# ui a1b2c3 3 elements\n'
           'w1 "Save changes?" app=notepad [400,300,480,200]\n'
           '  e1 text "Save changes to note.txt?" [430,340,400,40]\n'
           '  e2 button "Yes" @640,450 [580,430,120,40]\n'
           '  e3 button "No" @770,450 [710,430,120,40]\n')


class MockAgent(BaseHTTPRequestHandler):
    requests = []            # (method, path, body bytes)
    observe = {"mode": "ui", "hash": "a1b2c3", "text": UI_TEXT}
    wait_result = {"found": True, "waited_ms": 1200}
    batch_result = {"ok": True, "results": [{"do": "click", "ok": True}],
                    "ui": UI_TEXT}
    region_headers = False   # also send X-Region-* beside full-screen ones

    def log_message(self, *a):
        pass

    def _send(self, status, body, content_type="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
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
        type(self).requests.append((method, self.path, body))
        parsed = urllib.parse.urlsplit(self.path)
        path, q = parsed.path, dict(urllib.parse.parse_qsl(parsed.query))
        cls = type(self)

        if path == "/health":
            return self._send(200, {"name": "techseba-bridge",
                                    "version": "0.3.0", "paired": False,
                                    "pairing_open": True})
        if path == "/pair":
            return self._send(200, {"token": TOKEN,
                                    "device": {"hostname": "PC"}})
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._send(401, {"error": "unauthorized"})

        if path == "/observe":
            if isinstance(cls.observe, str):
                return self._send(200, cls.observe, "text/plain; charset=utf-8")
            return self._send(200, cls.observe)
        if path == "/ui":
            if q.get("since") == "a1b2c3":
                return self._send(200, "unchanged a1b2c3\n", "text/plain")
            if q.get("format") == "json":
                return self._send(200, {
                    "hash": "a1b2c3", "windows": [{
                        "id": "w1", "title": "Save changes?",
                        "app": "notepad", "rect": [400, 300, 480, 200],
                        "elements": [{"id": "e2", "role": "button",
                                      "name": "Yes", "center": [640, 450],
                                      "rect": [580, 430, 120, 40]}]}]})
            return self._send(200, UI_TEXT, "text/plain; charset=utf-8")
        if path == "/text":
            return self._send(200, "Save changes?\nSave changes to note.txt?\n",
                              "text/plain; charset=utf-8")
        if path == "/ui/click":
            payload = json.loads(body)
            if payload.get("name") == "Save":
                return self._send(409, {
                    "error": "2 elements match 'Save'",
                    "matches": [{"id": "e5", "role": "button", "name": "Save"},
                                {"id": "e9", "role": "menuitem",
                                 "name": "Save"}]})
            if payload.get("name") == "Ghost" or payload.get("id") == "e99":
                return self._send(404, {"error": "no such element"})
            return self._send(200, {"ok": True, "id": payload.get("id", "e2"),
                                    "x": 640, "y": 450})
        if path == "/screen/changes":
            return self._send(200, cls.changes)
        if path == "/wait":
            return self._send(200, cls.wait_result)
        if path == "/actions":
            return self._send(200, cls.batch_result)
        if path == "/screenshot":
            if q.get("region"):
                x, y, w, h = (int(n) for n in q["region"].split(","))
                if cls.region_headers:
                    headers = {"X-Screen-Width": "1920",
                               "X-Screen-Height": "1080",
                               "X-Screen-X": "0", "X-Screen-Y": "0",
                               "X-Region-X": str(x), "X-Region-Y": str(y),
                               "X-Region-Width": str(w),
                               "X-Region-Height": str(h)}
                else:   # the protocol: X-Screen-* = the captured rectangle
                    headers = {"X-Screen-Width": str(w),
                               "X-Screen-Height": str(h),
                               "X-Screen-X": str(x), "X-Screen-Y": str(y)}
                headers |= {"X-Image-Width": str(w // 2),
                            "X-Image-Height": str(h // 2)}
                return self._send(200, PNG, "image/png", headers)
            small = q.get("preview") == "1"
            return self._send(200, PNG, "image/png", {
                "X-Screen-Width": "1920", "X-Screen-Height": "1080",
                "X-Screen-X": "0", "X-Screen-Y": "0",
                "X-Image-Width": "640" if small else "1920",
                "X-Image-Height": "360" if small else "1080"})
        if method == "POST":
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "no such endpoint"})

    changes = {"changed": True, "percent": 2.3,
               "regions": [[400, 300, 480, 200]], "bounds": [400, 300, 480, 200]}

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockAgent)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        MockAgent.requests = []
        MockAgent.observe = {"mode": "ui", "hash": "a1b2c3", "text": UI_TEXT}
        MockAgent.wait_result = {"found": True, "waited_ms": 1200}
        MockAgent.batch_result = {"ok": True,
                                  "results": [{"do": "click", "ok": True}],
                                  "ui": UI_TEXT}
        MockAgent.changes = {"changed": True, "percent": 2.3,
                             "regions": [[400, 300, 480, 200]],
                             "bounds": [400, 300, 480, 200]}
        MockAgent.region_headers = False
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profiles = Path(self.tmp.name) / "cfg" / "profiles.json"
        self.env = {**os.environ,
                    "TECHSEBA_BRIDGE_PROFILES": str(self.profiles)}
        for key in ("HTTPS_PROXY", "https_proxy", "TECHSEBA_BRIDGE_PROXY",
                    "TECHSEBA_BRIDGE_PROXY_PORT"):
            self.env.pop(key, None)
        result = self.cli("pair", "pc", f"127.0.0.1:{self.port}", "K7QX-4M2P")
        self.assertEqual(result.returncode, 0, result.stderr)
        MockAgent.requests = []

    def cli(self, *argv, stdin=None):
        return subprocess.run([sys.executable, str(BRIDGE), *argv],
                              capture_output=True, text=True, input=stdin,
                              env=self.env, cwd=self.tmp.name)

    def sent(self, path):
        return [(m, p, b) for m, p, b in MockAgent.requests
                if urllib.parse.urlsplit(p).path == path]

    def query(self, path, index=-1):
        return dict(urllib.parse.parse_qsl(
            urllib.parse.urlsplit(self.sent(path)[index][1]).query))

    def body(self, path, index=-1):
        return json.loads(self.sent(path)[index][2])


class TestLook(Case):
    def test_observe_prints_only_the_tree(self):
        result = self.cli("observe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, UI_TEXT)   # no wrapper, no chatter
        self.assertEqual(self.query("/observe"), {"max_chars": "3000"})

    def test_observe_screenshot_needed_and_plain_text(self):
        MockAgent.observe = {"mode": "screenshot-needed",
                             "reason": "no accessibility tree",
                             "window": "Game"}
        result = self.cli("observe", "--max-chars", "500")
        self.assertEqual(json.loads(result.stdout)["mode"],
                         "screenshot-needed")
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        self.assertEqual(self.query("/observe"), {"max_chars": "500"})
        MockAgent.observe = UI_TEXT               # an agent may send text
        self.assertEqual(self.cli("observe").stdout, UI_TEXT)

    def test_ui_query_and_remembered_hash(self):
        result = self.cli("ui")
        self.assertEqual(result.stdout, UI_TEXT)
        self.assertEqual(self.query("/ui"),
                         {"scope": "active", "max": "200", "interactive": "0",
                          "format": "text"})
        # The hash from that look is offered by itself next time.
        result = self.cli("ui", "--since")
        self.assertEqual(self.query("/ui")["since"], "a1b2c3")
        self.assertEqual(result.stdout, "unchanged a1b2c3\n")
        self.assertEqual(self.cli("ui", "--since", "auto").stdout,
                         "unchanged a1b2c3\n")
        # An explicit hash is passed through untouched.
        self.cli("ui", "--since", "deadbeef")
        self.assertEqual(self.query("/ui")["since"], "deadbeef")

    def test_hash_is_never_reused_for_a_different_view(self):
        self.cli("ui")                             # active window, a1b2c3
        self.cli("ui", "--all", "--since")
        self.assertNotIn("since", self.query("/ui"))   # different view
        self.cli("ui", "--interactive", "--since")
        self.assertNotIn("since", self.query("/ui"))

    def test_since_with_nothing_remembered_just_fetches(self):
        result = self.cli("ui", "--since")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, UI_TEXT)

    def test_ui_json_interactive_all(self):
        result = self.cli("ui", "--all", "--interactive", "--json",
                          "--max", "50")
        self.assertEqual(self.query("/ui"),
                         {"scope": "all", "max": "50", "interactive": "1",
                          "format": "json"})
        self.assertEqual(json.loads(result.stdout)["hash"], "a1b2c3")
        # A hash learned from JSON works for the next text look too.
        self.cli("ui", "--all", "--interactive", "--max", "50", "--since")
        self.assertEqual(self.query("/ui")["since"], "a1b2c3")

    def test_text_and_changes(self):
        result = self.cli("text", "--all", "--max-chars", "1000")
        self.assertIn("Save changes to note.txt?", result.stdout)
        self.assertEqual(self.query("/text"),
                         {"scope": "all", "max_chars": "1000"})
        result = self.cli("changes")
        self.assertEqual(json.loads(result.stdout)["regions"],
                         [[400, 300, 480, 200]])
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        MockAgent.changes = {"changed": False}
        self.assertEqual(self.cli("changes").stdout, '{"changed":false}\n')


class TestActByName(Case):
    def test_click_name_and_id(self):
        result = self.cli("click-name", "Yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.body("/ui/click"),
                         {"name": "Yes", "scope": "active"})
        self.assertEqual(json.loads(result.stdout)["x"], 640)
        self.cli("click-name", "Save", "As", "--role", "button", "--all")
        self.assertEqual(self.body("/ui/click"),
                         {"name": "Save As", "scope": "all", "role": "button"})
        self.cli("click-id", "e3")
        self.assertEqual(self.body("/ui/click"), {"id": "e3"})

    def test_ambiguous_click_shows_the_matches(self):
        result = self.cli("click-name", "Save")
        self.assertEqual(result.returncode, 1)
        self.assertIn('"id":"e5"', result.stderr)   # candidates not dropped
        self.assertIn('"id":"e9"', result.stderr)
        self.assertIn("click-id", result.stderr)
        self.assertNotIn("--overwrite", result.stderr)   # that is for files

    def test_missing_element_says_look_again(self):
        result = self.cli("click-name", "Ghost")
        self.assertEqual(result.returncode, 1)
        self.assertIn("observe", result.stderr)


class TestWaitAndBatch(Case):
    def test_wait_variants_and_exit_codes(self):
        result = self.cli("wait", "--text", "Done", "--timeout", "60")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.body("/wait"), {"text": "Done", "timeout": 60.0})
        self.cli("wait", "--window", "Installer")
        self.assertEqual(self.body("/wait"),
                         {"window": "Installer", "timeout": 30.0})
        self.cli("wait", "--element", "Finish")
        self.assertEqual(self.body("/wait")["element"], "Finish")
        self.cli("wait", "--changed")
        self.assertEqual(self.body("/wait")["changed"], True)
        MockAgent.wait_result = {"found": False, "waited_ms": 30000}
        result = self.cli("wait", "--text", "Never")
        self.assertEqual(result.returncode, 1)      # `wait && next` is safe
        self.assertIn('"found":false', result.stdout)

    def test_batch_from_stdin_list(self):
        actions = [{"do": "click", "name": "Yes"},
                   {"do": "wait", "text": "Done", "timeout": 60},
                   {"do": "type", "text": "হ্যালো"},
                   {"do": "key", "key": "enter"}]
        result = self.cli("batch", stdin=json.dumps(actions))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.body("/actions"),
                         {"actions": actions, "return": "ui",
                          "stop_on_error": True})
        # The UI tree comes back as text, not JSON-escaped \\n soup.
        self.assertIn(UI_TEXT, result.stdout)
        self.assertNotIn("\\n", result.stdout)

    def test_batch_file_return_override_and_continue(self):
        path = Path(self.tmp.name) / "steps.json"
        path.write_text(json.dumps(
            {"actions": [{"do": "open", "target": "https://example.com"}],
             "return": "none"}))
        self.cli("batch", str(path), "--return", "changes",
                 "--continue-on-error")
        sent = self.body("/actions")
        self.assertEqual(sent["return"], "changes")
        self.assertEqual(sent["stop_on_error"], False)

    def test_batch_inline_json_and_failures(self):
        self.cli("batch", "--json", '[{"do":"sleep","seconds":1}]',
                 "--return", "none")
        self.assertEqual(self.body("/actions")["return"], "none")

        MockAgent.batch_result = {"ok": False, "results": [
            {"do": "click", "ok": False, "error": "no such element"}]}
        result = self.cli("batch", "--json", '[{"do":"click","name":"X"}]')
        self.assertEqual(result.returncode, 1)
        self.assertIn("no such element", result.stdout)

        for bad in ("not json", "[]", '{"actions":[]}', "42"):
            result = self.cli("batch", "--json", bad)
            self.assertEqual(result.returncode, 1, bad)
            self.assertIn("do", result.stderr)
        self.assertEqual(len(self.sent("/actions")), 2)  # nothing bad sent


class TestSmallPictures(Case):
    def test_region_shot_clicks_the_right_screen_pixel(self):
        shot = Path(self.tmp.name) / "part.png"
        result = self.cli("screenshot", "--region", "400,300,480,200",
                          "-o", str(shot))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.query("/screenshot"),
                         {"region": "400,300,480,200"})
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        meta = json.loads(Path(str(shot) + ".json").read_text())
        self.assertEqual((meta["screen_x"], meta["screen_y"],
                          meta["screen_width"], meta["image_width"]),
                         (400, 300, 480, 240))
        # Image (120, 75) at scale 2 inside a region starting (400, 300)
        # is screen (640, 450) -- the Yes button, not (240, 150).
        self.cli("click", "--from-image", str(shot), "120", "75")
        self.assertEqual(self.body("/mouse/click")["x"], 640)
        self.assertEqual(self.body("/mouse/click")["y"], 450)

    def test_region_headers_win_over_full_screen(self):
        MockAgent.region_headers = True
        shot = Path(self.tmp.name) / "p.png"
        self.cli("shot", "--region", "400,300,480,200", "-o", str(shot))
        meta = json.loads(Path(str(shot) + ".json").read_text())
        self.assertEqual((meta["screen_x"], meta["screen_width"]), (400, 480))
        self.assertEqual(meta["full_screen"]["screen_width"], 1920)

    def test_preview_and_bad_region(self):
        shot = Path(self.tmp.name) / "small.png"
        result = self.cli("screenshot", "--preview", "-o", str(shot))
        self.assertEqual(self.query("/screenshot"), {"preview": "1"})
        self.assertIn("640x360", result.stdout)
        for bad in ("1,2,3", "a,b,c,d", "0,0,0,100", "0,0,100,-5"):
            result = self.cli("screenshot", "--region", bad)
            self.assertEqual(result.returncode, 1, bad)
            self.assertIn("--region", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
