#!/usr/bin/env python3
"""Tests for the token-efficient protocol (0.3.0), agent side.

/observe, /ui, /ui/click, /text, /screen/changes, region and preview
screenshots, /wait and /actions -- over real HTTP against the fake
backend, whose fixed tree has a Yes button in two windows, a password
field with a trap in it, a disabled button and a canvas mode.

What this cannot prove, and does not claim to: the Windows UI Automation
PowerShell script and the Win32 fallback need a real Windows PC, and
AT-SPI needs a real Linux desktop.  What IS pinned down here is everything
around them -- the script's password guard and shape, the window-list
parsers against recorded tool output, the AT-SPI walk against a stub bus,
and the one normalise_ui() gate every backend's tree passes through.

Run:  python3 -m unittest discover -s tests -v
"""

import http.client
import json
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))
import techseba_bridge_agent as bridge  # noqa: E402

SECRET = "fake-secret-that-must-never-appear"


class RunningAgent:
    """An agent + fake backend serving on 127.0.0.1:<ephemeral>."""

    def __init__(self, backend=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name) / "state"
        self.state_dir.mkdir()
        self.backend = backend if backend is not None else bridge.FakeBackend()
        self.agent = bridge.Agent(self.state_dir, self.backend, quiet=True)
        self.server = bridge.create_server("127.0.0.1", 0, self.agent)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05},
                                       daemon=True)
        self.thread.start()
        self.token = None

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, token="current"):
        payload, headers = None, {}
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token == "current":
            token = self.token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            conn.request(method, path, body=payload, headers=headers)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def json(self, method, path, **kwargs):
        status, headers, data = self.request(method, path, **kwargs)
        return status, headers, json.loads(data.decode()) if data else {}

    def text(self, method, path, **kwargs):
        status, headers, data = self.request(method, path, **kwargs)
        return status, headers, data.decode("utf-8")

    def pair(self):
        code = self.agent.open_pairing()
        status, _, payload = self.json(
            "POST", "/pair", token=None,
            body={"code": code, "client_name": "AI assistant"})
        assert status == 200, payload
        self.token = payload["token"]

    def audit(self) -> str:
        path = self.state_dir / "audit.jsonl"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def clicks(self):
        return [a for a in self.backend.actions if a[0] == "click"]


class Case(unittest.TestCase):
    def setUp(self):
        self.r = RunningAgent()
        self.addCleanup(self.r.close)
        self.r.pair()


def png_dimensions(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


# --------------------------------------------------------------------------
# /ui
# --------------------------------------------------------------------------

class TestUi(Case):
    def test_text_is_a_few_lines_with_click_centres(self):
        status, headers, text = self.r.text("GET", "/ui")
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers["Content-Type"])
        lines = text.splitlines()
        self.assertRegex(lines[0], r"^# ui [0-9a-f]{12} 10 elements source=fake$")
        self.assertEqual(
            lines[1],
            'w1 "report.txt - Fake Editor" app=fake-editor '
            "[120,90,560,420] active")
        self.assertIn('  e7 button "Yes" @300,470 [240,450,120,40]', lines)
        self.assertIn("আপনার কাজ এখনো সেভ হয়নি", text)     # Bengali survives
        self.assertIn('value="report.txt"', text)
        self.assertIn("checked", text)
        self.assertIn("disabled", text)
        # An unnamed pane and an offscreen button are token waste, dropped.
        self.assertNotIn("pane", text)
        self.assertNotIn("Hidden", text)
        self.assertLess(len(text), 1200)        # the point of the exercise

    def test_password_value_never_appears_anywhere(self):
        for path in ("/ui", "/ui?format=json", "/ui?scope=all", "/text",
                     "/observe", "/observe?format=json"):
            _, _, body = self.r.text("GET", path)
            self.assertNotIn(SECRET, body, path)
        _, _, text = self.r.text("GET", "/ui")
        self.assertIn('value="[password]"', text)   # the field still exists
        self.assertNotIn(SECRET, self.r.audit())

    def test_json_shape_and_no_document_text(self):
        status, _, payload = self.r.json("GET", "/ui?format=json")
        self.assertEqual(status, 200)
        self.assertTrue(payload["changed"])
        self.assertEqual(payload["count"], 10)
        self.assertEqual(payload["source"], "fake")
        window = payload["windows"][0]
        self.assertEqual(
            {k: window[k] for k in ("id", "title", "app", "rect")},
            {"id": "w1", "title": "report.txt - Fake Editor",
             "app": "fake-editor", "rect": [120, 90, 560, 420]})
        yes = next(e for e in window["elements"] if e["name"] == "Yes")
        self.assertEqual(yes, {"id": "e7", "role": "button", "name": "Yes",
                               "rect": [240, 450, 120, 40],
                               "center": [300, 470], "enabled": True})
        password = next(e for e in window["elements"] if e["name"] == "Password")
        self.assertEqual(password["value"], "[password]")
        self.assertTrue(password["password"])
        # Long document content belongs to /text, not to every /ui call.
        self.assertNotIn("Monthly report", json.dumps(payload))

    def test_unchanged_is_tiny_in_both_formats(self):
        _, _, first = self.r.text("GET", "/ui")
        snapshot_hash = first.split()[2]
        status, _, text = self.r.text("GET", f"/ui?since={snapshot_hash}")
        self.assertEqual(status, 200)
        self.assertEqual(text, f"unchanged {snapshot_hash}\n")
        _, _, payload = self.r.json(
            "GET", f"/ui?format=json&since={snapshot_hash}")
        self.assertEqual(payload, {"changed": False, "hash": snapshot_hash})
        # A different hash means the whole tree again.
        _, _, text = self.r.text("GET", "/ui?since=000000000000")
        self.assertIn("elements", text.splitlines()[0])

    def test_hash_changes_when_the_screen_does(self):
        _, _, before = self.r.json("GET", "/ui?format=json")
        self.r.backend.ui_mode = "canvas"
        _, _, after = self.r.json("GET", "/ui?format=json")
        self.assertNotEqual(before["hash"], after["hash"])
        self.assertEqual(after["count"], 0)

    def test_scope_interactive_and_truncation(self):
        _, _, payload = self.r.json("GET", "/ui?format=json&scope=all")
        self.assertEqual([w["id"] for w in payload["windows"]], ["w1", "w2"])
        self.assertEqual(payload["count"], 14)
        _, _, payload = self.r.json("GET", "/ui?format=json&interactive=1")
        roles = {e["role"] for e in payload["windows"][0]["elements"]}
        self.assertNotIn("text", roles)
        self.assertIn("button", roles)
        _, _, text = self.r.text("GET", "/ui?max=3")
        self.assertIn("# truncated: showing 3 of 10 elements", text)
        self.assertEqual(len([l for l in text.splitlines()
                              if l.startswith("  e")]), 3)
        _, _, payload = self.r.json("GET", "/ui?format=json&max=3")
        self.assertTrue(payload["truncated"])
        self.assertEqual(payload["shown"], 3)
        self.assertEqual(payload["count"], 10)      # the truth, not the cut

    def test_bad_parameters_are_400(self):
        for path in ("/ui?scope=everything", "/ui?max=0", "/ui?max=1001",
                     "/ui?max=banana", "/ui?format=yaml",
                     "/ui?interactive=maybe", "/text?max_chars=5",
                     "/text?max_chars=99999", "/observe?max_chars=10"):
            self.assertEqual(self.r.json("GET", path)[0], 400, path)


