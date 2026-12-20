#!/usr/bin/env python3
"""Tests for 0.4.0: the owner's four switches and local control.

Screen / input / files / commands as separate permissions over real HTTP
against the fake backend, and the desktop app's file-based control of a
running agent -- status, pairing, revoke, switches, settings, shutdown,
runtime.json -- including one whole agent process started the way the app
starts it (--quiet-banner) and stopped from a control request.

What this cannot prove is the desktop app itself, or a real Windows or
Linux desktop; the contract between them is what is pinned down here.

Run:  python3 -m unittest discover -s tests -v
"""

import http.client
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))
import techseba_bridge_agent as bridge  # noqa: E402

CODE = re.compile(r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")
AGENT_PY = Path(__file__).resolve().parent.parent / "agent" / \
    "techseba_bridge_agent.py"


class RunningAgent:
    """An agent + fake backend serving on 127.0.0.1:<ephemeral>."""

    def __init__(self, allow_commands=False, config=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state_dir = self.root / "state"
        self.state_dir.mkdir()
        if config is not None:
            (self.state_dir / "config.json").write_text(
                json.dumps(config), encoding="utf-8")
        self.backend = bridge.FakeBackend()
        self.agent = bridge.Agent(self.state_dir, self.backend,
                                  allow_commands=allow_commands, quiet=True)
        self.server = bridge.create_server("127.0.0.1", 0, self.agent)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05},
                                       daemon=True)
        self.thread.start()
        self.token = None
        self._control_n = 0

    def close(self):
        self.agent.stop_control_watcher()
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, token="current", raw=None):
        payload, headers = raw, {}
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token == "current":
            token = self.token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=payload, headers=headers)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def json(self, method, path, **kwargs):
        status, headers, data = self.request(method, path, **kwargs)
        return status, headers, json.loads(data.decode()) if data else {}

    def pair(self, code=None):
        code = code or self.agent.open_pairing()
        status, _, payload = self.json(
            "POST", "/pair", token=None,
            body={"code": code, "client_name": "AI assistant"})
        assert status == 200, payload
        self.token = payload["token"]
        return payload

    # -- the desktop app's side of local control ---------------------------
    def control(self, action, args=None, request_id=None):
        """One request file in, the result object out (no thread needed)."""
        self._control_n += 1
        request_id = request_id or f"req-{self._control_n}"
        self.write_request(json.dumps(
            {"id": request_id, "action": action,
             "args": {} if args is None else args}).encode())
        assert self.agent.process_control_request() is True
        result = json.loads(
            (self.state_dir / "control-result.json").read_text("utf-8"))
        assert result["id"] == request_id, result
        return result

    def write_request(self, raw: bytes, age_seconds: float = 0.0):
        path = self.state_dir / "control-request.json"
        path.write_bytes(raw)
        if age_seconds:
            when = time.time() - age_seconds
            os.utime(path, (when, when))
        return path

    def audit(self) -> str:
        path = self.state_dir / "audit.jsonl"
        return path.read_text("utf-8") if path.exists() else ""

    def config_on_disk(self) -> dict:
        return json.loads((self.state_dir / "config.json").read_text("utf-8"))


class Case(unittest.TestCase):
    allow_commands = False
    config = None
    pair_first = True

    def setUp(self):
        self.r = self.make(config=self.config,
                           allow_commands=self.allow_commands)
        if self.pair_first:
            self.r.pair()

    def make(self, **kwargs) -> RunningAgent:
        running = RunningAgent(**kwargs)
        self.addCleanup(running.close)
        return running

    def assert_refused(self, running, method, path, permission, **kwargs):
        status, _, payload = running.json(method, path, **kwargs)
        self.assertEqual(status, 403, (method, path, payload))
        self.assertEqual(payload.get("permission"), permission, path)
        return payload


# --------------------------------------------------------------------------
# Version, and defaults exactly as they were
# --------------------------------------------------------------------------

class TestVersionAndDefaults(Case):
    def test_version_and_version_file(self):
        self.assertEqual(bridge.VERSION, "0.4.0")
        version_file = Path(__file__).resolve().parent.parent / "VERSION"
        self.assertEqual(version_file.read_text("utf-8"), "0.4.0\n")
        self.assertEqual(self.r.json("GET", "/info")[2]["version"], "0.4.0")

    def test_default_permissions_and_capabilities_unchanged(self):
        info = self.r.json("GET", "/info")[2]
        self.assertEqual(info["permissions"],
                         {"screen": True, "input": True, "files": True,
                          "commands": False})
        self.assertFalse(info["commands_enabled"])
        # The 0.3.1 list for this backend, in its 0.3.1 order.
        self.assertEqual(info["capabilities"],
                         ["screenshot", "mouse", "keyboard", "open", "ui",
                          "text", "observe", "wait", "screen-changes",
                          "actions", "ui-click", "files"])

    def test_only_an_explicit_false_turns_a_switch_off(self):
        # An old or hand-edited config must not quietly disable the agent:
        # "no", 0 and null are not false, and commands still need a real
        # true, not the word.
        r = self.make(config={"allow_screen": "no", "allow_input": 0,
                              "allow_files": None, "allow_commands": "true"})
        self.assertEqual(r.agent.permissions(),
                         {"screen": True, "input": True, "files": True,
                          "commands": False})

    def test_everything_still_works_by_default(self):
        self.assertEqual(self.r.request("GET", "/screenshot")[0], 200)
        self.assertEqual(self.r.json("POST", "/mouse/click",
                                     body={"x": 1, "y": 2})[0], 200)
        self.assertEqual(self.r.json("GET", "/files")[0], 200)
        self.assertEqual(self.r.request("GET", "/ui")[0], 200)   # text


