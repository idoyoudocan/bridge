#!/usr/bin/env python3
"""Tests for the GTK window (app/techseba_bridge_gtk.py) and the choice.

The reason this window exists -- Tk 8.6 on Linux cannot shape Bengali,
GTK/Pango can -- is a thing eyes proved with screenshots in Xvfb, not a
thing a unit test can see.  What is pinned down here is everything
around it: Linux chooses GTK and Windows Tk, a broken GTK falls back
loudly (and a forced --gtk does not quietly swap), GTK works with no
Tkinter installed at all, the agent is only given --quiet-banner when
its own file knows the flag, the GTK file imports the one controller
and the one set of words instead of copying them, and the Ubuntu
installer brings the GTK packages and the GTK file.

With PyGObject present the module is really imported; with a display
(Xvfb counts) the window is really built, painted from snapshots,
switched, asked a question and rebuilt in the other language.  Without
either, those parts skip and say so.

Run:  python3 -m unittest discover -s tests -v
      xvfb-run -a python3 -m unittest tests.test_gtk_app -v
"""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import techseba_bridge_app as app  # noqa: E402

try:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk  # noqa: F401
    HAVE_GI = True
except Exception:                       # no PyGObject on this PC
    HAVE_GI = False
HAVE_DISPLAY = bool(os.environ.get("DISPLAY")
                    or os.environ.get("WAYLAND_DISPLAY"))


class TestChooseWindow(unittest.TestCase):
    def test_linux_gets_gtk_windows_gets_tk(self):
        self.assertEqual(app.choose_window("linux"), "gtk")
        self.assertEqual(app.choose_window("win32"), "tk")

    def test_forced_choice_is_obeyed_on_either(self):
        self.assertEqual(app.choose_window("linux", "tk"), "tk")
        self.assertEqual(app.choose_window("win32", "gtk"), "gtk")
        self.assertEqual(app.choose_window("linux", "nonsense"), "gtk")

    def test_flags_parse_and_exclude_each_other(self):
        self.assertTrue(app.build_parser().parse_args(["--gtk"]).gtk)
        self.assertTrue(app.build_parser().parse_args(["--tk"]).tk)
        with redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            app.build_parser().parse_args(["--gtk", "--tk"])


class _FakeWindow:
    def __init__(self, *args, **kwargs):
        self.args, self.kwargs = args, kwargs

    def run(self):
        return 0


