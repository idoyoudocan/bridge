#!/usr/bin/env python3
"""Tests for the Techseba Bridge window (app/techseba_bridge_app.py).

No display is needed and no Tk() is ever made: the logic lives apart from
the window on purpose, so state decisions, the local control channel,
config writing, autostart files, the plain-words log and update checks
are all exercised here with fakes for /health, Tailscale and subprocesses
-- plus one real local HTTP server for fetch_health itself.

What this cannot prove is the window looking right, Windows shortcuts
actually being created by PowerShell, or Tk's Bengali rendering; those
need eyes on a real desktop.

Run:  python3 -m unittest discover -s tests -v
"""

import http.server
import json
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import techseba_bridge_app as app  # noqa: E402

TS_IP = "100.101.102.103"
HEALTH_OK = {"name": "techseba-bridge", "version": "0.4.0",
             "paired": True, "pairing_open": False}
STATUS_DATA = {
    "version": "0.4.0", "pid": 4242, "host": TS_IP, "port": 8765,
    "paired": True, "client_name": "My assistant",
    "paired_at": "2026-12-20T10:00:00", "pairing_open": False,
    "pairing_expires_at": None, "paused": False,
    "permissions": {"screen": True, "input": True, "files": False,
                    "commands": False},
    "commands_enabled": False, "started_at": "2026-12-20T09:00:00",
}


class FakeAgent(threading.Thread):
    """The agent's side of the control files, for one test.

    Watches control-request.json and answers each new id through the
    handler the test gives it: handler(action, args) -> (ok, data, error).
    """

    def __init__(self, state_dir, handler=None):
        super().__init__(daemon=True)
        self.state_dir = Path(state_dir)
        self.handler = handler or (lambda action, args:
                                   (True, dict(STATUS_DATA), None))
        self.seen = []
        self._stop = threading.Event()
        self._answered = set()

    def run(self):
        while not self._stop.is_set():
            request = app.read_json(self.state_dir / "control-request.json")
            request_id = request.get("id")
            if request_id and request_id not in self._answered:
                self._answered.add(request_id)
                self.seen.append((request.get("action"),
                                  request.get("args") or {}))
                ok, data, error = self.handler(request.get("action"),
                                               request.get("args") or {})
                app.atomic_write_json(
                    self.state_dir / "control-result.json",
                    {"id": request_id, "ok": ok, "error": error,
                     "data": data or {}})
            time.sleep(0.01)

    def stop(self):
        self._stop.set()


class AppCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state"
        self.install = self.root / "install"
        self.state.mkdir()
        self.install.mkdir()
        self.health = {}               # (host, port) -> (kind, data)
        self.tailscale = TS_IP
        self.spawned = []

    def controller(self, **extra):
        options = dict(
            health_fn=lambda host, port: self.health.get(
                (host, port), ("refused", None)),
            tailscale_fn=lambda: self.tailscale,
            platform="linux",
            script_path=self.install / "techseba_bridge_app.py")
        options.update(extra)
        return app.BridgeController(self.state, self.install, **options)

    def write(self, folder, name, data):
        app.atomic_write_json(folder / name, data)

    def running_runtime(self, port=8765):
        self.write(self.state, "runtime.json",
                   {"pid": 4242, "host": TS_IP, "port": port,
                    "version": "0.4.0",
                    "started_at": "2026-12-20T09:00:00"})
        self.health[(TS_IP, port)] = ("ok", dict(HEALTH_OK))

    def fake_agent(self, handler=None):
        agent = FakeAgent(self.state, handler)
        agent.start()
        self.addCleanup(agent.stop)
        return agent