# --------------------------------------------------------------------------
# The four switches, endpoint by endpoint
# --------------------------------------------------------------------------

SCREEN_CALLS = [
    ("GET", "/screenshot", None),
    ("GET", "/ui", None),
    ("GET", "/text", None),
    ("GET", "/screen/changes", None),
    ("GET", "/observe", None),
    ("POST", "/wait", {"element": "Yes", "timeout": 2}),
]
INPUT_CALLS = [
    ("POST", "/mouse/move", {"x": 1, "y": 2}),
    ("POST", "/mouse/click", {"x": 1, "y": 2}),
    ("POST", "/mouse/scroll", {"x": 1, "y": 2, "amount": 3}),
    ("POST", "/mouse/drag", {"x1": 0, "y1": 0, "x2": 5, "y2": 5}),
    ("POST", "/keyboard/type", {"text": "hello"}),
    ("POST", "/keyboard/key", {"key": "enter"}),
    ("POST", "/open", {"target": "https://example.invalid/"}),
    ("POST", "/ui/click", {"name": "Yes"}),
]


class TestScreenOff(Case):
    config = {"allow_screen": False}

    def test_screen_endpoints_are_403_and_nothing_is_looked_at(self):
        for method, path, body in SCREEN_CALLS:
            payload = self.assert_refused(self.r, method, path, "screen",
                                          body=body)
            self.assertIn("turned off screen access", payload["error"])
        self.assertEqual(self.r.backend.actions, [])

    def test_the_rest_of_the_agent_still_works(self):
        # A click at plain x/y looks at nothing, so input alone does it.
        # /ui/click has to find its element first, so it does not work
        # here -- TestElementClickNeedsBoth below.
        self.assertEqual(self.r.json("POST", "/mouse/click",
                                     body={"x": 1, "y": 2})[0], 200)
        self.assertEqual(self.r.json("GET", "/files")[0], 200)
        self.assertEqual(self.r.json("GET", "/log")[0], 200)
        self.assertEqual(self.r.json("GET", "/info")[0], 200)

    def test_info_is_honest(self):
        info = self.r.json("GET", "/info")[2]
        self.assertEqual(info["permissions"]["screen"], False)
        for gone in ("screenshot", "ui", "text", "observe", "wait",
                     "screen-changes", "ui-click"):
            self.assertNotIn(gone, info["capabilities"])
        for kept in ("mouse", "keyboard", "open", "actions", "files"):
            self.assertIn(kept, info["capabilities"])

    def test_auth_and_404_come_before_the_switch(self):
        # An unpaired caller is not told the owner's switches, and a typo
        # is still a typo.
        self.assertEqual(self.r.json("GET", "/screenshot", token=None)[0], 401)
        self.assertEqual(self.r.json("GET", "/screeenshot")[0], 404)


class TestInputOff(Case):
    config = {"allow_input": False}

    def test_input_endpoints_are_403_and_nothing_moves(self):
        for method, path, body in INPUT_CALLS:
            payload = self.assert_refused(self.r, method, path, "input",
                                          body=body)
            self.assertIn("turned off mouse and keyboard input",
                          payload["error"])
        self.assertEqual(self.r.backend.actions, [])

    def test_looking_and_files_still_work_and_info_is_honest(self):
        self.assertEqual(self.r.request("GET", "/screenshot")[0], 200)
        self.assertEqual(self.r.json("GET", "/files")[0], 200)
        info = self.r.json("GET", "/info")[2]
        for gone in ("mouse", "keyboard", "open", "ui-click"):
            self.assertNotIn(gone, info["capabilities"])
        # A batch can still wait and sleep, so actions stays.
        for kept in ("screenshot", "ui", "observe", "actions", "files"):
            self.assertIn(kept, info["capabilities"])


class TestFilesOff(Case):
    config = {"allow_files": False}

    def test_file_endpoints_are_403(self):
        note = self.r.root / "note.txt"
        note.write_text("the owner's", encoding="utf-8")
        self.assert_refused(self.r, "GET", "/files", "files")
        self.assert_refused(
            self.r, "GET",
            f"/files/download?path={quote(str(note))}", "files")
        target = self.r.root / "uploaded.txt"
        payload = self.assert_refused(
            self.r, "POST", f"/files/upload?path={quote(str(target))}",
            "files", raw=b"nope")
        self.assertIn("turned off file access", payload["error"])
        self.assertFalse(target.exists())       # not a byte was written
        info = self.r.json("GET", "/info")[2]
        self.assertNotIn("files", info["capabilities"])
        self.assertEqual(self.r.request("GET", "/screenshot")[0], 200)