class TestDispatch(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.argv = ["--state-dir", str(self.root / "state"),
                     "--install-dir", str(self.root / "install")]

    def main(self, extra=(), gtk=None, tk_window=None, tk=object()):
        errors = io.StringIO()
        with mock.patch.object(app, "choose_window",
                               lambda platform=None, forced=None:
                               forced or "gtk"), \
                mock.patch.object(app, "open_gtk_window",
                                  gtk or (lambda *a: _FakeWindow())), \
                mock.patch.object(app, "BridgeApp",
                                  tk_window or _FakeWindow), \
                mock.patch.object(app, "tk", tk), \
                redirect_stderr(errors):
            code = app.main(self.argv + list(extra))
        return code, errors.getvalue()

    @staticmethod
    def broken_gtk(*_args):
        raise ImportError("No module named 'gi'")

    def test_gtk_opens_even_with_no_tkinter_at_all(self):
        # The old order checked Tk first and would have refused a PC
        # whose GTK window was perfectly fine.
        code, _ = self.main(tk=None)
        self.assertEqual(code, 0)

    def test_broken_gtk_falls_back_to_tk_and_says_so(self):
        made = []
        code, errors = self.main(
            gtk=self.broken_gtk,
            tk_window=lambda *a, **k: made.append(1) or _FakeWindow())
        self.assertEqual(code, 0)
        self.assertEqual(made, [1])
        self.assertIn("python3-gi", errors)
        self.assertIn("Falling back", errors)
        self.assertIn("বাংলা", errors)     # the owner is told, in Bengali

    def test_forced_gtk_never_quietly_swaps(self):
        made = []
        code, errors = self.main(
            extra=["--gtk"], gtk=self.broken_gtk,
            tk_window=lambda *a, **k: made.append(1) or _FakeWindow())
        self.assertEqual(code, 1)
        self.assertEqual(made, [])
        self.assertIn("gir1.2-gtk-3.0", errors)

    def test_no_window_at_all_is_one_honest_refusal(self):
        code, errors = self.main(gtk=self.broken_gtk, tk=None)
        self.assertEqual(code, 1)
        self.assertIn("python3-tk", errors)

    def test_forced_tk_skips_gtk_entirely(self):
        def must_not_be_called(*_args):
            raise AssertionError("GTK was tried despite --tk")
        code, _ = self.main(extra=["--tk"], gtk=must_not_be_called)
        self.assertEqual(code, 0)


class TestQuietBanner(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.controller = app.BridgeController(
            self.root / "state", self.root / "install", platform="linux")

    def agent_file(self, text):
        path = self.root / "techseba_bridge_agent.py"
        path.write_text(text, encoding="utf-8")
        return path

    def test_new_agent_gets_the_flag(self):
        script = self.agent_file('parser.add_argument("--quiet-banner")\n')
        self.assertIn("--quiet-banner",
                      self.controller.agent_command(script, 8765))

    def test_old_agent_is_not_killed_by_an_unknown_flag(self):
        script = self.agent_file("# an older agent, no such flag\n")
        self.assertNotIn("--quiet-banner",
                         self.controller.agent_command(script, 8765))

    def test_unreadable_agent_means_no_flag(self):
        self.assertFalse(app.agent_supports_quiet_banner(
            self.root / "not-there.py"))

    def test_the_real_agent_in_this_repo_knows_it(self):
        self.assertTrue(app.agent_supports_quiet_banner(
            ROOT / "agent" / "techseba_bridge_agent.py"))

    def test_windows_keeps_plain_console_and_gains_quiet(self):
        windows = app.BridgeController(self.root / "state",
                                       self.root / "install",
                                       platform="win32")
        command = windows.agent_command(
            self.agent_file('"--quiet-banner"\n'), 8765)
        self.assertIn("--quiet-banner", command)
        self.assertIn("--plain-console", command)


class TestOneTruth(unittest.TestCase):
    """The GTK file is a window, never a second copy of the logic."""

    def setUp(self):
        self.source = (ROOT / "app" / "techseba_bridge_gtk.py").read_text(
            encoding="utf-8")

    def test_no_copied_words_or_controller(self):
        self.assertNotIn("STRINGS = {", self.source)
        self.assertNotIn("class BridgeController", self.source)
        self.assertNotIn("AUDIT_WORDS = {", self.source)
        self.assertIn("techseba_bridge_app", self.source)

    def test_no_hardcoded_assistant_and_no_secrets(self):
        self.assertNotIn("idoyoudocan", self.source)
        self.assertNotIn("token_sha256", self.source)


class TestUbuntuInstallerGtk(unittest.TestCase):
    def setUp(self):
        self.sh = (ROOT / "installer" / "install-ubuntu.sh").read_text(
            encoding="utf-8")
        self.un = (ROOT / "installer" / "uninstall-ubuntu.sh").read_text(
            encoding="utf-8")

    def test_gtk_packages_required_and_proved_by_import(self):
        self.assertIn("python3-gi gir1.2-gtk-3.0", self.sh)
        self.assertIn('gi.require_version("Gtk", "3.0")', self.sh)
        self.assertIn("gtk_window_present", self.sh)

    def test_tk_stays_for_the_form_and_the_fallback(self):
        self.assertIn("python3-tk", self.sh)
        self.assertIn("setup-form.py", self.sh)

    def test_gtk_file_required_compiled_and_copied_beside_the_app(self):
        self.assertIn("techseba_bridge_gtk.py", self.sh)
        self.assertIn('"$AGENT_SOURCE" "$APP_SOURCE" "$GTK_SOURCE"',
                      self.sh)
        self.assertIn('cp "$GTK_SOURCE" '
                      '"$INSTALL_DIR/techseba_bridge_gtk.py"', self.sh)

    def test_uninstall_takes_the_gtk_window_with_the_folder(self):
        self.assertIn("techseba_bridge_gtk.py", self.un)
        self.assertIn('rm -rf "$INSTALL_DIR"', self.un)


@unittest.skipUnless(HAVE_GI, "PyGObject (python3-gi) is not installed")
class TestGtkModule(unittest.TestCase):
    def test_imports_the_same_words_and_logic(self):
        import techseba_bridge_gtk as gtk_app
        self.assertIs(gtk_app.core.STRINGS, app.STRINGS)
        self.assertIs(gtk_app.core.BridgeController, app.BridgeController)
        self.assertEqual(gtk_app.PAGES,
                         ("status", "permissions", "log", "settings"))


def snapshot(**changes):
    snap = {
        "state": "stopped", "running": False, "legacy": False,
        "paused": False, "host": "100.101.102.103", "port": 8765,
        "address": "100.101.102.103:8765", "agent_version": None,
        "paired": False, "client_name": "", "paired_at": None,
        "pairing_open": False, "control_ok": False,
        "permissions": {"screen": True, "input": True, "files": True,
                        "commands": False},
        "config": {"device_name": "আমার PC"}, "device_name": "আমার PC",
        "assistant_name": "", "started_at": None, "last_activity": None,
    }
    snap.update(changes)
    return snap


@unittest.skipUnless(HAVE_GI and HAVE_DISPLAY,
                     "needs PyGObject and a display (xvfb-run counts)")
class TestGtkWindow(unittest.TestCase):
    def setUp(self):
        import techseba_bridge_gtk as gtk_app
        self.gtk_app = gtk_app
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "state").mkdir()
        (self.root / "install").mkdir()
        controller = app.BridgeController(
            self.root / "state", self.root / "install",
            health_fn=lambda host, port: ("refused", None),
            tailscale_fn=lambda: None, platform="linux")
        self.window = gtk_app.BridgeGtkApp(controller, lang="bn")
        # The 3-second refresh is real and would paint this PC's own
        # state over the snapshot a test just handed in.
        self.window._refreshing = True
        self.addCleanup(self.window.window.destroy)
        self.pump()

    def pump(self, seconds=0.2):
        from gi.repository import Gtk
        deadline = time.time() + seconds
        while time.time() < deadline:
            while Gtk.events_pending():
                Gtk.main_iteration()
            time.sleep(0.01)

    def test_four_pages_and_bengali_from_the_one_table(self):
        self.assertEqual(set(self.window.nav_buttons),
                         {"status", "permissions", "log", "settings"})
        self.assertEqual(self.window.nav_buttons["status"].get_label(),
                         app.t("bn", "nav_status"))
        self.assertEqual(set(self.window.permission_switches),
                         set(app.PERMISSIONS))

    def test_snapshot_paints_state_buttons_and_switches(self):
        self.window.snap = snapshot(state="running", running=True,
                                    agent_version="0.4.0",
                                    control_ok=True, pairing_open=True)
        self.window._apply_snapshot()
        self.assertEqual(self.window.w["state_title"].get_text(),
                         app.t("bn", "state_running"))
        self.assertEqual(self.window.w["primary"].get_label(),
                         app.t("bn", "stop"))
        self.assertTrue(
            self.window.permission_switches["screen"].get_active())
        self.assertFalse(
            self.window.permission_switches["commands"].get_active())
        self.assertEqual(self.window.permission_words["commands"]
                         .get_text(), app.t("bn", "off"))
        self.assertEqual(self.window.w["device_entry"].get_text(),
                         "আমার PC")

    def test_pairing_card_shows_code_and_countdown_then_expires(self):
        self.window.snap = snapshot(state="running", running=True)
        self.window.pairing = {"code": "ABCD-EFGH",
                               "expires_at": time.time() + 599}
        self.window._paint_pairing()
        self.pump()
        self.assertTrue(self.window.w["pairing_outer"].get_visible())
        self.assertEqual(self.window.w["code"].get_text(), "ABCD-EFGH")
        self.assertIn("9:", self.window.w["countdown"].get_text())
        self.window.pairing["expires_at"] = time.time() - 1
        self.window._paint_pairing()
        self.assertIsNone(self.window.pairing)
        self.assertFalse(self.window.w["pairing_outer"].get_visible())

    def test_a_real_switch_press_works_and_does_not_wedge_gtk(self):
        # Setting a Gtk.Switch back inside its own notify::active froze
        # the whole window in Xvfb; the press is handled on idle now,
        # and this is the press that proves it.  Stopped bridge, so the
        # permission lands in config.json for the next start.
        self.window.snap = snapshot()
        self.window._apply_snapshot()
        self.window.permission_switches["files"].set_active(False)
        deadline = time.time() + 5
        config = {}
        while time.time() < deadline:
            self.pump(0.1)
            path = self.root / "state" / "config.json"
            if path.exists():
                config = json.loads(path.read_text(encoding="utf-8"))
                if config.get("allow_files") is False:
                    break
        self.assertIs(config.get("allow_files"), False)

    def test_commands_confirm_can_be_refused(self):
        from gi.repository import GLib, Gtk

        def refuse():
            for widget in Gtk.Window.list_toplevels():
                if isinstance(widget, Gtk.Dialog):
                    widget.response(101)        # বাতিল
            return False
        GLib.timeout_add(300, refuse)
        self.assertFalse(self.window.confirm(
            self.window.s("commands_warn_title"),
            self.window.s("commands_warn_body"),
            yes=self.window.s("perm_commands"), danger=True))

    def test_language_rebuild_keeps_page_state_and_typed_names(self):
        self.window.snap = snapshot()
        self.window._apply_snapshot()
        self.window.show_page("settings")
        self.window.w["assistant_entry"].set_text("আমার সহকারী")
        self.window.set_language("en")
        self.pump()
        self.assertEqual(self.window.page, "settings")
        self.assertEqual(self.window.w["state_title"].get_text(),
                         app.t("en", "state_stopped"))
        self.assertEqual(self.window.w["assistant_entry"].get_text(),
                         "আমার সহকারী")
        self.window.set_language("bn")
        self.assertEqual(self.window.w["state_title"].get_text(),
                         app.t("bn", "state_stopped"))


if __name__ == "__main__":
    unittest.main()