class TestUiClick(Case):
    def test_click_by_name(self):
        status, _, payload = self.r.json("POST", "/ui/click",
                                         body={"name": "Yes"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["clicked"],
                         {"id": "e7", "role": "button", "name": "Yes",
                          "center": [300, 470]})
        self.assertEqual(self.r.clicks(), [("click", 300, 470, "left", 1)])

    def test_click_by_id_after_a_snapshot(self):
        self.r.text("GET", "/ui")
        status, _, payload = self.r.json(
            "POST", "/ui/click",
            body={"id": "e9", "button": "right", "count": 2})
        self.assertEqual(status, 200)
        self.assertEqual(payload["clicked"]["name"], "Cancel")
        self.assertEqual(self.r.clicks(), [("click", 580, 470, "right", 2)])

    def test_id_without_a_snapshot_or_a_stale_one_is_409(self):
        status, _, payload = self.r.json("POST", "/ui/click",
                                         body={"id": "e7"})
        self.assertEqual(status, 409)
        self.assertIn("GET /ui first", payload["error"])
        self.r.text("GET", "/ui")
        self.r.agent._ui_snapshot["taken_at"] -= bridge.UI_SNAPSHOT_TTL + 60
        status, _, payload = self.r.json("POST", "/ui/click",
                                         body={"id": "e7"})
        self.assertEqual(status, 409)
        self.assertIn("old", payload["error"])
        self.assertEqual(self.r.clicks(), [])       # nothing was clicked

    def test_id_with_the_wrong_hash_and_unknown_id(self):
        _, _, payload = self.r.json("GET", "/ui?format=json")
        self.assertEqual(self.r.json(
            "POST", "/ui/click",
            body={"id": "e7", "hash": "000000000000"})[0], 409)
        self.assertEqual(self.r.json(
            "POST", "/ui/click",
            body={"id": "e7", "hash": payload["hash"]})[0], 200)
        self.assertEqual(self.r.json("POST", "/ui/click",
                                     body={"id": "e999"})[0], 404)
        self.assertEqual(self.r.json("POST", "/ui/click",
                                     body={"id": "yes"})[0], 400)

    def test_ambiguity_is_409_with_clickable_candidates(self):
        status, _, payload = self.r.json(
            "POST", "/ui/click", body={"name": "Yes", "scope": "all"})
        self.assertEqual(status, 409)
        self.assertEqual(len(payload["candidates"]), 2)
        self.assertEqual({c["window"] for c in payload["candidates"]},
                         {"report.txt - Fake Editor", "Techseba - Fake Browser"})
        self.assertEqual(self.r.clicks(), [])       # never a silent guess
        # The candidate ids come from the stored snapshot, so they work.
        browser_yes = next(c for c in payload["candidates"]
                           if "Browser" in c["window"])
        status, _, _ = self.r.json("POST", "/ui/click",
                                   body={"id": browser_yes["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(self.r.clicks()[0][1:3], tuple(browser_yes["center"]))

    def test_not_found_disabled_and_role_filter(self):
        self.assertEqual(self.r.json("POST", "/ui/click",
                                     body={"name": "Explode"})[0], 404)
        status, _, payload = self.r.json("POST", "/ui/click",
                                         body={"name": "Delete"})
        self.assertEqual(status, 409)
        self.assertIn("disabled", payload["error"])
        self.assertEqual(self.r.json(
            "POST", "/ui/click",
            body={"name": "Yes", "role": "edit"})[0], 404)
        self.assertEqual(self.r.json(
            "POST", "/ui/click",
            body={"name": "yes", "role": "button"})[0], 200)   # case-insensitive
        self.assertEqual(self.r.json("POST", "/ui/click", body={})[0], 400)
        self.assertEqual(self.r.json(
            "POST", "/ui/click", body={"id": "e7", "name": "Yes"})[0], 400)

    def test_exact_name_beats_partial(self):
        self.r.backend.fake_ui = {"source": "fake", "windows": [{
            "title": "T", "app": "t", "rect": [0, 0, 400, 300], "active": True,
            "elements": [
                {"role": "button", "name": "Save", "rect": [10, 10, 80, 30]},
                {"role": "button", "name": "Save as…",
                 "rect": [10, 60, 80, 30]}]}]}
        status, _, payload = self.r.json("POST", "/ui/click",
                                         body={"name": "Save"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["clicked"]["name"], "Save")
        # A partial name that matches both is still ambiguous.
        self.assertEqual(self.r.json("POST", "/ui/click",
                                     body={"name": "Sav"})[0], 409)


# --------------------------------------------------------------------------
# /text, /screen/changes, region and preview screenshots
# --------------------------------------------------------------------------

class TestText(Case):
    def test_readable_text_with_the_document_and_no_password(self):
        status, _, text = self.r.text("GET", "/text")
        self.assertEqual(status, 200)
        self.assertIn("# report.txt - Fake Editor (fake-editor)", text)
        self.assertIn("You have unsaved changes.", text)
        self.assertIn("Monthly report\nSales were good.", text)
        self.assertIn("File name: report.txt", text)
        self.assertIn("controls: ", text)
        self.assertIn("Yes", text)
        self.assertNotIn("Password", text)
        self.assertNotIn(SECRET, text)

    def test_max_chars_and_all_windows(self):
        _, _, text = self.r.text("GET", "/text?max_chars=120")
        self.assertLessEqual(len(text), 121)
        self.assertIn("[truncated]", text)
        _, _, text = self.r.text("GET", "/text?scope=all")
        self.assertIn("Welcome to the fake page.", text)


class TestScreenChanges(Case):
    def test_no_baseline_then_unchanged_then_a_region(self):
        status, _, payload = self.r.json("GET", "/screen/changes")
        self.assertEqual(status, 200)
        self.assertFalse(payload["changed"])
        self.assertTrue(payload["baseline_set"])
        self.assertIn("baseline", payload["note"])
        self.assertEqual(self.r.json("GET", "/screen/changes")[2],
                         {"changed": False})        # a few bytes, as promised

        self.r.backend.frame = 1                    # a box, lower right
        _, _, payload = self.r.json("GET", "/screen/changes")
        self.assertTrue(payload["changed"])
        self.assertEqual(payload["regions"], [[600, 400, 200, 200]])
        self.assertEqual(payload["bounds"], [600, 400, 200, 200])
        self.assertGreater(payload["percent"], 0)
        self.assertLess(payload["percent"], 20)
        # That frame is the baseline now, so the dialog is not news twice.
        self.assertEqual(self.r.json("GET", "/screen/changes")[2],
                         {"changed": False})

        self.r.backend.frame = 2                    # a second box, top left
        _, _, payload = self.r.json("GET", "/screen/changes")
        self.assertTrue(payload["changed"])
        self.assertLess(payload["bounds"][0], 100)
        self.assertLess(payload["bounds"][1], 100)

    def test_a_screenshot_is_the_baseline(self):
        self.assertEqual(self.r.request("GET", "/screenshot")[0], 200)
        self.assertEqual(self.r.json("GET", "/screen/changes")[2],
                         {"changed": False})
        self.r.backend.frame = 1
        self.assertTrue(self.r.json("GET", "/screen/changes")[2]["changed"])
        # A region screenshot counts too: it captured the whole frame.
        self.r.backend.frame = 0
        self.r.request("GET", "/screenshot?region=0,0,100,100")
        self.assertEqual(self.r.json("GET", "/screen/changes")[2],
                         {"changed": False})

    def test_tile_merging_and_a_changed_screen_size(self):
        rectangles = bridge.merge_tiles(
            {(1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2), (9, 8)}, 16, 9)
        self.assertEqual(sorted(rectangles), [[1, 1, 4, 3], [9, 8, 10, 9]])
        old = {"x": 0, "y": 0, "width": 800, "height": 600, "cols": 16,
               "rows": 9, "tiles": [b"a"] * 144}
        new = dict(old, width=1920, height=1080)
        answer = bridge.compare_tiles(old, new)
        self.assertEqual(answer["percent"], 100.0)
        self.assertIn("screen size", answer["note"])
        # Many scattered tiles: regions stay bounded, bounds stay true.
        isolated = {r * 16 + c for r in range(0, 9, 2) for c in range(0, 16, 3)}
        scattered = dict(old, tiles=[b"\x01" * 8 if i in isolated
                                     else b"\x00" * 8 for i in range(144)])
        answer = bridge.compare_tiles(
            dict(old, tiles=[b"\x00" * 8] * 144), scattered)
        self.assertLessEqual(len(answer["regions"]), bridge.SCREEN_MAX_REGIONS)
        self.assertGreater(answer["regions_total"], bridge.SCREEN_MAX_REGIONS)


class TestRegionAndPreview(Case):
    def test_region_is_full_resolution_and_says_where_it_came_from(self):
        status, headers, data = self.r.request(
            "GET", "/screenshot?region=600,400,200,200")
        self.assertEqual(status, 200)
        self.assertEqual(png_dimensions(data), (200, 200))
        self.assertEqual(headers["X-Region-X"], "600")
        self.assertEqual(headers["X-Region-Y"], "400")
        self.assertEqual(headers["X-Region-Width"], "200")
        self.assertEqual(headers["X-Image-Origin-X"], "600")
        self.assertEqual(headers["X-Screen-Width"], "800")   # still the truth
        self.assertEqual(headers["X-Image-Width"], "200")

    def test_region_is_clamped_and_outside_is_400(self):
        status, headers, data = self.r.request(
            "GET", "/screenshot?region=700,500,400,400")
        self.assertEqual(status, 200)
        self.assertEqual(png_dimensions(data), (100, 100))   # to the edge
        self.assertEqual(headers["X-Region-Width"], "100")
        status, headers, data = self.r.request(
            "GET", "/screenshot?region=-50,-50,100,100")
        self.assertEqual(png_dimensions(data), (50, 50))
        self.assertEqual(headers["X-Region-X"], "0")
        for path in ("/screenshot?region=900,0,100,100",
                     "/screenshot?region=0,0,0,100",
                     "/screenshot?region=0,0,100",
                     "/screenshot?region=a,b,c,d",
                     "/screenshot?preview=maybe"):
            self.assertEqual(self.r.json("GET", path)[0], 400, path)

    def test_preview_and_the_old_max_width_behaviour(self):
        _, headers, data = self.r.request("GET", "/screenshot?preview=1")
        self.assertEqual(png_dimensions(data), (640, 480))
        self.assertEqual(headers["X-Screen-Width"], "800")
        _, _, data = self.r.request("GET", "/screenshot?max_width=400")
        self.assertEqual(png_dimensions(data), (400, 300))
        _, _, data = self.r.request("GET", "/screenshot")
        self.assertEqual(png_dimensions(data), (800, 600))
        # max_width larger than the screen still means the screen.
        _, _, data = self.r.request("GET", "/screenshot?max_width=4000")
        self.assertEqual(png_dimensions(data), (800, 600))
        # And a region can be shrunk as well.
        _, headers, data = self.r.request(
            "GET", "/screenshot?region=0,0,400,300&max_width=200")
        self.assertEqual(png_dimensions(data), (200, 150))
        self.assertEqual(headers["X-Region-Width"], "400")
        self.assertEqual(self.r.json("GET", "/screenshot?max_width=banana")[0],
                         400)


# --------------------------------------------------------------------------
# /wait and /actions
# --------------------------------------------------------------------------

class TestWait(Case):
    def test_element_text_and_window(self):
        _, _, payload = self.r.json("POST", "/wait",
                                    body={"element": "Yes", "timeout": 2})
        self.assertTrue(payload["found"])
        self.assertEqual(payload["element"]["center"], [300, 470])
        self.assertIn("waited_ms", payload)
        # Document text and Bengali are text too.
        for wanted in ("Monthly report", "সেভ হয়নি", "unsaved changes"):
            _, _, payload = self.r.json("POST", "/wait",
                                        body={"text": wanted, "timeout": 2})
            self.assertTrue(payload["found"], wanted)
        # A window search looks at all of them without being told to.
        _, _, payload = self.r.json("POST", "/wait",
                                    body={"window": "Fake Browser",
                                          "timeout": 2})
        self.assertTrue(payload["found"])
        self.assertEqual(payload["window"]["app"], "fake-browser")
        # The snapshot it found it in is stored, so the id clicks.
        _, _, payload = self.r.json("POST", "/wait",
                                    body={"element": "Cancel", "timeout": 2})
        self.assertEqual(self.r.json(
            "POST", "/ui/click", body={"id": payload["element"]["id"]})[0], 200)

    def test_not_found_is_an_answer_not_an_error(self):
        started = time.monotonic()
        status, _, payload = self.r.json(
            "POST", "/wait",
            body={"element": "Explode", "timeout": 0.4, "poll": 0.05})
        self.assertEqual(status, 200)
        self.assertFalse(payload["found"])
        self.assertGreaterEqual(payload["waited_ms"], 350)
        self.assertLess(time.monotonic() - started, 5)

    def test_it_really_waits_for_a_later_element_and_a_change(self):
        self.r.backend.ui_mode = "canvas"
        threading.Timer(0.25, setattr,
                        args=(self.r.backend, "ui_mode", "normal")).start()
        _, _, payload = self.r.json(
            "POST", "/wait",
            body={"element": "Yes", "timeout": 5, "poll": 0.05})
        self.assertTrue(payload["found"])
        self.assertGreaterEqual(payload["waited_ms"], 200)

        self.r.request("GET", "/screenshot")        # a baseline
        threading.Timer(0.25, setattr,
                        args=(self.r.backend, "frame", 1)).start()
        _, _, payload = self.r.json(
            "POST", "/wait",
            body={"changed": True, "timeout": 5, "poll": 0.05})
        self.assertTrue(payload["found"])
        self.assertEqual(payload["changes"]["regions"], [[600, 400, 200, 200]])

    def test_wait_validation_and_limits(self):
        for body in ({}, {"text": "x", "element": "y"}, {"changed": False},
                     {"element": "Yes", "timeout": 9999},
                     {"element": "Yes", "timeout": -1},
                     {"element": "Yes", "poll": 0},
                     {"element": "Yes", "poll": 60},
                     {"element": ""}, {"element": "x" * 300},
                     {"element": "Yes", "scope": "everything"}):
            self.assertEqual(self.r.json("POST", "/wait", body=body)[0], 400,
                             body)


class TestActions(Case):
    def test_a_batch_in_one_round_trip_with_the_ui_afterwards(self):
        typed = "আমার গোপন লেখা 12345"
        status, _, payload = self.r.json("POST", "/actions", body={
            "actions": [
                {"do": "click", "name": "File name"},
                {"do": "key", "key": "a", "modifiers": ["ctrl"]},
                {"do": "type", "text": typed},
                {"do": "sleep", "ms": 20},
                {"do": "click", "name": "Yes"},
            ], "return": "ui"})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual([r["i"] for r in payload["results"]], [0, 1, 2, 3, 4])
        self.assertTrue(all(r["ok"] for r in payload["results"]))
        self.assertEqual(payload["results"][2]["chars"], len(typed))
        self.assertEqual(payload["results"][4]["clicked"]["name"], "Yes")
        self.assertIn("# ui ", payload["ui"])
        self.assertEqual(payload["hash"], payload["ui"].split()[2])
        # What was typed is in neither the answer nor the owner's log.
        self.assertNotIn(typed, json.dumps(payload, ensure_ascii=False))
        self.assertNotIn(typed, self.r.audit())
        self.assertIn(("type", typed), self.r.backend.actions)   # but it typed

    def test_stop_on_error_and_carrying_on(self):
        actions = [{"do": "move", "x": 1, "y": 2},
                    {"do": "click", "name": "Explode"},
                    {"do": "move", "x": 3, "y": 4}]
        _, _, payload = self.r.json("POST", "/actions",
                                    body={"actions": actions})
        self.assertFalse(payload["ok"])
        self.assertEqual(len(payload["results"]), 2)      # stopped
        self.assertEqual(payload["results"][1]["status"], 404)
        self.assertNotIn(("move", 3, 4), self.r.backend.actions)

        _, _, payload = self.r.json(
            "POST", "/actions",
            body={"actions": actions, "stop_on_error": False})
        self.assertFalse(payload["ok"])
        self.assertEqual([r["ok"] for r in payload["results"]],
                         [True, False, True])
        self.assertIn(("move", 3, 4), self.r.backend.actions)

    def test_every_kind_and_the_two_refusals(self):
        _, _, payload = self.r.json("POST", "/actions", body={"actions": [
            {"do": "click", "x": 10, "y": 20},
            {"do": "scroll", "amount": 3},               # screen centre
            {"do": "scroll", "x": 5, "y": 5, "amount": -2},
            {"do": "drag", "x1": 0, "y1": 0, "x2": 50, "y2": 50},
            {"do": "open", "target": "https://example.invalid/"},
            {"do": "wait", "element": "Yes", "timeout": 2},
        ], "return": "changes"})
        self.assertTrue(payload["ok"], payload)
        self.assertIn(("scroll", 400, 300, 3), self.r.backend.actions)
        self.assertIn("changed", payload["changes"])

        # A batch is never a quieter door to commands, and never base64.
        _, _, payload = self.r.json("POST", "/actions", body={
            "actions": [{"do": "command", "command": "echo x"},
                        {"do": "screenshot"},
                        {"do": "open", "target": "javascript:alert(1)"},
                        {"do": "teleport"}],
            "stop_on_error": False})
        self.assertEqual([r["ok"] for r in payload["results"]], [False] * 4)
        self.assertIn("POST /command separately", payload["results"][0]["error"])
        self.assertIn("base64", payload["results"][1]["error"])

    def test_a_failed_wait_stops_the_batch(self):
        _, _, payload = self.r.json("POST", "/actions", body={"actions": [
            {"do": "wait", "element": "Explode", "timeout": 0.3,
             "poll": 0.05},
            {"do": "click", "name": "Yes"}]})
        self.assertEqual(len(payload["results"]), 1)
        self.assertEqual(payload["results"][0]["status"], 408)
        self.assertEqual(self.r.clicks(), [])

    def test_batch_limits(self):
        for body in ({"actions": []}, {"actions": "click"},
                     {"actions": [{"do": "sleep", "ms": 1}] * 51},
                     {"actions": [{"do": "sleep", "ms": 1}],
                      "return": "screenshot"},
                     {"actions": [{"do": "sleep", "ms": 1}],
                      "stop_on_error": "yes"},
                     {"actions": ["click"]}):
            self.assertEqual(self.r.json("POST", "/actions", body=body)[0],
                             400, body)
        # Over-long steps fail as steps, with the limit named.
        _, _, payload = self.r.json("POST", "/actions", body={
            "actions": [{"do": "sleep", "ms": 999_999},
                        {"do": "type", "text": "x" * 30_000},
                        {"do": "wait", "element": "Yes", "timeout": 9999}],
            "stop_on_error": False})
        self.assertEqual([r["ok"] for r in payload["results"]], [False] * 3)
        # seconds is accepted as well as ms, under the same cap.
        _, _, payload = self.r.json("POST", "/actions", body={
            "actions": [{"do": "sleep", "seconds": 0.01},
                        {"do": "sleep", "seconds": 999}],
            "stop_on_error": False})
        self.assertEqual([r["ok"] for r in payload["results"]], [True, False])


# --------------------------------------------------------------------------
# /observe, auth, PAUSED, capabilities
# --------------------------------------------------------------------------

class TestObserve(Case):
    def test_a_real_dialog_is_ui_mode(self):
        status, _, text = self.r.text("GET", "/observe")
        self.assertEqual(status, 200)
        self.assertTrue(text.startswith("mode: ui\n# ui "))
        self.assertIn('button "Yes"', text)
        _, _, payload = self.r.json("GET", "/observe?format=json")
        self.assertEqual(payload["mode"], "ui")
        self.assertEqual(payload["count"], 10)
        self.assertIn('button "Yes"', payload["ui"])
        # Its ids are the stored snapshot's, so the next call can click one.
        self.assertEqual(self.r.json("POST", "/ui/click",
                                     body={"id": "e7"})[0], 200)

    def test_a_canvas_asks_for_a_screenshot_and_says_which_window(self):
        self.r.backend.ui_mode = "canvas"
        _, _, text = self.r.text("GET", "/observe")
        self.assertTrue(text.startswith("mode: screenshot-needed\n"))
        self.assertIn('w1 "Fake canvas game" app=fake-game [0,0,800,600]', text)
        self.assertIn("preview=1", text)
        self.assertIn("region=x,y,w,h", text)
        _, _, payload = self.r.json("GET", "/observe?format=json")
        self.assertEqual(payload["mode"], "screenshot-needed")
        self.assertEqual(payload["windows"][0]["title"], "Fake canvas game")
        self.assertIn("canvas", payload["reason"])

    def test_no_accessibility_at_all_is_still_an_answer(self):
        class NoUi(bridge.FakeBackend):
            def ui_available(self):
                return False

            def ui_tree(self, scope="active", limit=600):
                raise bridge.ApiError(501, "elements cannot be read here")

        r = RunningAgent(backend=NoUi())
        self.addCleanup(r.close)
        r.pair()
        self.assertEqual(r.json("GET", "/ui")[0], 501)
        status, _, text = r.text("GET", "/observe")
        self.assertEqual(status, 200)
        self.assertIn("mode: screenshot-needed", text)
        self.assertIn("elements cannot be read here", text)
        info = r.json("GET", "/info")[2]
        self.assertNotIn("ui", info["capabilities"])
        self.assertIn("observe", info["capabilities"])

    def test_max_chars_and_a_small_dialog_is_still_rich(self):
        _, _, text = self.r.text("GET", "/observe?max_chars=300")
        self.assertLessEqual(len(text), 340)
        self.assertIn("truncated to max_chars", text)
        self.assertTrue(text.startswith("mode: ui\n"))
        # Two buttons are enough: a screenshot for Yes/No is the waste.
        self.r.backend.fake_ui = {"source": "fake", "windows": [{
            "title": "Sure?", "app": "t", "rect": [0, 0, 300, 150],
            "active": True, "elements": [
                {"role": "button", "name": "Yes", "rect": [10, 90, 80, 30]},
                {"role": "button", "name": "No", "rect": [110, 90, 80, 30]}]}]}
        self.assertTrue(self.r.text("GET", "/observe")[2]
                        .startswith("mode: ui\n"))


class TestAuthPausedAndInfo(Case):
    NEW = [("GET", "/ui", None), ("GET", "/text", None),
           ("GET", "/observe", None), ("GET", "/screen/changes", None),
           ("POST", "/ui/click", {"name": "Yes"}),
           ("POST", "/wait", {"element": "Yes", "timeout": 1}),
           ("POST", "/actions", {"actions": [{"do": "sleep", "ms": 1}]})]

    def test_everything_new_is_behind_the_token(self):
        for method, path, body in self.NEW:
            self.assertEqual(
                self.r.json(method, path, body=body, token=None)[0], 401, path)
            self.assertEqual(
                self.r.json(method, path, body=body, token="wrong")[0], 401,
                path)

    def test_paused_stops_looking_as_well_as_touching(self):
        (self.r.state_dir / "PAUSED").write_text("paused by the owner\n")
        for method, path, body in self.NEW + [
                ("GET", "/screenshot?preview=1", None),
                ("GET", "/screenshot?region=0,0,10,10", None)]:
            self.assertEqual(self.r.json(method, path, body=body)[0], 403, path)
        self.assertEqual(self.r.json("GET", "/info")[0], 200)
        self.assertEqual(self.r.backend.actions, [])

    def test_info_capabilities_and_version(self):
        info = self.r.json("GET", "/info")[2]
        self.assertEqual(info["version"], "0.4.2")
        for capability in ("screenshot", "mouse", "keyboard", "open", "ui",
                           "text", "observe", "wait", "screen-changes",
                           "actions", "ui-click", "files"):
            self.assertIn(capability, info["capabilities"])
        self.assertNotIn("command", info["capabilities"])

    def test_the_audit_log_counts_it_does_not_copy(self):
        self.r.text("GET", "/ui")
        self.r.text("GET", "/text")
        self.r.json("POST", "/ui/click", body={"name": "Yes"})
        self.r.json("POST", "/wait",
                    body={"text": "Monthly report", "timeout": 2})
        self.r.text("GET", "/observe")
        # Not even in an error line: the client is told, the log is not.
        self.assertEqual(self.r.json(
            "POST", "/ui/click",
            body={"name": "Salary review - private"})[0], 404)
        log = self.r.audit()
        for leaked in ("Monthly report", "report.txt", "unsaved", "সেভ",
                       SECRET, '"Yes"', "Salary review"):
            self.assertNotIn(leaked, log, leaked)
        entries = [json.loads(line) for line in log.splitlines()]
        actions = [e["action"] for e in entries]
        for action in ("ui", "text", "ui.click", "wait", "observe"):
            self.assertIn(action, actions)
        click = next(e for e in entries if e["action"] == "ui.click")
        self.assertEqual((click["role"], click["x"], click["y"]),
                         ("button", 300, 470))


# --------------------------------------------------------------------------
# The gate, and the backends that cannot run here
# --------------------------------------------------------------------------

class TestNormalise(unittest.TestCase):
    def test_one_role_vocabulary(self):
        cases = {"ControlType.Button": "button", "push button": "button",
                 "ControlType.RadioButton": "radio", "radio button": "radio",
                 "ControlType.Edit": "edit", "entry": "edit",
                 "password text": "edit", "ControlType.Hyperlink": "link",
                 "page tab": "tab", "ControlType.TabItem": "tab",
                 "label": "text", "document web": "document",
                 "ControlType.Document": "document", "frame": "window",
                 "spin button": "spinner", "": "custom", None: "custom"}
        for raw, wanted in cases.items():
            self.assertEqual(bridge.normalise_role(raw), wanted, raw)

    def test_a_careless_backend_still_cannot_leak_a_password(self):
        snapshot = bridge.normalise_ui({"source": "x", "windows": [{
            "title": "Login", "app": "a", "rect": [0, 0, 300, 200],
            "active": True, "elements": [
                {"role": "edit", "name": "Password", "password": True,
                 "rect": [10, 10, 200, 30], "value": SECRET,
                 "text": SECRET}]}]}, "active")
        self.assertNotIn(SECRET, json.dumps(snapshot))
        self.assertNotIn(SECRET, bridge.ui_text(snapshot))
        self.assertNotIn(SECRET, bridge.ui_plain_text(snapshot, 4000))

    def test_invisible_empty_and_sentinel_rectangles_are_dropped(self):
        elements = [
            {"role": "button", "name": "Real", "rect": [10, 10, 80, 30]},
            {"role": "button", "name": "Zero", "rect": [10, 10, 0, 30]},
            {"role": "button", "name": "Away", "rect": [-32000, -32000, 0, 0]},
            {"role": "button", "name": "Huge", "rect": [0, 0, 10 ** 9, 30]},
            {"role": "pane", "name": "", "rect": [0, 0, 300, 200]},
            {"role": "text", "name": "  ", "rect": [0, 0, 100, 20]},
            {"role": "button", "name": "", "rect": [200, 10, 30, 30]},
            {"role": "text", "name": "No rect"},
            "not an element",
        ]
        snapshot = bridge.normalise_ui({"source": "x", "windows": [{
            "title": "T", "app": "a", "rect": [0, 0, 300, 200],
            "active": True, "elements": elements}]}, "active")
        names = [e["name"] for e in snapshot["windows"][0]["elements"]]
        # The unnamed icon button stays: it is clickable by id.
        self.assertEqual(names, ["Real", ""])

    def test_names_are_one_line_and_clipped(self):
        snapshot = bridge.normalise_ui({"source": "x", "windows": [{
            "title": "T\nwith a newline", "app": "A", "rect": [0, 0, 300, 200],
            "active": True, "elements": [
                {"role": "button", "name": 'Say "hi"\n' + "x" * 300,
                 "rect": [10, 10, 80, 30], "value": "y" * 300}]}]}, "active")
        text = bridge.ui_text(snapshot)
        self.assertEqual(len(text.splitlines()), 3)
        self.assertIn('\\"hi\\"', text)
        self.assertIn("…", text)


class TestWindowsScript(unittest.TestCase):
    """The UI Automation script cannot run here, so its shape is checked."""

    def test_the_script_never_reads_a_password_and_looks_like_itself(self):
        script = bridge.WindowsBackend.UIA_SCRIPT
        self.assertIn("IsPassword", script)
        # Value and text are inside the not-a-password branch, and only there.
        self.assertEqual(script.count("ValuePattern"), 1)
        self.assertEqual(script.count("TextPattern"), 1)
        guard = script.index("if (-not $isPassword)")
        self.assertLess(guard, script.index("ValuePattern"))
        self.assertLess(guard, script.index("TextPattern"))
        self.assertIn("UIAutomationClient", script)
        self.assertIn("ControlViewWalker", script)
        self.assertIn("ConvertTo-Json -Depth 8 -Compress", script)
        self.assertIn("UTF8.GetBytes", script)      # Bengali titles, intact
        self.assertIn("$Limit", script)             # bounded, always
        self.assertIn("$script:Capped", script)
        for opening, closing in (("{", "}"), ("(", ")"), ("[", "]")):
            self.assertEqual(script.count(opening), script.count(closing),
                             opening)
        source = Path(bridge.__file__).read_text(encoding="utf-8")
        self.assertNotIn("EncodedCommand", source.split("UIA_SCRIPT")[1]
                         .split("CHROMIUM_APPS")[0].replace(
                             "no -EncodedCommand", ""))
        # Never "-Command -" on stdin: on the first real PC powershell.exe
        # read it like an interactive prompt, quietly dropped the
        # multi-line blocks and exited 0 with no output (0.3.0 bug).
        self.assertNotIn('"-Command", "-"', source)
        self.assertIn('"-ExecutionPolicy", "Bypass", "-File", path', source)
        self.assertIn("utf-8-sig", source)   # PS 5.1 needs the BOM
        self.assertIn('replace("\\n", "\\r\\n")', source)

    def test_uia_runs_a_temporary_ps1_file_and_deletes_it(self):
        backend = bridge.WindowsBackend.__new__(bridge.WindowsBackend)
        backend._powershell = lambda: "powershell.exe"
        backend.user32 = types.SimpleNamespace(GetForegroundWindow=lambda: 0)
        seen = {}

        def fake_run(argv, capture_output=True, timeout=None,
                     creationflags=0):
            seen["argv"] = argv
            path = Path(argv[-1])
            seen["path"] = path
            seen["bytes"] = path.read_bytes()
            return types.SimpleNamespace(
                returncode=0, stderr=b"",
                stdout=b'{"source":"uia","capped":false,"windows":'
                       b'[{"title":"T","app":"a","rect":[0,0,10,10],'
                       b'"active":true,"elements":[]}]}')

        original = bridge.subprocess.run
        bridge.subprocess.run = fake_run
        try:
            tree = backend._uia_tree("active", 600)
        finally:
            bridge.subprocess.run = original
        self.assertEqual(tree["source"], "uia")
        self.assertEqual(tree["windows"][0]["title"], "T")
        self.assertIn("-File", seen["argv"])
        self.assertNotIn("-", seen["argv"][1:])
        self.assertTrue(seen["bytes"].startswith(b"\xef\xbb\xbf"))
        text = seen["bytes"].decode("utf-8-sig")
        self.assertIn("function Convert-Element", text)
        self.assertIn("$Scope = 'active'", text)
        self.assertFalse(seen["path"].exists())   # cleaned up, always

    def test_win32_role_map_and_rect_layout(self):
        self.assertEqual(bridge.WindowsBackend.WIN32_ROLES["edit"], "edit")
        self.assertEqual(bridge.WindowsBackend.ES_PASSWORD, 0x0020)
        import ctypes
        self.assertEqual(ctypes.sizeof(bridge.RECT), 16)


def linux_backend(session="x11", tools=("xdotool", "scrot", "xdg-open"),
                  answers=None):
    answers = answers or {}
    calls = []

    def runner(argv, capture_output=True, timeout=None, env=None, input=None):
        calls.append(argv)
        key = " ".join([Path(argv[0]).name] + list(argv[1:]))
        for prefix, output in answers.items():
            if key.startswith(prefix):
                return types.SimpleNamespace(returncode=0,
                                             stdout=output.encode(),
                                             stderr=b"")
        return types.SimpleNamespace(returncode=1, stdout=b"",
                                     stderr=b"no such window")

    backend = bridge.LinuxBackend(
        session, environ={}, runner=runner, popen=lambda *a, **k: None,
        which=lambda name: f"/usr/bin/{name}" if name in tools else None)
    backend._atspi_cache = None          # unless a test says otherwise
    return backend, calls


class TestLinuxUi(unittest.TestCase):
    def test_wmctrl_window_list_is_labelled_a_window_list(self):
        backend, _ = linux_backend(
            tools=("xdotool", "scrot", "xdg-open", "wmctrl"),
            answers={
                "xdotool getactivewindow": str(0x03E00003) + "\n",
                "wmctrl -lxG":
                    "0x03e00003  0 120 90 560 420 code.Code pc report.txt - Code\n"
                    "0x02a00004  0 40 40 500 350 Navigator.firefox pc Techseba\n"
                    "0x01000001 -1 0 0 1920 32 gnome-panel.Gnome-panel pc Top\n"})
        tree = backend.ui_tree("all", 600)
        self.assertEqual(tree["source"], "window-list")
        self.assertIn("window list only", tree["note"])
        self.assertIn("python3-gi", tree["note"])
        self.assertEqual(len(tree["windows"]), 2)       # the panel is not one
        self.assertTrue(tree["windows"][0]["active"])   # active first
        self.assertEqual(tree["windows"][0]["app"], "code")
        self.assertEqual(tree["windows"][0]["rect"], [120, 90, 560, 420])
        self.assertEqual(tree["windows"][1]["app"], "firefox")
        self.assertEqual(len(backend.ui_tree("active", 600)["windows"]), 1)

    def test_xdotool_window_list_without_wmctrl(self):
        backend, _ = linux_backend(answers={
            "xdotool getactivewindow": "111\n",
            "xdotool search": "111\n222\n",
            "xdotool getwindowname 111": "Save changes\n",
            "xdotool getwindowname 222": "Files\n",
            "xdotool getwindowgeometry --shell 111":
                "WINDOW=111\nX=120\nY=90\nWIDTH=560\nHEIGHT=420\nSCREEN=0\n",
            "xdotool getwindowgeometry --shell 222":
                "WINDOW=222\nX=0\nY=0\nWIDTH=800\nHEIGHT=600\nSCREEN=0\n",
            "xdotool getwindowclassname 111": "Code\n",
            "xdotool getwindowclassname 222": "Nautilus\n"})
        tree = backend.ui_tree("all", 600)
        self.assertEqual([w["title"] for w in tree["windows"]],
                         ["Save changes", "Files"])
        self.assertEqual(tree["windows"][0]["rect"], [120, 90, 560, 420])
        self.assertTrue(tree["windows"][0]["active"])

    def test_wayland_without_atspi_is_an_honest_501(self):
        backend, _ = linux_backend(session="wayland",
                                   tools=("grim", "xdg-open"))
        self.assertFalse(backend.ui_available())
        with self.assertRaises(bridge.ApiError) as caught:
            backend.ui_tree("active", 600)
        self.assertEqual(caught.exception.status, 501)
        self.assertIn("AT-SPI", caught.exception.message)
        self.assertIn("Ubuntu on Xorg", caught.exception.message)

    def test_atspi_walk_against_a_stub_bus(self):
        read = []

        class Obj:
            def __init__(self, name, role, rect=None, children=(),
                         states=("showing", "visible", "sensitive", "enabled"),
                         text=""):
                self._name, self._role, self._rect = name, role, rect
                self._children, self._states = list(children), set(states)
                self._text = text

            def get_name(self):
                return self._name

            def get_role_name(self):
                return self._role

            def get_child_count(self):
                return len(self._children)

            def get_child_at_index(self, index):
                return self._children[index]

            def get_state_set(self):
                states = self._states
                return types.SimpleNamespace(contains=lambda s: s in states)

            def get_component_iface(self):
                if not self._rect:
                    return None
                x, y, w, h = self._rect
                return types.SimpleNamespace(get_extents=lambda coord:
                    types.SimpleNamespace(x=x, y=y, width=w, height=h))

            def get_text_iface(self):
                if not self._text:
                    return None
                outer = self

                def get_text(start, end):
                    read.append(outer._name)
                    return outer._text[start:end]
                return types.SimpleNamespace(
                    get_character_count=lambda: len(outer._text),
                    get_text=get_text)

        window = Obj("report.txt - Text Editor", "frame", [120, 90, 560, 420],
                     states=("showing", "visible", "active"), children=[
            Obj("Save changes?", "label", [160, 150, 480, 40]),
            Obj("Password", "password text", [240, 375, 300, 32],
                text=SECRET),
            Obj("File name", "entry", [240, 335, 300, 32], text="report.txt"),
            Obj("Yes", "push button", [240, 450, 120, 40]),
            Obj("Ghost", "push button", [10, 10, 80, 30], states=("visible",)),
            Obj("Notes", "document text", [160, 230, 480, 90],
                text="Monthly report"),
        ])
        desktop = Obj("", "desktop frame", children=[
            Obj("gedit", "application", children=[window])])
        atspi = types.SimpleNamespace(
            StateType=types.SimpleNamespace(
                SHOWING="showing", VISIBLE="visible", SENSITIVE="sensitive",
                ENABLED="enabled", ACTIVE="active", CHECKED="checked",
                SELECTED="selected"),
            CoordType=types.SimpleNamespace(SCREEN="screen"),
            get_desktop=lambda index: desktop)
        backend, _ = linux_backend()
        backend._atspi_cache = atspi
        self.assertTrue(backend.ui_available())
        snapshot = bridge.normalise_ui(backend.ui_tree("active", 600), "active")
        self.assertEqual(snapshot["source"], "atspi")
        elements = {e["name"]: e for e in snapshot["windows"][0]["elements"]}
        self.assertEqual(elements["Yes"]["role"], "button")
        self.assertEqual(elements["Yes"]["center"], [300, 470])
        self.assertEqual(elements["File name"]["value"], "report.txt")
        self.assertEqual(elements["Password"]["value"], "[password]")
        self.assertNotIn("Ghost", elements)         # not showing
        self.assertNotIn("Password", read)          # never even read
        self.assertNotIn(SECRET, json.dumps(snapshot))
        self.assertIn("Monthly report", bridge.ui_plain_text(snapshot, 4000))

    def test_linux_pixels_are_not_cheap_and_capabilities_stay_truthful(self):
        backend, _ = linux_backend()
        self.assertFalse(backend.cheap_pixels)
        # The backend's own list is unchanged; /info adds the reading ones.
        self.assertEqual(backend.capabilities(),
                         ["screenshot", "mouse", "keyboard", "open"])
        with tempfile.TemporaryDirectory() as tmp:
            agent = bridge.Agent(Path(tmp), backend, quiet=True)
            capabilities = agent.info()["capabilities"]
        for capability in ("ui", "text", "observe", "wait", "screen-changes",
                           "actions", "ui-click"):
            self.assertIn(capability, capabilities)


class TestBaselineThread(unittest.TestCase):
    def test_a_passthrough_png_becomes_the_baseline_behind_the_answer(self):
        backend = bridge.FakeBackend()
        with tempfile.TemporaryDirectory() as tmp:
            agent = bridge.Agent(Path(tmp), backend, quiet=True)
            _, _, width, height, _, _, png = backend.screenshot()
            agent.remember_png_later(png, 0, 0)
            # /screen/changes waits for that thread instead of guessing.
            self.assertEqual(agent.screen_changes(), {"changed": False})
            backend.frame = 1
            self.assertTrue(agent.screen_changes()["changed"])


if __name__ == "__main__":
    unittest.main()