class TestCommandsSwitch(Case):
    def test_off_by_default_with_its_old_wording(self):
        payload = self.assert_refused(self.r, "POST", "/command", "commands",
                                      body={"command": "echo hello"})
        self.assertIn("commands are off", payload["error"])
        self.assertIn('"allow_commands": true', payload["error"])

    def test_config_yes_still_runs_commands(self):
        r = self.make(config={"allow_commands": True})
        r.pair()
        status, _, payload = r.json(
            "POST", "/command",
            body={"command": f'"{sys.executable}" -c "print(6*7)"'})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["stdout"].strip(), "42")
        self.assertIn("command", r.json("GET", "/info")[2]["capabilities"])


# --------------------------------------------------------------------------
# Clicking an element: looking, then touching -- both switches
# --------------------------------------------------------------------------

class TestElementClickNeedsBoth(Case):
    """Input alone must not be a way to look with the screen off.

    Finding a button by name reads the screen and hands back its name
    and place; an id hands the same back from the stored snapshot.  So
    /ui/click always, and a batch click with an id or a name, need
    screen and input, screen checked first.  A click at plain x/y
    looks at nothing and stays input alone.
    """

    pair_first = False

    def running(self, config=None):
        r = self.make(config=config)
        r.pair()
        return r

    def batch(self, r, actions):
        status, _, payload = r.json(
            "POST", "/actions",
            body={"actions": actions, "stop_on_error": False})
        self.assertEqual(status, 200, payload)
        return payload["results"]

    def test_screen_off_input_on_element_clicks_refused_unlooked(self):
        r = self.running({"allow_screen": False})
        for body in ({"name": "Yes"}, {"id": "e7"}):
            payload = self.assert_refused(r, "POST", "/ui/click", "screen",
                                          body=body)
            self.assertNotIn("Yes", json.dumps(payload))
        results = self.batch(r, [{"do": "click", "x": 1, "y": 2},
                                 {"do": "click", "name": "Yes"},
                                 {"do": "click", "id": "e7"},
                                 # A name beside x/y is still a look.
                                 {"do": "click", "name": "Yes",
                                  "x": 1, "y": 2},
                                 {"do": "click", "id": None, "name": None,
                                  "x": 3, "y": 4}])
        self.assertEqual([s["ok"] for s in results],
                         [True, False, False, False, True])
        for step in results[1:4]:
            self.assertEqual((step["status"], step["permission"]),
                             (403, "screen"), step)
            self.assertNotIn("Yes", json.dumps(step))
        # Only the two coordinate clicks happened; nothing was looked at.
        self.assertEqual(r.backend.actions,
                         [("click", 1, 2, "left", 1),
                          ("click", 3, 4, "left", 1)])
        self.assertEqual(r.json("POST", "/mouse/click",
                                body={"x": 5, "y": 6})[0], 200)
        capabilities = r.json("GET", "/info")[2]["capabilities"]
        self.assertNotIn("ui-click", capabilities)
        self.assertIn("actions", capabilities)
        self.assertIn("mouse", capabilities)

    def test_input_off_screen_on_names_input_and_looks_at_nothing(self):
        r = self.running({"allow_input": False})
        self.assert_refused(r, "POST", "/ui/click", "input",
                            body={"name": "Yes"})
        results = self.batch(r, [{"do": "click", "name": "Yes"},
                                 {"do": "click", "id": "e7"},
                                 {"do": "click", "x": 1, "y": 2}])
        self.assertEqual([s["ok"] for s in results], [False] * 3)
        for step in results:
            self.assertEqual((step["status"], step["permission"]),
                             (403, "input"), step)
        # Refused before the look, not after it.
        self.assertEqual(r.backend.actions, [])
        self.assertNotIn("ui-click",
                         r.json("GET", "/info")[2]["capabilities"])

    def test_both_off_names_the_screen_first(self):
        r = self.running({"allow_screen": False, "allow_input": False})
        self.assert_refused(r, "POST", "/ui/click", "screen",
                            body={"name": "Yes"})
        results = self.batch(r, [{"do": "click", "name": "Yes"},
                                 {"do": "click", "x": 1, "y": 2},
                                 {"do": "sleep", "ms": 1}])
        self.assertEqual([s["ok"] for s in results], [False, False, True])
        self.assertEqual((results[0]["status"], results[0]["permission"]),
                         (403, "screen"))
        self.assertEqual((results[1]["status"], results[1]["permission"]),
                         (403, "input"))
        self.assertEqual(r.backend.actions, [])
        capabilities = r.json("GET", "/info")[2]["capabilities"]
        self.assertNotIn("ui-click", capabilities)
        self.assertNotIn("actions", capabilities)

    def test_a_stored_snapshot_is_no_way_round_the_screen_switch(self):
        r = self.running()
        snapshot = r.json("GET", "/ui?format=json")[2]
        yes = next(e for w in snapshot["windows"] for e in w["elements"]
                   if e["name"] == "Yes")
        r.backend.actions.clear()
        r.agent.set_permission("screen", False)
        payload = self.assert_refused(r, "POST", "/ui/click", "screen",
                                      body={"id": yes["id"]})
        self.assertNotIn("Yes", json.dumps(payload))
        results = self.batch(r, [{"do": "click", "id": yes["id"]}])
        self.assertEqual((results[0]["status"], results[0]["permission"]),
                         (403, "screen"))
        self.assertEqual(r.backend.actions, [])
        # The snapshot was real all along: switch back on, same id works.
        r.agent.set_permission("screen", True)
        status, _, payload = r.json("POST", "/ui/click",
                                    body={"id": yes["id"]})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["clicked"]["name"], "Yes")

    def test_both_on_exactly_as_before(self):
        r = self.running()
        status, _, payload = r.json("POST", "/ui/click",
                                    body={"name": "Yes"})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["clicked"]["name"], "Yes")
        results = self.batch(r, [{"do": "click", "name": "Yes"},
                                 {"do": "click", "x": 1, "y": 2}])
        self.assertEqual([s["ok"] for s in results], [True, True])
        self.assertEqual(results[0]["clicked"]["name"], "Yes")
        self.assertIn("ui-click", r.json("GET", "/info")[2]["capabilities"])


