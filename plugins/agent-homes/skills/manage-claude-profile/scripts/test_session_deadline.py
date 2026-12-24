#!/usr/bin/env python3
"""Tests for the automatic stop before a borrowed credential expires.

Run:  python3 test_session_deadline.py

A fake tool stands in for claude and codex. Like Codex, it uses raw mode and the
alternate screen, and it dies on SIGTERM without a cleanup.
"""

import base64
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER = os.path.join(HERE, "run-until-deadline")
HELPER = os.path.join(HERE, "session-deadline.zsh")
CODEX_SCRIPTS = os.path.join(HERE, "..", "..", "manage-codex-profile", "scripts")
BUFFER_SECONDS = 8 * 60

FAKE_TOOL = """#!/usr/bin/env python3
import os, signal, sys, tty
def enter():
    tty.setraw(0)
    os.write(1, b"\\x1b[?1049h\\x1b[?1000h\\x1b[?2004hTOOL-READY")
cooked = __import__("termios").tcgetattr(0)
enter()
while True:
    if os.read(0, 1) == b"\\x1a":
        os.write(1, b"\\x1b[?1000l\\x1b[?1049l")
        __import__("termios").tcsetattr(0, 0, cooked)
        os.kill(0, signal.SIGTSTP)
        enter()
"""


class LauncherTest(unittest.TestCase):
    def launch(self, deadline, *command):
        return subprocess.run(
            [LAUNCHER, str(int(deadline)), *command],
            capture_output=True, text=True, timeout=20, check=False,
        )

    def test_exit_code_and_output_pass_through(self):
        result = self.launch(time.time() + 60, "sh", "-c", "echo out; exit 7")
        self.assertEqual((result.returncode, result.stdout), (7, "out\n"))

    def test_tool_gets_sigterm_at_the_deadline(self):
        started = time.time()
        result = self.launch(started + 2, "sleep", "15")
        self.assertEqual(result.returncode, -signal.SIGTERM)
        self.assertLess(time.time() - started, 6)

    def test_tool_keeps_the_process_id(self):
        process = subprocess.Popen(
            [LAUNCHER, str(int(time.time()) + 60), "sh", "-c", "echo $$"],
            stdout=subprocess.PIPE, text=True,
        )
        self.assertEqual(int(process.communicate(timeout=20)[0]), process.pid)

    def test_missing_tool_exits_127(self):
        self.assertEqual(self.launch(time.time() + 60, "no-such-tool").returncode, 127)

    def test_bad_deadline_is_refused(self):
        result = subprocess.run([LAUNCHER, "soon", "true"], capture_output=True, check=False)
        self.assertEqual(result.returncode, 1)


