#!/usr/bin/env python3
"""0.4.2: the BOM the Windows installer wrote into its own JSON.

The first real Windows PC, 2026-12-20 (audit log 15:22/15:23 UTC):
every permission switch failed with "config.json is not valid JSON".
Windows PowerShell 5.1's Set-Content -Encoding UTF8 always writes a
byte-order mark, and json.loads refuses one -- so the installer's own
config.json/install.json were silently ignored at startup (the owner's
chosen commands, name and port lost) and no switch or setting could be
saved afterwards.  Linux never had it: nothing there writes a BOM.

Fixed from both ends, and pinned down here: Python reads every JSON
file utf-8-sig (a plain file reads exactly as before, an old BOM file
reads too and heals on the first save, because writing stays plain
utf-8), and the installer writes UTF-8 without a BOM.  The .ps1 files
themselves keep their BOM on purpose -- PowerShell 5.1 reads a
BOM-less script as the legacy code page and the Bengali would break.
"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT / "app"))
import techseba_bridge_agent as agent  # noqa: E402
import techseba_bridge_app as app  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "bridge_client", ROOT / "client" / "bridge.py")
client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(client)

BOM = b"\xef\xbb\xbf"


def write_bom_json(path, data):
    """Exactly what PowerShell 5.1 Set-Content -Encoding UTF8 left."""
    path.write_bytes(BOM + (json.dumps(data, ensure_ascii=False, indent=2)
                            + "\r\n").encode("utf-8"))


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state"
        self.state.mkdir()


class TestAgentBomConfig(Case):
    def test_startup_honours_the_installers_choices(self):
        write_bom_json(self.state / "config.json", {
            "allow_commands": True, "device_name": "আমার PC",
            "assistant_name": "সহকারী", "port": 8766})
        bridge = agent.Agent(self.state, agent.FakeBackend(), quiet=True)
        self.assertTrue(bridge.commands_enabled)
        self.assertEqual(bridge.config["port"], 8766)
        self.assertEqual(bridge.assistant_name, "সহকারী")

    def test_the_switch_that_failed_on_the_real_pc(self):
        # The exact failure: BOM config, owner flips commands on.
        write_bom_json(self.state / "config.json", {
            "allow_commands": False, "device_name": "আমার PC", "port": 8766})
        bridge = agent.Agent(self.state, agent.FakeBackend(), quiet=True)
        result = bridge.handle_control(
            {"id": "bom", "action": "set_permission",
             "args": {"name": "commands", "enabled": True}})
        self.assertTrue(result["ok"], result)
        self.assertTrue(bridge.commands_enabled)
        raw = (self.state / "config.json").read_bytes()
        self.assertFalse(raw.startswith(BOM))       # healed by the save
        saved = json.loads(raw.decode("utf-8"))     # plain utf-8 now
        self.assertIs(saved["allow_commands"], True)
        self.assertEqual(saved["device_name"], "আমার PC")   # nothing lost
        self.assertEqual(saved["port"], 8766)

    def test_settings_and_a_bom_control_request_and_state(self):
        write_bom_json(self.state / "config.json", {"port": 8766})
        write_bom_json(self.state / "state.json",
                       {"token_sha256": "ab" * 32, "client_name": "x"})
        bridge = agent.Agent(self.state, agent.FakeBackend(), quiet=True)
        self.assertTrue(bridge.paired)              # pairing never lost
        (self.state / "control-request.json").write_bytes(
            BOM + json.dumps({"id": "r", "action": "set_settings",
                              "args": {"device_name": "নতুন নাম"}}).encode())
        self.assertTrue(bridge.process_control_request())
        result = json.loads(
            (self.state / "control-result.json").read_text("utf-8"))
        self.assertTrue(result["ok"], result)
        self.assertEqual(bridge.config["device_name"], "নতুন নাম")

    def test_a_plain_file_is_exactly_as_before(self):
        (self.state / "config.json").write_text(
            json.dumps({"allow_commands": True}), encoding="utf-8")
        bridge = agent.Agent(self.state, agent.FakeBackend(), quiet=True)
        self.assertTrue(bridge.commands_enabled)
        # And genuinely broken JSON is still refused, not replaced.
        (self.state / "config.json").write_bytes(BOM + b"{not json")
        with self.assertRaises(agent.ControlError):
            bridge.set_permission("screen", False)


class TestAppAndClientBom(Case):
    def test_app_reads_and_heals_bom_config_and_install(self):
        write_bom_json(self.state / "config.json",
                       {"allow_commands": False, "device_name": "আমার PC"})
        write_bom_json(self.state / "install.json", {"port": 8766})
        self.assertEqual(app.read_json(self.state / "install.json")["port"],
                         8766)
        self.assertEqual(app.read_json(self.state / "config.json")
                         ["device_name"], "আমার PC")
        saved = app.update_config(self.state, {"allow_commands": True})
        self.assertIs(saved["allow_commands"], True)
        self.assertEqual(saved["device_name"], "আমার PC")
        self.assertFalse(
            (self.state / "config.json").read_bytes().startswith(BOM))

    def test_client_profiles_with_a_bom(self):
        path = self.state / "profiles.json"
        write_bom_json(path, {"default": "pc", "devices": {"pc": {}}})
        with mock.patch.dict(os.environ,
                             {"TECHSEBA_BRIDGE_PROFILES": str(path)}):
            self.assertEqual(client.load_profiles()["default"], "pc")


class TestInstallerWritesNoBom(unittest.TestCase):
    """Source guards, as in test_installers_app.py: no Windows here."""

    def code(self, name):
        text = (ROOT / name).read_text(encoding="utf-8-sig")
        return "\n".join(line for line in text.splitlines()
                         if not line.lstrip().startswith("#"))

    def test_no_set_content_utf8_anywhere(self):
        for name in ("installer/Install-TechsebaBridge.ps1",
                     "installer/TechsebaBridge-Control.ps1",
                     "installer/Uninstall.ps1"):
            self.assertNotRegex(self.code(name),
                                r"Set-Content[^\n]*-Encoding\s+UTF8", name)

    def test_json_and_python_path_go_through_the_helper(self):
        ps1 = self.code("installer/Install-TechsebaBridge.ps1")
        self.assertIn("function Write-Utf8NoBom", ps1)
        self.assertIn("[System.IO.File]::WriteAllText", ps1)
        self.assertIn("System.Text.UTF8Encoding($false)", ps1)
        self.assertIn("Write-Utf8NoBom $configPath", ps1)
        self.assertIn("Write-Utf8NoBom (Join-Path $InstallDir 'install.json')",
                      ps1)
        self.assertIn(
            "Write-Utf8NoBom (Join-Path $InstallDir 'python-path.txt')", ps1)

    def test_reads_say_utf8_and_scripts_keep_their_own_bom(self):
        # A BOM-less config with Bengali names must not be read back as
        # the legacy code page; the scripts keep the BOM that makes
        # PowerShell 5.1 read THEIR Bengali correctly.
        for name in ("installer/Install-TechsebaBridge.ps1",
                     "installer/TechsebaBridge-Control.ps1",
                     "installer/Uninstall.ps1"):
            for line in self.code(name).splitlines():
                if "Get-Content" in line:
                    self.assertIn("-Encoding UTF8", line, (name, line))
            self.assertTrue((ROOT / name).read_bytes().startswith(BOM), name)

    def test_version_everywhere(self):
        self.assertEqual(agent.VERSION, "0.4.2")
        self.assertEqual(app.VERSION, "0.4.2")
        self.assertEqual(client.VERSION, "0.4.2")
        self.assertEqual((ROOT / "VERSION").read_text("utf-8"), "0.4.2\n")


if __name__ == "__main__":
    unittest.main()