# --------------------------------------------------------------------------
# /actions: one step, one switch
# --------------------------------------------------------------------------

class TestActionsPermissions(Case):
    pair_first = False

    def batch(self, r, actions, **extra):
        status, _, payload = r.json("POST", "/actions",
                                    body={"actions": actions, **extra})
        self.assertEqual(status, 200, payload)
        return payload

    def test_screen_off_fails_only_the_wait_step(self):
        r = self.make(config={"allow_screen": False})
        r.pair()
        payload = self.batch(r, [{"do": "sleep", "ms": 1},
                                 {"do": "click", "x": 1, "y": 2},
                                 {"do": "wait", "element": "Yes",
                                  "timeout": 2}],
                             stop_on_error=False)
        self.assertEqual([s["ok"] for s in payload["results"]],
                         [True, True, False])
        self.assertEqual(payload["results"][2]["status"], 403)
        self.assertEqual(payload["results"][2]["permission"], "screen")

    def test_return_ui_or_changes_refused_without_breaking_the_batch(self):
        r = self.make(config={"allow_screen": False})
        r.pair()
        payload = self.batch(r, [{"do": "click", "x": 1, "y": 2}],
                             **{"return": "ui"})
        self.assertTrue(payload["ok"], payload)     # the step ran, and stands
        self.assertNotIn("ui", payload)
        self.assertIn("turned off screen access", payload["ui_error"])
        payload = self.batch(r, [{"do": "sleep", "ms": 1}],
                             **{"return": "changes"})
        self.assertTrue(payload["ok"], payload)
        self.assertNotIn("changes", payload)
        self.assertIn("turned off screen access", payload["changes_error"])

    def test_input_off_fails_every_input_step_and_only_those(self):
        r = self.make(config={"allow_input": False})
        r.pair()
        steps = [{"do": "click", "x": 1, "y": 2},
                 {"do": "click", "name": "Yes"},
                 {"do": "type", "text": "hello"},
                 {"do": "key", "key": "enter"},
                 {"do": "scroll", "amount": 3},
                 {"do": "move", "x": 1, "y": 2},
                 {"do": "drag", "x1": 0, "y1": 0, "x2": 5, "y2": 5},
                 {"do": "open", "target": "https://example.invalid/"},
                 {"do": "sleep", "ms": 1},
                 {"do": "wait", "element": "Yes", "timeout": 2}]
        payload = self.batch(r, steps, stop_on_error=False)
        self.assertEqual([s["ok"] for s in payload["results"]],
                         [False] * 8 + [True, True])
        for step in payload["results"][:8]:
            self.assertEqual(step["status"], 403, step)
            self.assertEqual(step["permission"], "input", step)
        # The wait looked; nothing was touched.
        self.assertEqual([a for a in r.backend.actions if a[0] != "ui"], [])

    def test_both_off_sleep_still_works_and_old_refusals_stand(self):
        r = self.make(config={"allow_screen": False, "allow_input": False})
        r.pair()
        payload = self.batch(r, [{"do": "sleep", "ms": 1},
                                 {"do": "command", "command": "echo x"},
                                 {"do": "screenshot"},
                                 {"do": "teleport"}],
                             stop_on_error=False)
        self.assertEqual([s["ok"] for s in payload["results"]],
                         [True, False, False, False])
        self.assertIn("POST /command separately",
                      payload["results"][1]["error"])
        self.assertEqual(payload["results"][3]["status"], 400)
        self.assertNotIn("actions",
                         r.json("GET", "/info")[2]["capabilities"])

    def test_a_wait_stops_when_the_screen_switch_goes_off(self):
        self.r.pair()
        self.r.agent.set_permission("screen", False)
        with self.assertRaises(bridge.ApiError) as caught:
            self.r.agent.wait_for({"kind": "changed"}, 5, 0.05)
        self.assertEqual(caught.exception.status, 403)


# --------------------------------------------------------------------------
# Local control: status and pairing
# --------------------------------------------------------------------------

