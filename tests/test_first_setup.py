#!/usr/bin/env python3
"""Regression tests for the first real setup.

What actually happened on a Windows PC: another program already held the
default port, the agent never started, the installer still said "done",
the pairing code (scraped from the console) never reached the setup
window, and Bengali conjuncts were broken in the legacy console.

So, pinned down here:

* ``--code-file`` exists only after a successful bind, only when pairing
  is open, and holds just the code plus a newline (0600 on POSIX).  A
  stale file from an earlier run is removed first.
* A taken port is exit code 3 with a clear bilingual explanation, no
  code file, and nothing that sounds like success.
* ``--plain-console`` screen text is English/ASCII only -- no Bengali
  characters anywhere -- while the default keeps Bengali + English.
* No assistant name is built in: "your AI assistant" unless config.json
  carries ``assistant_name``.
* /health identity is exactly name/version/paired/pairing_open, and the
  client refuses another program answering on that port, in plain words,
  without sending the pairing code.
* An address with a port in it really uses that port.

Run:  python3 -m unittest discover -s tests -v
"""

import contextlib
import http.client
import importlib.util
import io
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import techseba_bridge_agent as agent_mod  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "bridge_client", ROOT / "client" / "bridge.py")
client_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(client_mod)

AGENT = ROOT / "agent" / "techseba_bridge_agent.py"
CLIENT = ROOT / "client" / "bridge.py"
BENGALI = re.compile(r"[\u0980-\u09ff]")
CODE = re.compile(r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def get_health(port: int):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        return response.status, json.loads(response.read().decode())
    finally:
        conn.close()


class AgentProcess:
    """The real agent command line, fake desktop, localhost."""

    def __init__(self, case: unittest.TestCase, port: int, *extra,
                 config=None, state=None):
        self.tmp = tempfile.TemporaryDirectory()
        case.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state_dir = self.root / "state"
        self.state_dir.mkdir()
        if config is not None:
            (self.state_dir / "config.json").write_text(
                json.dumps(config), encoding="utf-8")
        if state is not None:
            (self.state_dir / "state.json").write_text(
                json.dumps(state), encoding="utf-8")
        self.code_file = self.root / "setup" / "pairing-code.txt"
        self.port = port
        self.argv = [sys.executable, str(AGENT), "--localhost", "--fake",
                     "--port", str(port), "--state-dir", str(self.state_dir),
                     *extra]
        self.proc = None

    def start(self):
        self.proc = subprocess.Popen(self.argv, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True,
                                     encoding="utf-8")
        return self

    def run_to_exit(self):
        return subprocess.run(self.argv, capture_output=True, text=True,
                              encoding="utf-8", timeout=20)

    def wait_health(self, seconds=10):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if self.proc.poll() is not None:
                out, err = self.proc.communicate()
                raise AssertionError(
                    f"agent exited {self.proc.returncode} before /health\n"
                    f"stdout:\n{out}\nstderr:\n{err}")
            try:
                return get_health(self.port)
            except OSError:
                time.sleep(0.05)
        raise AssertionError("agent never answered /health")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                return self.proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                return self.proc.communicate(timeout=5)
        return self.proc.communicate() if self.proc else ("", "")


class TestCodeFileAndHealth(unittest.TestCase):
    def test_code_file_only_after_a_real_bind_and_it_really_pairs(self):
        port = free_port()
        run = AgentProcess(self, port, "--plain-console")
        run.argv += ["--code-file", str(run.code_file)]
        run.start()
        try:
            status, health = run.wait_health()
            # The identity installers and the client check, exactly.
            self.assertEqual(status, 200)
            self.assertEqual(set(health),
                             {"name", "version", "paired", "pairing_open"})
            self.assertEqual(health["name"], "techseba-bridge")
            self.assertEqual(health["version"], "0.4.1")
            self.assertIs(health["paired"], False)
            self.assertIs(health["pairing_open"], True)

            self.assertTrue(run.code_file.exists())
            raw = run.code_file.read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            self.assertEqual(raw.count(b"\n"), 1)      # code + newline only
            code = raw.decode("ascii").strip()
            self.assertRegex(code, CODE)
            if os.name == "posix":
                self.assertEqual(
                    stat.S_IMODE(run.code_file.stat().st_mode), 0o600)

            # The file's code is the live one, not decoration.
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request("POST", "/pair",
                             body=json.dumps({"code": code,
                                              "client_name": "AI assistant"}),
                             headers={"Content-Type": "application/json"})
                response = conn.getresponse()
                payload = json.loads(response.read().decode())
            finally:
                conn.close()
            self.assertEqual(response.status, 200)
            self.assertEqual(len(payload["token"]), 64)   # never printed
        finally:
            out, err = run.stop()
        # Plain console, whole run: not one Bengali character, ASCII only.
        self.assertIsNone(BENGALI.search(out + err))
        (out + err).encode("ascii")
        self.assertIn("TECHSEBA BRIDGE", out)
        self.assertIn("your AI assistant", out)
        self.assertIn("Ctrl+C", out)

    def test_no_pairing_means_no_code_file(self):
        port = free_port()
        run = AgentProcess(
            self, port, state={"token_sha256": "0" * 64,
                               "client_name": "AI assistant"})
        run.argv += ["--code-file", str(run.code_file)]
        run.start()
        try:
            _, health = run.wait_health()
            self.assertIs(health["paired"], True)
            self.assertIs(health["pairing_open"], False)
            self.assertFalse(run.code_file.exists())
        finally:
            run.stop()

    def test_write_pairing_code_file_is_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "deep" / "code.txt"
            agent_mod.write_pairing_code_file(path, "ABCD-2345")
            self.assertEqual(path.read_bytes(), b"ABCD-2345\n")
            # Replacing an existing file leaves no temp file behind.
            agent_mod.write_pairing_code_file(path, "WXYZ-6789")
            self.assertEqual(path.read_bytes(), b"WXYZ-6789\n")
            self.assertEqual([p.name for p in path.parent.iterdir()],
                             ["code.txt"])


class TestTakenPort(unittest.TestCase):
    def occupied(self):
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)                     # another program, really there
        self.addCleanup(sock.close)
        return sock.getsockname()[1]

    def test_taken_port_exit_3_no_file_clear_bilingual_error(self):
        port = self.occupied()
        run = AgentProcess(self, port)
        run.argv += ["--code-file", str(run.code_file)]
        # A stale code from an earlier run must not survive to be read as
        # this run's success.
        run.code_file.parent.mkdir(parents=True)
        run.code_file.write_text("STAL-ECOD\n", encoding="ascii")

        result = run.run_to_exit()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.returncode, agent_mod.EXIT_BIND_FAILED)
        self.assertFalse(run.code_file.exists())
        self.assertNotIn("STAL-ECOD", result.stdout + result.stderr)
        self.assertNotIn("PAIRING CODE", result.stdout)
        for words in ("HAS NOT STARTED", str(port), "already in use",
                      "Another program", "Close the other",
                      "--port", "No pairing code was made"):
            self.assertIn(words, result.stderr)
        self.assertIsNotNone(BENGALI.search(result.stderr))   # bilingual
        self.assertIn("চালু হয়নি", result.stderr)

    def test_taken_port_plain_console_is_english_only(self):
        port = self.occupied()
        run = AgentProcess(self, port, "--plain-console")
        run.argv += ["--code-file", str(run.code_file)]
        result = run.run_to_exit()
        self.assertEqual(result.returncode, 3)
        self.assertFalse(run.code_file.exists())
        self.assertIsNone(BENGALI.search(result.stdout + result.stderr))
        (result.stdout + result.stderr).encode("ascii")
        self.assertIn("HAS NOT STARTED", result.stderr)


