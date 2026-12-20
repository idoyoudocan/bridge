#!/usr/bin/env python3
"""v0.4.0: one app window, not four terminal shortcuts - pinned down.

The owner asked for a full windowed software on Windows and Ubuntu,
because ordinary people are frightened by a terminal.  These are source
guards, deliberately: neither installer can be run here (there is no
Windows, and this box must not have packages installed into it), but the
things that would quietly break that promise must fail loudly:

* the app is copied next to the agent, which is where it looks for it,
  and the uninstaller next to both, which is where its button looks;
* Tkinter is proved, never assumed - python3-tk on Ubuntu, a real
  ``import tkinter`` on Windows - so no icon opens nothing;
* ONE shortcut, no terminal behind it (Terminal=false, pythonw.exe),
  the old Start / Pair / Pause / Resume removed by name, and autostart
  is the app with --start, never a silent agent or a console;
* the honest-success rule survived the move off the terminal: the
  installer starts the agent itself, proves the code file AND /health,
  shows the code big, and only then opens the app - in that order;
* uninstall stops our agent and our window (by full path and a verified
  runtime.json PID, never a stranger), removes the new icons, and says
  what it could not remove.

PowerShell syntax is NOT checked here: there is no PowerShell on this
machine, and a pretend parser would be worse than saying so.  The shell
scripts are checked with ``bash -n`` when bash is there.
"""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8-sig")


def between(text, start, end):
    """The part of ``text`` from ``start`` up to ``end`` (both must exist)."""
    return text[text.index(start):text.index(end, text.index(start))]


class TestUbuntuApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sh = read("installer/install-ubuntu.sh")

    def test_app_found_the_same_three_ways_and_required(self):
        for place in ("../app/techseba_bridge_app.py",
                      '"$SCRIPT_DIR/techseba_bridge_app.py"',
                      "app/techseba_bridge_app.py"):
            self.assertIn(place, self.sh)
        # Before the form, and missing means stop - not a windowless bridge.
        self.assertLess(self.sh.index("APP_SOURCE="),
                        self.sh.index("if ! show_form"))
        self.assertIn("জানালা ছাড়া Bridge বসিয়ে দিচ্ছি না", self.sh)

    def test_tkinter_and_a_bengali_font(self):
        self.assertIn("python3-tk", self.sh)
        self.assertIn("import tkinter", self.sh)
        # The light Noto package, only when no Bengali font is there, and
        # a font failure never stops the setup.
        self.assertIn("fonts-noto-core", self.sh)
        self.assertIn("fc-list :lang=bn", self.sh)
        self.assertIn("সেটআপ আটকাচ্ছে না", self.sh)
        # Explained in a window before sudo is ever asked for.
        packages = between(self.sh, "install_packages() {", "apt_install() {")
        self.assertLess(packages.index("window_choice"),
                        packages.index("ensure_sudo"))

    def test_app_and_uninstaller_beside_the_agent(self):
        self.assertIn('cp "$APP_SOURCE" "$INSTALL_DIR/techseba_bridge_app.py"',
                      self.sh)
        self.assertIn("uninstall-ubuntu.sh setup-form.py", self.sh)
        self.assertIn('cp "$SCRIPT_DIR/techseba-bridge-control.sh"', self.sh)

    def test_one_icon_no_terminal(self):
        maker = between(self.sh, "make_app_desktop_file() {",
                        "remove_old_terminal_shortcuts() {")
        self.assertIn("Name=Techseba Bridge\n", maker)
        self.assertIn('Exec=python3 "$INSTALL_DIR/techseba_bridge_app.py"',
                      maker)
        self.assertIn("Terminal=false", maker)
        self.assertIn("Icon=network-workgroup", maker)   # a system icon name
        self.assertNotIn("control", maker)
        self.assertNotIn("Terminal=true", self.sh)
        # Desktop and the app list, one name.
        self.assertIn('"$DESKTOP_DIR/techseba-bridge.desktop"', self.sh)
        self.assertIn('"$HOME/.local/share/applications/"', self.sh)
        # No new Start / Pair / Pause / Resume is ever made.
        self.assertNotIn("Techseba Bridge - Start|", self.sh)
        self.assertNotIn("make_desktop_file ", self.sh)

    def test_old_shortcuts_removed_by_exact_name(self):
        removal = between(self.sh, "remove_old_terminal_shortcuts() {",
                          "keep_awake() {")
        self.assertIn("for action in start pair pause resume", removal)
        self.assertIn("techseba-bridge-$action.desktop", removal)
        self.assertNotIn("rm -rf", removal)
        self.assertIn('remove_old_terminal_shortcuts "$DESKTOP_DIR"', self.sh)

    def test_autostart_is_the_app_with_start(self):
        self.assertRegex(
            self.sh,
            r'make_app_desktop_file "\$AUTOSTART_FILE" \\\n\s+"[^"]+" --start')

    def test_agent_proved_code_shown_then_app(self):
        main = self.sh[self.sh.index('step "ধাপ ৩'):]
        # Directly, no terminal window, code through the agent's own file.
        self.assertIn("run_detached", main)
        self.assertIn('--port "$PORT" --pair --code-file "$CODE_FILE"', main)
        self.assertNotIn("open_terminal", self.sh)
        self.assertNotIn("techseba-bridge-control.sh\" pair", self.sh)
        # The banner carries the code, so agent output is never a log.
        self.assertIn('setsid "$@" >/dev/null', self.sh)
        # Both proofs, a paused bridge asked about, then the code window,
        # then the app - in that order, so the code is never behind it.
        self.assertIn('bridge_health "$IP" "$PORT" pairing', main)
        self.assertLess(main.index('"$STATE_DIR/PAUSED"'),
                        main.index("run_detached"))
        self.assertLess(main.index("PROVEN=yes"), main.index("show_final"))
        self.assertLess(main.index("show_final"), main.index("open_bridge_app"))
        self.assertIn("কোনো কোডও দেখাচ্ছি না", main)

    def test_app_opened_with_start_and_checked(self):
        opener = between(self.sh, "open_bridge_app() {", "port_free() {")
        self.assertIn("techseba_bridge_app.py", opener)
        self.assertIn("--start", opener)
        self.assertIn('kill -0 "$pid"', opener)
        # A window that did not open is said, with the bridge still proved.
        self.assertIn("Bridge চলছে, কিন্তু app-এর জানালাটা খুলল না", opener)

    def test_decisions_reach_a_window(self):
        # zenity first, tkinter behind it, terminal only with no display.
        self.assertIn("window_choice() {", self.sh)
        self.assertIn("setup-form.py\" --question", self.sh)
        self.assertIn("setup-form.py\" --error", self.sh)
        form = read("installer/setup-form.py")
        for mode in ('"--message"', '"--error"', '"--question"', '"--final"'):
            self.assertIn(mode, form)
        # The final window sends people to the app, not to a terminal.
        self.assertIn("Techseba Bridge app-টা খুলবে", form)
        self.assertNotIn("জানালাটা খোলা রাখুন", form)


class TestWindowsApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps = read("installer/Install-TechsebaBridge.ps1")

    def test_app_found_the_same_three_ways_and_required(self):
        self.assertIn("function Find-AppSource", self.ps)
        for place in (r"..\app\techseba_bridge_app.py",
                      "'techseba_bridge_app.py'",
                      r"app\techseba_bridge_app.py"):
            self.assertIn(place, self.ps)
        self.assertLess(self.ps.index("$appSource = Find-AppSource"),
                        self.ps.index("$choices = Show-SetupForm"))
        # The .exe-only path is gone: no window could control it.
        self.assertNotIn("Find-AgentExe", self.ps)
        self.assertNotIn("$agentExe", self.ps)

    def test_tkinter_proved_never_assumed(self):
        self.assertIn("function Test-Tkinter", self.ps)
        self.assertIn("-c 'import tkinter'", self.ps)
        ensure = between(self.ps, "function Ensure-Python {",
                         "function Find-AgentSource")
        self.assertIn("tcl/tk and IDLE", ensure)
        self.assertIn("python.org", ensure)
        # Windowless Python stops the setup in a window, not a shrug.
        self.assertIn("জানালার অংশটা নেই", ensure)
        self.assertIn("Show-ChoiceWindow", ensure)

    def test_pythonw_and_the_honest_fallback(self):
        self.assertIn("'pythonw.exe'", self.ps)
        self.assertIn("$script:AppHasConsole", self.ps)
        # Said in the final window, where the owner is reading.
        final = between(self.ps, "function Show-FinalWindow",
                        "function Install-WithWinget")
        self.assertIn("pythonw.exe নেই", final)
        self.assertIn("-AppHasConsole:$script:AppHasConsole", self.ps)

    def test_app_and_uninstaller_beside_the_agent(self):
        self.assertIn("Copy-Item $appSource", self.ps)
        self.assertIn("'techseba_bridge_app.py') -Force", self.ps)
        self.assertIn("foreach ($extra in 'Uninstall.ps1', 'Uninstall.bat')",
                      self.ps)
        self.assertIn("TechsebaBridge-Control.ps1", self.ps)

    def test_one_shortcut_desktop_and_start_menu(self):
        self.assertNotIn("function New-BridgeShortcut", self.ps)
        self.assertNotIn("New-BridgeShortcut ", self.ps)
        publish = between(self.ps, "function Publish-Setup",
                          "function Start-BridgeAndProveIt")
        self.assertIn("GetFolderPath('Desktop')) 'Techseba Bridge.lnk'",
                      publish)
        self.assertIn("GetFolderPath('Programs')) 'Techseba Bridge.lnk'",
                      publish)
        self.assertNotIn("Techseba Bridge - Start.lnk", publish)
        shortcut = between(self.ps, "function New-AppShortcut",
                           "function Remove-OldTerminalShortcuts")
        self.assertIn("$shortcut.TargetPath = $script:AppPython", shortcut)
        self.assertNotIn("powershell.exe", shortcut)
        self.assertNotIn("Control", shortcut)

    def test_old_shortcuts_removed_and_autostart_is_start(self):
        removal = between(self.ps, "function Remove-OldTerminalShortcuts",
                          "function Get-PowerSettingSeconds")
        self.assertIn("'Start', 'Pair', 'Pause', 'Resume'", removal)
        self.assertIn('"Techseba Bridge - $name.lnk"', removal)
        self.assertIn("Remove-OldTerminalShortcuts\n", self.ps)
        # --start is written by one place, used by Startup and the opener.
        self.assertIn("$arguments += ' --start'", self.ps)
        self.assertIn("New-AppShortcut $startupShortcut", self.ps)
        self.assertRegex(self.ps, r"New-AppShortcut \$startupShortcut [^\n]+ -Start")
        # The app's .cmd autostart fallback never survives a "no".
        self.assertIn("'Techseba Bridge.cmd'", self.ps)

    def test_agent_proved_code_shown_then_app(self):
        start = between(self.ps, "function Start-BridgeAndProveIt",
                        "function Open-BridgeApp")
        self.assertIn("'--code-file'", start)
        self.assertIn("'--pair'", start)
        self.assertIn("Start-Process $script:AppPython", start)
        # No console, and nothing redirected to a file: the banner has
        # the code in it.
        self.assertNotIn("TechsebaBridge-Control", start)
        self.assertNotIn("RedirectStandard", start)
        self.assertIn("pairing_open", start)
        self.assertIn("ExitCode", start)
        main = self.ps[self.ps.index("# ---- step 3"):]
        self.assertLess(main.index("'PAUSED'"),
                        main.index("Start-BridgeAndProveIt $ip"))
        self.assertLess(main.index("Show-FinalWindow"),
                        main.index("Open-BridgeApp"))
        opener = between(self.ps, "function Open-BridgeApp",
                         "function Get-StartProblemText")
        self.assertIn("Get-AppArguments -Start", opener)
        self.assertIn("HasExited", opener)
        self.assertIn("জানালাটা খুলল না", opener)