class ZshCase(unittest.TestCase):
    def setUp(self):
        if shutil.which("zsh") is None:
            self.skipTest("zsh is not installed")
        self.root = tempfile.mkdtemp(prefix="session-deadline-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        shutil.copy(LAUNCHER, self.root)
        self.tool = os.path.join(self.root, "fake-tool")
        with open(self.tool, "w", encoding="utf-8") as handle:
            handle.write(FAKE_TOOL)
        os.chmod(self.tool, 0o755)
        self.env = dict(os.environ, XDG_BIN_HOME=self.root, TERM="xterm")


class HelperTest(ZshCase):
    def run_helper(self, expiry, command):
        return subprocess.run(
            ["zsh", "-f", "-c", 'source "$1"; _run_until_deadline "$2" ' + command,
             "zsh", HELPER, str(expiry)],
            capture_output=True, text=True, env=self.env, timeout=20, check=False,
        )

    def test_exit_code_passes_through(self):
        self.assertEqual(self.run_helper(int(time.time()) + 9000, "sh -c 'exit 7'").returncode, 7)

    def test_refuses_inside_the_buffer(self):
        result = self.run_helper(int(time.time()) + BUFFER_SECONDS - 5, "echo started")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("Not launching", result.stderr)

    def test_launches_just_outside_the_buffer(self):
        result = self.run_helper(int(time.time()) + BUFFER_SECONDS + 60, "echo started")
        self.assertEqual((result.returncode, result.stdout), (0, "started\n"))

    def test_unknown_expiry_warns_and_launches(self):
        result = self.run_helper("", "echo started")
        self.assertEqual((result.returncode, result.stdout), (0, "started\n"))
        self.assertIn("no automatic stop", result.stderr)

    def test_function_wrapper_receives_the_launcher(self):
        script = (
            'source "$1"; wrapped() { command ${deadline_launcher[@]} sh -c "echo ran"; }; '
            'wrapped; _run_until_deadline "$2" wrapped'
        )
        result = subprocess.run(
            ["zsh", "-f", "-c", script, "zsh", HELPER, str(int(time.time()) + 9000)],
            capture_output=True, text=True, env=self.env, timeout=20, check=False,
        )
        # The first call has no launcher: a plain launch must still work.
        self.assertEqual(result.stdout, "ran\nran\n", result.stderr)


class TerminalTest(ZshCase):
    """Drive an interactive zsh, because only a terminal has job control."""

    def setUp(self):
        super().setUp()
        self.log = b""
        self.pid, self.terminal = pty.fork()
        if self.pid == 0:
            os.execvpe("zsh", ["zsh", "-f", "-i"], self.env)
        self.addCleanup(self.close_shell)

    def close_shell(self):
        os.close(self.terminal)
        try:
            os.kill(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(self.pid, 0)

    def wait_for(self, marker, seconds=12):
        seen = b""
        end = time.time() + seconds
        while marker not in seen:
            if time.time() > end:
                self.fail(f"no {marker!r} in {seen[-300:]!r}")
            if select.select([self.terminal], [], [], 0.2)[0]:
                chunk = os.read(self.terminal, 65536)
                seen += chunk
                self.log += chunk
        return seen

    def send(self, text):
        os.write(self.terminal, text.encode())

    def settings(self, name):
        path = os.path.join(self.root, name)
        self.send(f"stty -a > {path}; print SAVED-$((40+2))\n")
        self.wait_for(b"SAVED-42")
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def start_tool(self, seconds):
        self.send(f"source {HELPER}; print LOADED-$((40+2))\n")
        self.wait_for(b"LOADED-42")
        before = self.settings("before")
        expiry = int(time.time()) + BUFFER_SECONDS + seconds
        self.send(f"_run_until_deadline {expiry} {self.tool}\n")
        self.wait_for(b"TOOL-READY")
        return before

    def assert_clean(self, before):
        self.assertEqual(self.settings("after"), before)
        modes = dict(re.findall(rb"\x1b\[\?(1049|1000)([hl])", self.log))
        self.assertEqual(modes, {b"1049": b"l", b"1000": b"l"})

    def test_stop_restores_the_terminal_and_says_why(self):
        before = self.start_tool(3)
        self.wait_for(b"stopped at the")
        self.assert_clean(before)

    def test_stop_after_suspend_and_resume(self):
        before = self.start_tool(5)
        self.send("\x1a")
        self.wait_for(b"suspended")
        self.send("fg\n")
        self.wait_for(b"TOOL-READY")
        self.wait_for(b"terminated")
        self.assert_clean(before)

    def test_stop_while_suspended(self):
        before = self.start_tool(3)
        self.send("\x1a")
        self.wait_for(b"suspended")
        time.sleep(4)
        self.send("fg\n")
        self.wait_for(b"terminated")
        self.assert_clean(before)


class ExpiryFlagTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="expiry-flag-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def expiry(self, check, name, content):
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as handle:
            json.dump(content, handle)
        result = subprocess.run(
            [sys.executable, check, "--expiry", self.root],
            capture_output=True, text=True, timeout=20, check=True,
            env=dict(os.environ, HOME=self.root),
        )
        return result.stdout

    def test_claude_milliseconds_print_as_seconds(self):
        token = {"claudeAiOauth": {"accessToken": "fake", "expiresAt": 1900000000123}}
        check = os.path.join(HERE, "claude-profile-check")
        self.assertEqual(self.expiry(check, "token.json", token), "1900000000\n")

    def test_claude_unknown_expiry_prints_nothing(self):
        check = os.path.join(HERE, "claude-profile-check")
        token = {"claudeAiOauth": {"accessToken": "fake"}}
        self.assertEqual(self.expiry(check, "token.json", token), "")

    def test_codex_expiry_prints_seconds(self):
        claims = base64.urlsafe_b64encode(json.dumps({"exp": 1900000000}).encode()).decode()
        auth = {"tokens": {"access_token": f"x.{claims}.x"}}
        check = os.path.join(CODEX_SCRIPTS, "codex-profile-check")
        self.assertEqual(self.expiry(check, "auth.json", auth), "1900000000\n")


if __name__ == "__main__":
    unittest.main()