class TestControlStatusAndPairing(Case):
    pair_first = False

    def test_status_says_what_the_app_needs_and_no_secrets(self):
        self.r.agent.record_runtime("127.0.0.1", self.r.port)
        result = self.r.control("status")
        self.assertTrue(result["ok"], result)
        self.assertIsNone(result["error"])
        data = result["data"]
        self.assertEqual(data["version"], "0.4.0")
        self.assertEqual(data["pid"], os.getpid())
        self.assertEqual((data["host"], data["port"]),
                         ("127.0.0.1", self.r.port))
        self.assertFalse(data["paired"])
        self.assertIsNone(data["client_name"])
        self.assertIsNone(data["paired_at"])
        self.assertFalse(data["pairing_open"])
        self.assertIsNone(data["pairing_expires_at"])
        self.assertFalse(data["paused"])
        self.assertEqual(data["permissions"],
                         {"screen": True, "input": True, "files": True,
                          "commands": False})
        self.assertFalse(data["commands_enabled"])
        self.assertRegex(data["started_at"], r"^\d{4}-\d{2}-\d{2}T")
        self.assertIsNone(data["assistant_name"])
        self.assertEqual(data["device_name"], socket.gethostname())
        self.assertNotIn("token", json.dumps(data))
        # The request was consumed; a second look finds nothing to do.
        self.assertFalse((self.r.state_dir / "control-request.json").exists())
        self.assertFalse(self.r.agent.process_control_request())
        # Looking is not an action: a status a second must not flood the log.
        self.assertNotIn("control", self.r.audit())

    def test_status_of_an_agent_that_never_bound_says_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = bridge.Agent(Path(tmp), bridge.FakeBackend(), quiet=True)
            data = agent.handle_control(
                {"id": "a", "action": "status"})["data"]
        self.assertIsNone(data["host"])
        self.assertIsNone(data["port"])
        self.assertIsNone(data["started_at"])

    def test_open_pairing_hands_the_app_a_code_that_really_pairs(self):
        before = time.time()
        result = self.r.control("open_pairing")
        self.assertTrue(result["ok"], result)
        code = result["data"]["code"]
        self.assertRegex(code, CODE)
        expires = result["data"]["pairing_expires_at"]
        self.assertIsInstance(expires, float)
        self.assertAlmostEqual(expires, before + bridge.PAIRING_TTL_SECONDS,
                               delta=5)
        if os.name == "posix":      # the result carries the code
            mode = stat.S_IMODE(
                (self.r.state_dir / "control-result.json").stat().st_mode)
            self.assertEqual(mode, 0o600)
        status = self.r.control("status")["data"]
        self.assertTrue(status["pairing_open"])
        self.assertEqual(status["pairing_expires_at"], expires)
        self.assertNotIn(code, json.dumps(status))

        payload = self.r.pair(code=code)        # the live code, not decor
        self.assertEqual(len(payload["token"]), 64)
        status = self.r.control("status")["data"]
        self.assertTrue(status["paired"])
        self.assertEqual(status["client_name"], "AI assistant")
        self.assertIsNotNone(status["paired_at"])
        self.assertFalse(status["pairing_open"])
        # Audited as the owner, locally -- without the code or the token.
        audit = self.r.audit()
        self.assertIn('"control.open_pairing"', audit)
        self.assertIn('"peer": "local"', audit)
        self.assertNotIn(code, audit)
        self.assertNotIn(code.replace("-", ""), audit)
        self.assertNotIn(payload["token"], audit)

    def test_close_pairing_kills_the_code(self):
        code = self.r.control("open_pairing")["data"]["code"]
        result = self.r.control("close_pairing")
        self.assertEqual(result["data"], {"pairing_open": False})
        status, _, _ = self.r.json("POST", "/pair", token=None,
                                   body={"code": code,
                                         "client_name": "too late"})
        self.assertEqual(status, 403)
        self.assertIsNone(
            self.r.control("status")["data"]["pairing_expires_at"])

    def test_the_paired_client_cannot_reach_local_control(self):
        # The whole safety of the design: control lives in the one folder
        # the file endpoints refuse.
        self.r.pair()
        self.r.control("open_pairing")
        self.r.agent.record_runtime("127.0.0.1", self.r.port)
        for name in ("control-result.json", "runtime.json", "config.json",
                     "state.json"):
            path = self.r.state_dir / name
            status, _, _ = self.r.json(
                "GET", f"/files/download?path={quote(str(path))}")
            self.assertEqual(status, 403, name)
        request = self.r.state_dir / "control-request.json"
        status, _, _ = self.r.json(
            "POST", f"/files/upload?path={quote(str(request))}",
            raw=json.dumps({"id": "x", "action": "revoke"}).encode())
        self.assertEqual(status, 403)
        self.assertFalse(request.exists())