class TestWords(unittest.TestCase):
    def test_every_key_in_both_languages(self):
        self.assertEqual(set(app.STRINGS["bn"]), set(app.STRINGS["en"]))
        self.assertEqual(set(app.AUDIT_WORDS["bn"]),
                         set(app.AUDIT_WORDS["en"]))
        for lang in ("bn", "en"):
            for key, text in app.STRINGS[lang].items():
                self.assertTrue(text.strip(), f"{lang}:{key} is empty")

    def test_placeholders_match_between_languages(self):
        for key in app.STRINGS["bn"]:
            self.assertEqual(
                set(re.findall(r"{(\w+)}", app.STRINGS["bn"][key])),
                set(re.findall(r"{(\w+)}", app.STRINGS["en"][key])), key)

    def test_no_assistant_name_is_built_in(self):
        everything = json.dumps(app.STRINGS, ensure_ascii=False) + \
            json.dumps(app.AUDIT_WORDS, ensure_ascii=False)
        self.assertNotIn("Ido", everything)
        self.assertEqual(app.assistant_display({}, "bn"), "আপনার AI সহকারী")
        self.assertEqual(app.assistant_display({}, "en"),
                         "your AI assistant")
        self.assertEqual(
            app.assistant_display({"assistant_name": "  Rafi "}, "bn"),
            "Rafi")

    def test_bengali_is_the_default_and_the_fallback(self):
        self.assertEqual(app.t("xx", "start"), app.STRINGS["bn"]["start"])

    def test_font_choice(self):
        self.assertEqual(app.choose_font_family(
            "bn", ["DejaVu Sans", "Noto Sans Bengali"]), "Noto Sans Bengali")
        self.assertEqual(app.choose_font_family("bn", ["DejaVu Sans"]),
                         "TkDefaultFont")
        self.assertEqual(app.choose_font_family("en", ["Noto Sans Bengali"]),
                         "TkDefaultFont")


class TestConfigAndPorts(AppCase):
    def test_update_config_keeps_other_keys(self):
        self.write(self.state, "config.json",
                   {"device_name": "Imran PC", "allow_commands": False,
                    "something_future": {"keep": [1, 2]}})
        app.update_config(self.state, {"allow_files": False})
        config = app.read_json(self.state / "config.json")
        self.assertEqual(config["something_future"], {"keep": [1, 2]})
        self.assertEqual(config["device_name"], "Imran PC")
        self.assertIs(config["allow_files"], False)

    def test_corrupt_config_is_left_untouched(self):
        path = self.state / "config.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            app.update_config(self.state, {"allow_files": False})
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")

    def test_permission_defaults_and_only_real_booleans_count(self):
        self.assertEqual(app.permissions_from_config({}),
                         {"screen": True, "input": True, "files": True,
                          "commands": False})
        # A stray string must never turn commands on or the screen off.
        self.assertEqual(
            app.permissions_from_config({"allow_commands": "yes",
                                         "allow_screen": "no",
                                         "allow_files": False}),
            {"screen": True, "input": True, "files": False,
             "commands": False})

    def test_port_precedence(self):
        self.assertEqual(app.resolve_port(9000, {"port": 8000},
                                          {"port": 7000}), 9000)
        self.assertEqual(app.resolve_port(None, {"port": 8000},
                                          {"port": 7000}), 8000)
        self.assertEqual(app.resolve_port(None, {}, {"port": 7000}), 7000)
        self.assertEqual(app.resolve_port(None, {}, {}), 8765)
        self.assertEqual(app.resolve_port("junk", {"port": 99999},
                                          {"port": True}), 8765)

    def test_language_preference_round_trip(self):
        self.assertEqual(app.preferred_language(self.state), "bn")
        app.save_app_prefs(self.state, lang="en")
        self.assertEqual(app.preferred_language(self.state), "en")
        self.assertEqual(app.preferred_language(self.state, "bn"), "bn")

    def test_default_state_dirs(self):
        self.assertEqual(app.default_state_dir("linux").name,
                         ".techseba-bridge")
        with mock.patch.dict("os.environ", {"APPDATA": "/tmp/roaming"}):
            self.assertEqual(app.default_state_dir("win32"),
                             Path("/tmp/roaming/TechsebaBridge"))


