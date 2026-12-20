#!/usr/bin/env python3
"""No PC password box, anywhere - pinned down.

On the first real setup (2026-12-20) Windows rejected the owner's correct
password in the old proof-of-owner box (PIN / Microsoft accounts do that),
while leaving it out worked.  At the owner's word the box is gone from
both systems: the locks are the owner's Tailscale network plus the
one-time pairing code.  Ubuntu asks sudo only when something really needs
it, and then sudo itself asks in the terminal.

These are source guards, deliberately: the installers cannot be run here,
but a password field creeping back in must fail loudly.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name):
    return (ROOT / name).read_text(encoding="utf-8-sig")


class TestNoPasswordBox(unittest.TestCase):
    def test_windows_form_never_asks(self):
        ps = read("installer/Install-TechsebaBridge.ps1")
        for gone in ("txtPassword", "chkNoPassword", "ValidateCredentials",
                     "UseSystemPasswordChar", "Test-OwnerPassword",
                     "'Windows password'"):
            self.assertNotIn(gone, ps)
        # The consent box is still the gate.
        self.assertIn("আমি এই PC-র মালিক", ps)
        self.assertIn("consent-checkbox", ps)

    def test_ubuntu_never_collects_a_password(self):
        sh = read("installer/install-ubuntu.sh")
        for gone in ("PASSWORD", "sudo -S", "--add-password",
                     "zenity --password", "read -r -s"):
            self.assertNotIn(gone, sh)
        # Sudo is lazy and its own prompt: -v in the terminal, and packages
        # already installed mean no sudo at all.
        self.assertIn("sudo -v", sh)
        self.assertIn("dpkg-query", sh)
        self.assertIn("install_packages", sh)
        # The zenity form is 3 entries + 4 choices, read as fields 0..6.
        self.assertEqual(sh.count("--add-entry="), 3)
        self.assertEqual(sh.count("--add-combo="), 4)
        self.assertNotIn("fields[7]", sh)
        self.assertIn("fields[6]", sh)

    def test_tkinter_form_has_no_password_entry(self):
        form = read("installer/setup-form.py")
        self.assertNotIn('show="•"', form)
        self.assertNotIn('"password":', form)
        self.assertIn('"consent": "yes"', form)

    def test_guide_and_readme_say_so(self):
        setup = read("SETUP.md")
        self.assertIn("PC-র পাসওয়ার্ডের কোনো ঘর নেই", setup)
        self.assertIn("There is no PC password box", setup)
        self.assertNotIn("৫টা ঘর", setup)
        self.assertNotIn("five boxes", setup)
        readme = read("README.md")
        self.assertIn("No PC password, ever", readme)
        self.assertIsNone(re.search(r"password, and five boxes", readme))


if __name__ == "__main__":
    unittest.main()