class TestRevoke(Case):
    def test_revoke_ends_the_old_token_for_good(self):
        token = self.r.token
        self.assertEqual(self.r.json("GET", "/info")[0], 200)
        self.r.control("open_pairing")      # a live code must die too
        result = self.r.control("revoke")
        self.assertEqual(result["data"], {"paired": False,
                                          "pairing_open": False,
                                          "was_paired": True})
        self.assertEqual(self.r.json("GET", "/info")[0], 401)
        self.assertEqual(json.loads(
            (self.r.state_dir / "state.json").read_text("utf-8")), {})
        # And after a restart, not just in this run's memory.
        again = bridge.Agent(self.r.state_dir, bridge.FakeBackend(),
                             quiet=True)
        self.assertFalse(again.paired)
        self.assertFalse(again.check_token(f"Bearer {token}"))
        self.assertFalse(self.r.control("revoke")["data"]["was_paired"])
        self.assertIn('"control.revoke"', self.r.audit())
        self.assertNotIn(token, self.r.audit())


# --------------------------------------------------------------------------
# Local control: switches and settings
# --------------------------------------------------------------------------

class TestControlSetPermission(Case):
    config = {"device_name": "Imran PC", "owner_username": "owner",
              "something_of_the_owners": {"kept": True}}

    def test_live_and_persisted_other_keys_untouched(self):
        result = self.r.control("set_permission",
                                {"name": "screen", "enabled": False})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["permissions"]["screen"], False)
        self.assertFalse(result["data"]["commands_enabled"])
        self.assert_refused(self.r, "GET", "/screenshot", "screen")
        on_disk = self.r.config_on_disk()
        self.assertEqual(on_disk["allow_screen"], False)
        self.assertEqual(on_disk["device_name"], "Imran PC")
        self.assertEqual(on_disk["owner_username"], "owner")
        self.assertEqual(on_disk["something_of_the_owners"], {"kept": True})
        # The next run starts with the owner's switch where they left it.
        again = bridge.Agent(self.r.state_dir, bridge.FakeBackend(),
                             quiet=True)
        self.assertFalse(again.permissions()["screen"])

        self.r.control("set_permission", {"name": "screen", "enabled": True})
        self.assertEqual(self.r.request("GET", "/screenshot")[0], 200)
        self.assertEqual(self.r.config_on_disk()["allow_screen"], True)
        self.assertIn('"control.set_permission"', self.r.audit())

    def test_a_key_added_to_the_file_since_startup_is_kept(self):
        on_disk = self.r.config_on_disk()
        on_disk["added_later"] = "by hand"
        (self.r.state_dir / "config.json").write_text(json.dumps(on_disk))
        self.r.control("set_permission", {"name": "files", "enabled": False})
        self.assertEqual(self.r.config_on_disk()["added_later"], "by hand")
        self.assert_refused(self.r, "GET", "/files", "files")

    def test_the_owners_switch_wins_over_allow_commands(self):
        r = self.make(allow_commands=True)      # started with the flag
        r.pair()
        command = {"command": f'"{sys.executable}" -c "print(1)"'}
        self.assertEqual(r.json("POST", "/command", body=command)[0], 200)
        result = r.control("set_permission",
                           {"name": "commands", "enabled": False})
        self.assertFalse(result["data"]["commands_enabled"])
        self.assert_refused(r, "POST", "/command", "commands", body=command)
        self.assertEqual(r.config_on_disk()["allow_commands"], False)
        r.control("set_permission", {"name": "commands", "enabled": True})
        self.assertEqual(r.json("POST", "/command", body=command)[0], 200)
        self.assertTrue(r.agent.commands_enabled)

    def test_bad_switch_requests_change_nothing(self):
        for args in ({"name": "everything", "enabled": False},
                     {"name": "screen", "enabled": 0},
                     {"name": "screen", "enabled": "no"},
                     {"name": "screen"},
                     {"enabled": False},
                     {}):
            result = self.r.control("set_permission", args)
            self.assertFalse(result["ok"], args)
            self.assertTrue(result["error"], args)
        self.assertTrue(self.r.agent.permissions()["screen"])
        self.assertNotIn("allow_screen", self.r.config_on_disk())

    def test_a_broken_config_is_left_exactly_as_it_is(self):
        (self.r.state_dir / "config.json").write_text("{not json",
                                                      encoding="utf-8")
        result = self.r.control("set_permission",
                                {"name": "screen", "enabled": False})
        self.assertFalse(result["ok"])
        self.assertIn("not valid JSON", result["error"])
        self.assertEqual((self.r.state_dir / "config.json")
                         .read_text("utf-8"), "{not json")
        self.assertTrue(self.r.agent.permissions()["screen"])   # nor live