class TestUninstallTakesTheAppToo(unittest.TestCase):
    def test_ubuntu(self):
        sh = read("installer/uninstall-ubuntu.sh")
        # Ours by full path, plus runtime.json only when it really is us.
        self.assertIn("our_pids techseba_bridge_agent.py", sh)
        self.assertIn("our_pids techseba_bridge_app.py", sh)
        self.assertIn("runtime.json", sh)
        self.assertIn("/proc/$pid/cmdline", sh)
        # Agent first, then the window, then files.
        self.assertLess(sh.index('stop_pids "Bridge"'),
                        sh.index('stop_pids "App-এর জানালা"'))
        self.assertLess(sh.index('stop_pids "App-এর জানালা"'),
                        sh.index('rm -rf "$INSTALL_DIR"'))
        # The new icon, the old four, autostart - and a checked receipt.
        self.assertIn('"$DESKTOP_DIR/techseba-bridge.desktop"', sh)
        self.assertIn("applications/techseba-bridge.desktop", sh)
        self.assertIn("for action in start pair pause resume", sh)
        self.assertIn("desktop-icon", sh)
        # Launched from the app with no terminal, it finds one to be seen in.
        self.assertIn("TECHSEBA_BRIDGE_REEXEC", sh)

    def test_windows(self):
        ps = read("installer/Uninstall.ps1")
        self.assertIn("function Get-OurProcesses", ps)
        self.assertIn("Get-OurProcesses 'techseba_bridge_agent.py'", ps)
        self.assertIn("Get-OurProcesses 'techseba_bridge_app.py'", ps)
        self.assertIn("'runtime.json'", ps)
        self.assertIn("CommandLine.Contains($path)", ps)
        # Agent first, then the window.
        loop = ps[ps.index("$agentPids = @("):]
        self.assertLess(loop.index("foreach ($id in $agentPids)"),
                        loop.index("foreach ($id in $appPids)"))
        for name in ("'Techseba Bridge.lnk'", "'Techseba Bridge - Start.lnk'",
                     "'Techseba Bridge.cmd'"):
            self.assertIn(name, ps)
        self.assertIn("GetFolderPath('Programs')", ps)
        # Files still held open are named, never claimed gone.
        self.assertIn("$remaining", ps)
        self.assertIn("এখনো আটকে আছে", ps)


class TestControlScriptsStayButNothingPointsAtThem(unittest.TestCase):
    def test_kept_and_app_first(self):
        for name in ("installer/techseba-bridge-control.sh",
                     "installer/TechsebaBridge-Control.ps1"):
            text = read(name)
            self.assertIn("techseba_bridge_app.py", text)
            self.assertIn("no shortcut points", text)

    def test_build_exe_says_what_it_is_not(self):
        ps = read("installer/build-exe.ps1")
        self.assertIn("techseba_bridge_app.py", ps)
        self.assertIn("does not\n      build the app", ps.replace("\r\n", "\n"))
        self.assertNotIn("the installer uses it and skips Python", ps)


@unittest.skipUnless(shutil.which("bash"), "bash is not on this machine")
class TestShellSyntax(unittest.TestCase):
    def test_bash_n(self):
        for name in ("install-ubuntu.sh", "uninstall-ubuntu.sh",
                     "techseba-bridge-control.sh"):
            result = subprocess.run(
                ["bash", "-n", str(ROOT / "installer" / name)],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0,
                             f"{name}: {result.stderr}")


if __name__ == "__main__":
    unittest.main()