class TestSnapshot(AppCase):
    def test_stopped(self):
        snap = self.controller().snapshot()
        self.assertEqual(snap["state"], "stopped")
        self.assertEqual(snap["address"], f"{TS_IP}:8765")
        self.assertFalse(snap["paired"])

    def test_running_merges_control_status(self):
        self.running_runtime()
        self.write(self.state, "config.json", {"device_name": "PC"})
        agent = self.fake_agent()
        snap = self.controller().snapshot()
        self.assertEqual(snap["state"], "running")
        self.assertTrue(snap["control_ok"])
        self.assertFalse(snap["legacy"])
        self.assertEqual(snap["client_name"], "My assistant")
        self.assertIs(snap["permissions"]["files"], False)  # agent's word
        self.assertEqual(agent.seen[0][0], "status")

    def test_paused_file_means_paused(self):
        self.running_runtime()
        (self.state / "PAUSED").write_text("x")
        snap = self.controller().snapshot(with_control=False)
        self.assertEqual(snap["state"], "paused")

    def test_older_agent_without_runtime_is_running_and_legacy(self):
        self.health[(TS_IP, 8765)] = ("ok", dict(HEALTH_OK, version="0.3.1"))
        snap = self.controller().snapshot()
        self.assertTrue(snap["running"])
        self.assertTrue(snap["legacy"])
        self.assertEqual(snap["agent_version"], "0.3.1")
        # No control request was left lying around for it.
        self.assertFalse((self.state / "control-request.json").exists())

    def test_stale_runtime_is_not_running(self):
        self.write(self.state, "runtime.json",
                   {"pid": 1, "host": TS_IP, "port": 8765,
                    "version": "0.4.0"})
        snap = self.controller().snapshot()
        self.assertEqual(snap["state"], "stopped")
        self.assertTrue(snap["runtime_stale"])
        self.assertIsNone(snap["agent_version"])

    def test_port_taken_by_another_program(self):
        self.health[(TS_IP, 8765)] = ("other", None)
        self.assertEqual(self.controller().snapshot()["state"], "port_busy")

    def test_no_tailscale(self):
        self.tailscale = None
        snap = self.controller().snapshot()
        self.assertEqual(snap["state"], "no_tailscale")
        self.assertIsNone(snap["address"])

    def test_no_tailscale_with_stale_runtime_still_says_tailscale(self):
        self.tailscale = None
        self.write(self.state, "runtime.json",
                   {"host": TS_IP, "port": 8765})
        self.assertEqual(self.controller().snapshot()["state"],
                         "no_tailscale")

    def test_token_hash_never_enters_the_snapshot(self):
        self.write(self.state, "state.json",
                   {"token_sha256": "deadbeef" * 8,
                    "client_name": "Helper",
                    "paired_at": "2026-12-20T10:00:00"})
        snap = self.controller().snapshot()
        self.assertTrue(snap["paired"])
        self.assertNotIn("deadbeef", repr(snap))

    def test_install_json_port_is_used(self):
        self.write(self.install, "install.json", {"port": 8901})
        self.health[(TS_IP, 8901)] = ("ok", dict(HEALTH_OK))
        snap = self.controller().snapshot(with_control=False)
        self.assertTrue(snap["running"])
        self.assertEqual(snap["port"], 8901)


class TestHealthOverRealHttp(unittest.TestCase):
    def serve(self, payload):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def test_our_bridge_another_program_and_nothing(self):
        port = self.serve(HEALTH_OK)
        kind, data = app.fetch_health("127.0.0.1", port)
        self.assertEqual(kind, "ok")
        self.assertEqual(data["version"], "0.4.0")  # the fixture above

        port = self.serve({"name": "some-other-app"})
        self.assertEqual(app.fetch_health("127.0.0.1", port)[0], "other")

        with socket.socket() as probe:      # a port nothing listens on
            probe.bind(("127.0.0.1", 0))
            free = probe.getsockname()[1]
        self.assertEqual(app.fetch_health("127.0.0.1", free)[0], "refused")