class TestControlSetSettings(Case):
    config = {"owner_username": "owner"}

    def test_names_live_and_persisted_then_cleared(self):
        result = self.r.control("set_settings",
                                {"assistant_name": "  আমার সহকারী  ",
                                 "device_name": "দোকানের PC"})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"], {"assistant_name": "আমার সহকারী",
                                          "device_name": "দোকানের PC"})
        self.assertEqual(self.r.agent.assistant_name, "আমার সহকারী")
        self.assertEqual(self.r.json("GET", "/info")[2]["device_name"],
                         "দোকানের PC")
        on_disk = self.r.config_on_disk()
        self.assertEqual(on_disk["assistant_name"], "আমার সহকারী")
        self.assertEqual(on_disk["owner_username"], "owner")
        # The log says which fields moved, not what they say.
        self.assertIn('"control.set_settings"', self.r.audit())
        self.assertNotIn("দোকানের PC", self.r.audit())

        result = self.r.control("set_settings",
                                {"assistant_name": "", "device_name": None})
        self.assertEqual(result["data"]["assistant_name"], None)
        self.assertEqual(result["data"]["device_name"], socket.gethostname())
        on_disk = self.r.config_on_disk()
        self.assertNotIn("assistant_name", on_disk)
        self.assertNotIn("device_name", on_disk)
        self.assertEqual(on_disk["owner_username"], "owner")

    def test_one_name_at_a_time_and_cleaning(self):
        self.r.control("set_settings", {"device_name": "PC"})
        result = self.r.control("set_settings",
                                {"assistant_name": "Mi\x01na" + "x" * 200})
        self.assertEqual(len(result["data"]["assistant_name"]), 80)
        self.assertTrue(result["data"]["assistant_name"].startswith("Mina"))
        self.assertEqual(result["data"]["device_name"], "PC")   # untouched

    def test_bad_settings_change_nothing(self):
        for args in ({}, {"theme": "dark"}, {"assistant_name": 7},
                     {"device_name": ["PC"]}, {"assistant_name": "\x01\x02"}):
            result = self.r.control("set_settings", args)
            self.assertFalse(result["ok"], args)
            self.assertTrue(result["error"], args)
        self.assertEqual(self.r.config_on_disk(), {"owner_username": "owner"})


# --------------------------------------------------------------------------
# Local control: bad files, shutdown, the watcher thread
# --------------------------------------------------------------------------

class TestControlRobustness(Case):
    def raw_result(self, raw: bytes, age_seconds: float = 0.0) -> dict:
        self.r.write_request(raw, age_seconds=age_seconds)
        self.assertTrue(self.r.agent.process_control_request())
        return json.loads(
            (self.r.state_dir / "control-result.json").read_text("utf-8"))

    def test_broken_and_odd_requests_answer_and_the_agent_lives(self):
        cases = [
            (b"{not json", None, "not valid JSON"),
            (b"\xff\xfe\x00", None, "not valid JSON"),
            (json.dumps(["status"]).encode(), None, "JSON object"),
            (json.dumps({"action": "status"}).encode(), None, "needs an id"),
            (json.dumps({"id": "x" * 201, "action": "status"}).encode(),
             None, "needs an id"),
            (json.dumps({"id": "a"}).encode(), "a", "needs an action"),
            (json.dumps({"id": "b", "action": "status",
                         "args": "all"}).encode(), "b", "args must be"),
            (json.dumps({"id": "c", "action": "explode"}).encode(),
             "c", "unknown action"),
        ]
        for raw, request_id, message in cases:
            result = self.raw_result(raw)
            self.assertFalse(result["ok"], raw)
            self.assertEqual(result["id"], request_id, raw)
            self.assertIn(message, result["error"], raw)
            self.assertEqual(result["data"], {})
            self.assertFalse(
                (self.r.state_dir / "control-request.json").exists())
        # Still serving, still controllable, and the failures were logged.
        self.assertEqual(self.r.json("GET", "/info")[0], 200)
        self.assertTrue(self.r.control("status")["ok"])
        self.assertIn('"control"', self.r.audit())

    def test_an_oversize_request_is_not_read(self):
        result = self.raw_result(b'{"id": "a", "action": "status", "pad": "'
                                 + b"x" * bridge.CONTROL_MAX_BYTES + b'"}')
        self.assertFalse(result["ok"])
        self.assertIsNone(result["id"])
        self.assertIn("larger than", result["error"])

    def test_a_stale_request_never_fires(self):
        # A revoke left over from an earlier run must not disconnect the
        # owner now -- but its id goes back, so the app can ask again.
        result = self.raw_result(
            json.dumps({"id": "old", "action": "revoke"}).encode(),
            age_seconds=bridge.CONTROL_MAX_AGE_SECONDS + 600)
        self.assertFalse(result["ok"])
        self.assertEqual(result["id"], "old")
        self.assertIn("too old", result["error"])
        self.assertTrue(self.r.agent.paired)
        self.assertEqual(self.r.json("GET", "/info")[0], 200)

    def test_shutdown_answers_first_then_stops(self):
        seen = []

        def callback():
            # The result must already be readable when stopping begins.
            seen.append(json.loads(
                (self.r.state_dir / "control-result.json").read_text("utf-8")))
            # And a request written now is a new request, not deleted.
            self.r.write_request(json.dumps(
                {"id": "next", "action": "status"}).encode())

        self.r.agent.shutdown_callback = callback
        result = self.r.control("shutdown")
        self.assertEqual(result["data"], {"shutting_down": True})
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0]["ok"])
        self.assertTrue((self.r.state_dir / "control-request.json").exists())
        self.assertIn('"control.shutdown"', self.r.audit())

    def test_shutdown_without_a_server_is_an_honest_error(self):
        self.assertIsNone(self.r.agent.shutdown_callback)
        result = self.r.control("shutdown")
        self.assertFalse(result["ok"])
        self.assertIn("close its window", result["error"])

    def test_the_watcher_thread_picks_requests_up(self):
        self.r.agent.start_control_watcher(poll=0.05)
        self.r.write_request(json.dumps(
            {"id": "watched", "action": "set_permission",
             "args": {"name": "input", "enabled": False}}).encode())
        deadline = time.time() + 5
        result = None
        while time.time() < deadline:
            path = self.r.state_dir / "control-result.json"
            if path.exists():
                result = json.loads(path.read_text("utf-8"))
                if result["id"] == "watched":
                    break
            time.sleep(0.05)
        self.r.agent.stop_control_watcher()
        self.assertIsNotNone(result)
        self.assertEqual(result["id"], "watched")
        self.assertTrue(result["ok"], result)
        self.assert_refused(self.r, "POST", "/mouse/click", "input",
                            body={"x": 1, "y": 2})