class TestBannerAndNames(unittest.TestCase):
    def make_agent(self, config=None, plain=False, state=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state_dir = Path(tmp.name)
        if config is not None:
            (state_dir / "config.json").write_text(json.dumps(config),
                                                   encoding="utf-8")
        if state is not None:
            (state_dir / "state.json").write_text(json.dumps(state),
                                                  encoding="utf-8")
        return agent_mod.Agent(state_dir, agent_mod.FakeBackend(),
                               plain_console=plain)

    def test_default_banner_bengali_and_english_no_built_in_name(self):
        agent = self.make_agent()
        text = agent_mod.banner_text(agent, "100.101.2.3", 8766, "ABCD-2345")
        self.assertIn("TECHSEBA BRIDGE", text)
        self.assertIn("Techseba", text)
        self.assertIn("Md Imran Hossain", text)
        self.assertIn("0.4.1", text)
        self.assertIn("your AI assistant", text)
        self.assertIn("আপনার AI সহকারী", text)
        self.assertNotRegex(text, r"\bIdo\b")
        self.assertIn("ABCD-2345", text)
        self.assertIn("http://100.101.2.3:8766", text)
        self.assertIn("Ctrl+C", text)
        self.assertIn("close this window", text)
        self.assertIsNotNone(BENGALI.search(text))

    def test_plain_banner_has_no_bengali_at_all(self):
        agent = self.make_agent(plain=True)
        text = agent_mod.banner_text(agent, "100.101.2.3", 8766, "ABCD-2345")
        self.assertIsNone(BENGALI.search(text))
        text.encode("ascii")               # ASCII only, legacy-console safe
        self.assertIn("your AI assistant", text)
        self.assertIn("ABCD-2345", text)
        self.assertIn("TO STOP", text)

    def test_assistant_name_from_config_is_used(self):
        agent = self.make_agent(config={"assistant_name": "Mina"})
        text = agent_mod.banner_text(agent, "127.0.0.1", 8765, "ABCD-2345")
        self.assertIn("for Mina", text)
        self.assertIn("give this to Mina", text)
        self.assertIn("Mina-কে দিন", text)
        self.assertNotIn("your AI assistant", text)

    def test_bengali_assistant_name_falls_back_in_plain_mode(self):
        agent = self.make_agent(config={"assistant_name": "আমার সহকারী"},
                                plain=True)
        text = agent_mod.banner_text(agent, "127.0.0.1", 8765, "ABCD-2345")
        self.assertIsNone(BENGALI.search(text))
        self.assertIn("your AI assistant", text)

    def test_say_plain_mode_keeps_screen_ascii_log_untouched(self):
        agent = self.make_agent(plain=True)
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            agent.say("error opening আমার ফাইল.txt")
        self.assertIsNone(BENGALI.search(shown.getvalue()))
        shown.getvalue().encode("ascii")
        # Default mode keeps the real text on screen.
        agent = self.make_agent()
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            agent.say("error opening আমার ফাইল.txt")
        self.assertIn("আমার ফাইল", shown.getvalue())

    def test_parser_flags_and_version(self):
        args = agent_mod.build_parser().parse_args([])
        self.assertIsNone(args.code_file)
        self.assertFalse(args.plain_console)
        args = agent_mod.build_parser().parse_args(
            ["--code-file", "somewhere/code.txt", "--plain-console"])
        self.assertEqual(str(args.code_file), "somewhere/code.txt")
        self.assertTrue(args.plain_console)
        self.assertEqual(agent_mod.VERSION, "0.4.1")
        self.assertEqual(agent_mod.EXIT_BIND_FAILED, 3)


# --------------------------------------------------------------------------
# Client: the port in the address, and another program on that port
# --------------------------------------------------------------------------

def serve_once(case, status, body: bytes, content_type="application/json"):
    """A tiny server that answers everything the same way, recording paths."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            seen.append(self.path)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = _answer
        do_POST = _answer

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(server.server_close)
    case.addCleanup(server.shutdown)
    return server.server_address[1], seen


class TestClientAddressAndIdentity(unittest.TestCase):
    def test_port_in_the_address_is_the_port_used(self):
        self.assertEqual(client_mod.parse_host("100.101.2.3"),
                         ("100.101.2.3", 8765))
        self.assertEqual(client_mod.parse_host("100.101.2.3:8766"),
                         ("100.101.2.3", 8766))
        self.assertEqual(client_mod.parse_host("http://100.101.2.3:8766/"),
                         ("100.101.2.3", 8766))
        self.assertEqual(client_mod.parse_host("http://pc.tail.ts.net:9000"),
                         ("pc.tail.ts.net", 9000))
        self.assertEqual(client_mod.parse_host("[::1]:8766"), ("::1", 8766))
        for bad in ("100.101.2.3:banana", "100.101.2.3:99999",
                    "100.101.2.3:0", "http://100.101.2.3:99999/",
                    ":8766", ""):
            with self.assertRaises(client_mod.BridgeError, msg=bad):
                client_mod.parse_host(bad)

    def test_no_built_in_client_name(self):
        args = client_mod.build_parser().parse_args(
            ["pair", "pc", "100.101.2.3:8766", "ABCD-2345"])
        self.assertEqual(args.client_name, "AI assistant")
        args = client_mod.build_parser().parse_args(
            ["pair", "pc", "100.101.2.3", "ABCD-2345",
             "--client-name", "Mina"])
        self.assertEqual(args.client_name, "Mina")

    def test_another_program_is_named_as_such(self):
        cases = [
            (200, json.dumps({"name": "some-other-agent",
                              "version": "9"}).encode(), "some-other-agent"),
            (200, b"<html>hello</html>", "not even JSON"),
            (404, b"OTHER-PROGRAM-BODY-MUST-NOT-BE-SHOWN", "HTTP 404"),
            (200, json.dumps({"name": "techseba-bridge"}).encode(),
             "missing the version"),
        ]
        for status, body, expected in cases:
            port, seen = serve_once(self, status, body)
            client = client_mod.Client("127.0.0.1", port, timeout=5,
                                       proxy_disabled=True)
            with self.assertRaises(client_mod.BridgeError) as caught:
                client_mod.verified_health(client, "127.0.0.1", port)
            message = str(caught.exception)
            self.assertIn("NOT Techseba Bridge", message)
            self.assertIn("another program", message)
            self.assertIn(str(port), message)
            self.assertIn(expected, message)
            self.assertNotIn("OTHER-PROGRAM-BODY", message)
            self.assertEqual(seen, ["/health"])

    def test_real_health_is_accepted(self):
        port, _ = serve_once(self, 200, json.dumps(
            {"name": "techseba-bridge", "version": "0.2.1",
             "paired": False, "pairing_open": True}).encode())
        client = client_mod.Client("127.0.0.1", port, timeout=5,
                                   proxy_disabled=True)
        health = client_mod.verified_health(client, "127.0.0.1", port)
        self.assertEqual(health["version"], "0.2.1")

    def test_pair_sends_no_code_to_another_program(self):
        port, seen = serve_once(self, 200, json.dumps(
            {"name": "some-other-agent", "version": "9"}).encode())
        with tempfile.TemporaryDirectory() as tmp:
            profiles = Path(tmp) / "profiles.json"
            env = {**os.environ, "TECHSEBA_BRIDGE_PROFILES": str(profiles)}
            for key in ("HTTPS_PROXY", "https_proxy", "TECHSEBA_BRIDGE_PROXY"):
                env.pop(key, None)
            result = subprocess.run(
                [sys.executable, str(CLIENT), "pair", "pc",
                 f"127.0.0.1:{port}", "ABCD-2345", "--no-proxy"],
                capture_output=True, text=True, env=env, timeout=20)
            self.assertEqual(result.returncode, 1)
            self.assertIn("NOT Techseba Bridge", result.stderr)
            self.assertNotIn("ABCD-2345", result.stdout + result.stderr)
            self.assertFalse(profiles.exists())   # nothing saved
        self.assertEqual(seen, ["/health"])       # /pair was never sent

    def test_health_command_uses_the_address_port(self):
        port, seen = serve_once(self, 200, json.dumps(
            {"name": "techseba-bridge", "version": "0.2.1",
             "paired": True, "pairing_open": False}).encode())
        env = {**os.environ}
        for key in ("HTTPS_PROXY", "https_proxy", "TECHSEBA_BRIDGE_PROXY"):
            env.pop(key, None)
        result = subprocess.run(
            [sys.executable, str(CLIENT), "health",
             f"http://127.0.0.1:{port}/", "--no-proxy"],
            capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"127.0.0.1:{port}", result.stdout)
        self.assertIn("Techseba Bridge 0.2.1", result.stdout)
        self.assertEqual(seen, ["/health"])


if __name__ == "__main__":
    unittest.main()