class TestControl(AppCase):
    def test_round_trip_with_matching_id(self):
        agent = self.fake_agent(lambda action, args: (
            True, {"code": "123456", "pairing_expires_at": 999}, None))
        data = self.controller().control("open_pairing", timeout=3)
        self.assertEqual(data["code"], "123456")
        self.assertEqual(agent.seen, [("open_pairing", {})])

    def test_agent_saying_no(self):
        self.fake_agent(lambda a, args: (False, {}, "pairing is closed"))
        with self.assertRaises(app.ControlError):
            self.controller().control("close_pairing", timeout=3)

    def test_timeout_removes_our_request(self):
        # A leftover "shutdown" must never greet the next agent.
        self.write(self.state, "control-result.json",
                   {"id": "someone-else", "ok": True, "data": {}})
        with self.assertRaises(app.ControlTimeout):
            self.controller().control("shutdown", timeout=0.2)
        self.assertFalse((self.state / "control-request.json").exists())

    def test_unknown_action_refused(self):
        with self.assertRaises(ValueError):
            self.controller().control("format_the_disk")

    def test_open_pairing_without_a_code_is_not_success(self):
        self.running_runtime()
        self.fake_agent(lambda a, args: (True, {}, None))
        controller = self.controller()
        snap = controller.snapshot(with_control=False)
        self.assertFalse(controller.open_pairing(snap)["ok"])

    def test_legacy_and_stopped_answers_are_honest(self):
        controller = self.controller()
        self.assertEqual(controller.open_pairing(
            {"running": False})["reason"], "not_running")
        self.assertEqual(controller.open_pairing(
            {"running": True, "legacy": True})["reason"], "legacy")
        self.assertEqual(controller.stop_agent(
            {"running": True, "legacy": True})["reason"], "legacy")


class TestPermissionsNamesRevoke(AppCase):
    def test_permission_offline_writes_config_only(self):
        self.write(self.state, "config.json", {"device_name": "PC",
                                               "keep": 1})
        result = self.controller().set_permission(
            {"running": False}, "commands", True)
        self.assertEqual(result, {"ok": True, "live": False})
        config = app.read_json(self.state / "config.json")
        self.assertIs(config["allow_commands"], True)
        self.assertEqual(config["keep"], 1)

    def test_permission_live_goes_through_control(self):
        self.running_runtime()
        agent = self.fake_agent(lambda a, args: (True, {}, None))
        controller = self.controller()
        snap = controller.snapshot(with_control=False)
        result = controller.set_permission(snap, "files", False)
        self.assertTrue(result["live"])
        self.assertEqual(agent.seen,
                         [("set_permission",
                           {"name": "files", "enabled": False})])

    def test_revoke_while_stopped_removes_the_key_keeps_the_rest(self):
        self.write(self.state, "state.json",
                   {"token_sha256": "abc", "client_name": "X",
                    "paired_at": "y", "future": 3})
        self.assertTrue(self.controller().revoke({"running": False})["ok"])
        self.assertEqual(app.read_json(self.state / "state.json"),
                         {"future": 3})

    def test_names_offline_and_clearing_the_assistant(self):
        self.write(self.state, "config.json",
                   {"assistant_name": "Old", "keep": 1})
        controller = self.controller()
        self.assertTrue(controller.save_settings(
            {"running": False}, "  New PC ", "")["ok"])
        config = app.read_json(self.state / "config.json")
        self.assertEqual(config["device_name"], "New PC")
        self.assertNotIn("assistant_name", config)
        self.assertEqual(config["keep"], 1)
        self.assertEqual(controller.save_settings(
            {"running": False}, "   ", "")["reason"], "device_name_empty")

    def test_pause_is_the_file_itself(self):
        controller = self.controller()
        controller.set_paused(True)
        self.assertTrue((self.state / "PAUSED").exists())
        controller.set_paused(False)
        self.assertFalse((self.state / "PAUSED").exists())