# --------------------------------------------------------------------------
# runtime.json, and a whole agent the way the app runs it
# --------------------------------------------------------------------------

class TestRuntimeFile(Case):
    def test_written_whole_and_removed_only_by_its_owner(self):
        payload = self.r.agent.record_runtime("100.101.2.3", 8765)
        path = self.r.state_dir / "runtime.json"
        self.assertEqual(json.loads(path.read_text("utf-8")), payload)
        self.assertEqual(set(payload), {"pid", "host", "port", "version",
                                        "started_at"})
        self.assertEqual(payload["version"], "0.4.0")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

        other = dict(payload, pid=os.getpid() + 1)   # another agent's now
        path.write_text(json.dumps(other))
        self.assertFalse(self.r.agent.clear_runtime_file())
        self.assertTrue(path.exists())

        path.write_text(json.dumps(payload))
        self.assertTrue(self.r.agent.clear_runtime_file())
        self.assertFalse(path.exists())
        self.assertFalse(self.r.agent.clear_runtime_file())     # already gone


class TestAgentProcessTheAppWay(unittest.TestCase):
    def test_quiet_banner_runtime_control_and_clean_shutdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_dir = root / "state"
            with socket.socket() as probe:      # a port nobody is using
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            log = open(root / "agent.log", "w", encoding="utf-8")
            proc = subprocess.Popen(
                [sys.executable, str(AGENT_PY), "--localhost", "--fake",
                 "--quiet-banner", "--port", str(port),
                 "--state-dir", str(state_dir)],
                stdout=log, stderr=subprocess.STDOUT)
            try:
                def wait_for(path, wanted=None, seconds=15):
                    deadline = time.time() + seconds
                    while time.time() < deadline:
                        if proc.poll() is not None:
                            break
                        if path.exists():
                            try:
                                data = json.loads(path.read_text("utf-8"))
                            except (OSError, ValueError):
                                data = None
                            if data is not None and (wanted is None
                                                     or wanted(data)):
                                return data
                        time.sleep(0.05)
                    raise AssertionError(f"{path.name} never arrived")

                runtime = wait_for(state_dir / "runtime.json")
                self.assertEqual(runtime["pid"], proc.pid)
                self.assertEqual((runtime["host"], runtime["port"]),
                                 ("127.0.0.1", port))
                self.assertEqual(runtime["version"], "0.4.0")

                def ask(request_id, action, args=None):
                    (state_dir / "control-request.json").write_text(
                        json.dumps({"id": request_id, "action": action,
                                    "args": args or {}}), encoding="utf-8")
                    return wait_for(state_dir / "control-result.json",
                                    lambda d: d.get("id") == request_id)

                status = ask("s1", "status")
                self.assertTrue(status["ok"], status)
                self.assertEqual(status["data"]["port"], port)
                self.assertTrue(status["data"]["pairing_open"])  # first run
                code = ask("p1", "open_pairing")["data"]["code"]
                self.assertRegex(code, CODE)

                conn = http.client.HTTPConnection("127.0.0.1", port,
                                                  timeout=5)
                try:
                    conn.request("POST", "/pair",
                                 body=json.dumps({"code": code,
                                                  "client_name": "app test"}),
                                 headers={"Content-Type":
                                          "application/json"})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200, response.read())
                finally:
                    conn.close()

                result = ask("bye", "shutdown")
                self.assertTrue(result["ok"], result)
                self.assertEqual(proc.wait(timeout=15), 0)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                log.close()
            # A clean stop takes its runtime file with it, and the log the
            # app keeps holds no banner and no pairing code.
            self.assertFalse((state_dir / "runtime.json").exists())
            text = (root / "agent.log").read_text("utf-8")
            self.assertIn(f"Techseba Bridge 0.4.0 listening on "
                          f"http://127.0.0.1:{port}", text)
            self.assertNotIn("PAIRING CODE", text)
            self.assertNotIn(code, text)
            self.assertNotIn(code, (state_dir / "audit.jsonl")
                             .read_text("utf-8"))

    def test_quiet_banner_is_off_by_default(self):
        self.assertFalse(bridge.build_parser().parse_args([]).quiet_banner)
        self.assertTrue(bridge.build_parser()
                        .parse_args(["--quiet-banner"]).quiet_banner)


if __name__ == "__main__":
    unittest.main()