class FakeProcess:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


class TestStartStop(AppCase):
    def agent_file(self):
        (self.install / "techseba_bridge_agent.py").write_text("# agent\n")

    def test_start_proves_health_and_uses_no_terminal(self):
        self.agent_file()
        self.write(self.state, "control-request.json",
                   {"id": "stale", "action": "shutdown", "args": {}})

        def popen(command, **options):
            self.spawned.append((command, options))
            options["stdout"].write("listening\n")
            options["stdout"].flush()
            self.running_runtime()          # the agent comes up
            return FakeProcess()

        result = self.controller(popen_fn=popen).start_agent(timeout=5)
        self.assertTrue(result["ok"])
        self.assertFalse(result["legacy"])
        command, options = self.spawned[0]
        self.assertIn("--port", command)
        self.assertEqual(command[command.index("--port") + 1], "8765")
        self.assertTrue(options["start_new_session"])
        self.assertFalse((self.state / "control-request.json").exists())
        self.assertIn("listening",
                      (self.state / "agent.log").read_text())

    def test_already_running_and_busy_port_spawn_nothing(self):
        self.agent_file()
        self.running_runtime()
        controller = self.controller(
            popen_fn=lambda *a, **k: self.spawned.append(a))
        self.assertTrue(controller.start_agent()["already"])
        self.health[(TS_IP, 8765)] = ("other", None)
        (self.state / "runtime.json").unlink()
        self.assertEqual(controller.start_agent()["reason"], "port_busy")
        self.assertEqual(self.spawned, [])

    def test_missing_agent_file(self):
        self.assertEqual(self.controller().start_agent()["reason"],
                         "agent_missing")

    def test_exit_3_is_the_busy_port_with_the_agents_words(self):
        self.agent_file()

        def popen(command, **options):
            options["stdout"].write("Port 8765 is already in use.\n")
            options["stdout"].flush()
            return FakeProcess(3)

        result = self.controller(popen_fn=popen).start_agent(timeout=5)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "port_busy")
        self.assertIn("already in use", result["detail"])

    def test_no_tailscale_exit_is_named(self):
        self.agent_file()

        def popen(command, **options):
            options["stdout"].write(
                "Could not find a Tailscale address (100.64.0.0/10) on "
                "this PC.\nso it is stopping.\n")
            options["stdout"].flush()
            return FakeProcess(1)

        result = self.controller(popen_fn=popen).start_agent(timeout=5)
        self.assertEqual(result["reason"], "no_tailscale")

    def test_unproved_start_is_never_called_success(self):
        self.agent_file()
        result = self.controller(
            popen_fn=lambda *a, **k: FakeProcess()).start_agent(timeout=0.3)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "start_timeout")

    def test_stop_through_control_and_verified(self):
        self.running_runtime()

        def handler(action, args):
            if action == "shutdown":
                self.health.clear()
                (self.state / "runtime.json").unlink(missing_ok=True)
            return True, {}, None

        self.fake_agent(handler)
        controller = self.controller()
        snap = controller.snapshot(with_control=False)
        self.assertTrue(controller.stop_agent(snap)["ok"])

    def test_dev_fallback_and_windows_command(self):
        (self.root / "agent").mkdir()
        (self.root / "agent" / "techseba_bridge_agent.py").write_text("#")
        controller = self.controller()
        self.assertEqual(controller.agent_script().parent.name, "agent")
        windows = self.controller(platform="win32")
        command = windows.agent_command(Path("C:/bridge/agent.py"), 8765)
        self.assertIn("--plain-console", command)


class TestAutostart(AppCase):
    def test_desktop_file(self):
        content = app.desktop_file_content(
            ["python3", "/home/a b/techseba_bridge_app.py", "--start"])
        self.assertIn('Exec=python3 "/home/a b/techseba_bridge_app.py" '
                      "--start", content)
        self.assertIn("Terminal=false", content)
        self.assertIn("Type=Application", content)

    def test_linux_switch_writes_and_removes(self):
        target = self.root / "autostart" / "techseba-bridge.desktop"
        with mock.patch.object(app, "linux_autostart_path",
                               lambda home=None: target):
            controller = self.controller()
            self.assertFalse(controller.autostart_enabled())
            self.assertTrue(controller.set_autostart(True)["ok"])
            self.assertTrue(controller.autostart_enabled())
            self.assertIn("--start", target.read_text())
            controller.set_autostart(False)
            self.assertFalse(target.exists())

    def test_windows_cmd_and_shortcut_text(self):
        command = [r"C:\Python\pythonw.exe",
                   r"C:\Users\A B\techseba_bridge_app.py", "--start"]
        cmd = app.windows_cmd_content(command)
        self.assertIn("pythonw.exe", cmd)
        self.assertIn(r'"C:\Users\A B\techseba_bridge_app.py"', cmd)
        script = app.windows_shortcut_script(
            Path("C:/Startup/Techseba Bridge.lnk"),
            ["pythonw.exe", "C:/o'brien/app.py", "--start"], Path("C:/"))
        self.assertIn("o''brien", script)       # PowerShell quoting
        self.assertIn("CreateShortcut", script)

    def test_windows_falls_back_to_cmd_without_powershell(self):
        startup = self.root / "Startup"
        with mock.patch.object(app, "windows_startup_dir",
                               lambda: startup):
            controller = self.controller(
                platform="win32",
                run_fn=lambda *a, **k: SimpleNamespace(returncode=1))
            result = controller.set_autostart(True)
            self.assertTrue(result["ok"])
            self.assertTrue((startup / "Techseba Bridge.cmd").exists())
            controller.set_autostart(False)
            self.assertFalse(controller.autostart_enabled())


class TestLogAndUpdates(AppCase):
    def test_audit_in_plain_words_without_leaking_fields(self):
        entry = {"time": "2026-12-20T20:15:00", "action": "keyboard.type",
                 "outcome": "ok", "characters": 42,
                 "text": "my secret sentence", "token": "XYZ"}
        shown = app.humanize_audit(entry, "bn")
        self.assertIn("42", shown["text"])
        self.assertNotIn("secret", shown["text"])
        self.assertNotIn("XYZ", shown["text"])
        self.assertIn("20 Dec 2026", shown["when"])

        failed = app.humanize_audit(
            {"action": "files", "outcome": "error 403: /home/x/Salary",
             "path": "/home/x"}, "en")
        self.assertIn("403", failed["text"])
        self.assertNotIn("Salary", failed["text"])

        unknown = app.humanize_audit(
            {"action": "control.future_thing", "outcome": "ok",
             "surprise": "do not show"}, "en")
        self.assertIn("control.future_thing", unknown["text"])
        self.assertNotIn("do not show", unknown["text"])

        # The owner's own window actions read as the owner's, with the
        # switch named only from our fixed list.
        switched = app.humanize_audit(
            {"action": "control.set_permission", "outcome": "ok",
             "permission": "commands", "enabled": False}, "en")
        self.assertIn("Run commands", switched["text"])
        self.assertIn("Off", switched["text"])

    def test_read_audit_newest_first_broken_lines_skipped(self):
        (self.state / "audit.jsonl").write_text(
            json.dumps({"action": "agent.start"}) + "\n{broken\n"
            + json.dumps({"action": "screenshot"}) + "\n")
        entries = app.read_audit(self.state)
        self.assertEqual([e["action"] for e in entries],
                         ["screenshot", "agent.start"])

    def test_versions(self):
        self.assertTrue(app.is_newer("0.4.1", "0.4.0"))
        self.assertTrue(app.is_newer("v0.10.0", "0.9.9"))
        self.assertFalse(app.is_newer("0.4.0", "0.4.0"))
        self.assertFalse(app.is_newer("0.3.1", "0.4.0"))
        self.assertIsNone(app.parse_version("hello"))

    def test_update_check_only_looks(self):
        newer = app.check_update(fetch=lambda: "0.5.0\n", current="0.4.0")
        self.assertTrue(newer["newer"])
        self.assertEqual(newer["latest"], "0.5.0")
        self.assertFalse(app.check_update(
            fetch=lambda: "0.4.0", current="0.4.0")["newer"])

        def no_internet():
            raise OSError("network is unreachable")
        self.assertFalse(app.check_update(fetch=no_internet)["ok"])
        self.assertFalse(app.check_update(fetch=lambda: "<html>")["ok"])

    def test_share_text_countdown_and_time(self):
        text = app.pairing_share_text("en", "Imran PC", f"{TS_IP}:8765",
                                      "123456")
        self.assertIn(f"{TS_IP}:8765", text)
        self.assertIn("123456", text)
        self.assertEqual(app.format_countdown(605), "10:05")
        self.assertEqual(app.format_countdown(-3), "0:00")
        self.assertEqual(app.format_time("junk"), "")


class TestTailscaleAndUninstall(AppCase):
    def test_tailscale_cli_answer_must_be_in_the_tailnet(self):
        run = lambda *a, **k: SimpleNamespace(  # noqa: E731
            stdout="192.168.1.5\n100.90.1.2\n")
        self.assertEqual(
            app.find_tailscale_ip(run=run, which=lambda n: "/usr/bin/t",
                                  platform="linux"), "100.90.1.2")
        self.assertTrue(app.is_tailscale_ip("100.64.0.1"))
        self.assertFalse(app.is_tailscale_ip("8.8.8.8"))

    def test_windows_status_check_flashes_no_console(self):
        # First real Windows PC, 0.4.0: the window checks the state every
        # 3 seconds, each check ran tailscale.exe, and under pythonw.exe
        # Windows gave that console program a new black window every time
        # -- opening and closing by itself, over and over.
        calls = []

        def run(*a, **k):
            calls.append(k)
            return SimpleNamespace(stdout="100.90.1.2\n")

        self.assertEqual(
            app.find_tailscale_ip(run=run, which=lambda n: "tailscale.exe",
                                  platform="win32"), "100.90.1.2")
        self.assertEqual(calls[0]["creationflags"], 0x08000000)
        calls.clear()
        app.find_tailscale_ip(run=run, which=lambda n: "/usr/bin/t",
                              platform="linux")
        self.assertEqual(calls[0]["creationflags"], 0)

    def test_windows_shortcut_powershell_flashes_no_console(self):
        calls = []
        startup = self.root / "Startup"
        with mock.patch.object(app, "windows_startup_dir",
                               lambda: startup):
            controller = self.controller(
                platform="win32",
                run_fn=lambda *a, **k: calls.append(k)
                or SimpleNamespace(returncode=1))
            controller.set_autostart(True)
        self.assertEqual(calls[0]["creationflags"], 0x08000000)

    def test_uninstaller_found_and_opened_visibly(self):
        controller = self.controller()
        self.assertEqual(controller.launch_uninstaller()["reason"],
                         "missing")
        script = self.install / "uninstall-ubuntu.sh"
        script.write_text("#!/bin/bash\n")
        command = controller.uninstall_command(
            script, which=lambda n: "/usr/bin/gnome-terminal"
            if n == "gnome-terminal" else None)
        self.assertEqual(command[:2], ["/usr/bin/gnome-terminal", "--"])
        self.assertIsNone(controller.uninstall_command(
            script, which=lambda n: None))
        windows = self.controller(platform="win32")
        self.assertIn("-NoExit", windows.uninstall_command(
            Path("C:/bridge/Uninstall.ps1")))

    def test_cli(self):
        args = app.build_parser().parse_args(
            ["--start", "--lang", "en", "--port", "9000"])
        self.assertTrue(args.start)
        self.assertEqual((args.lang, args.port), ("en", 9000))


if __name__ == "__main__":
    unittest.main()
