#!/usr/bin/env python3
"""Tests for the launch function that claude-profile-sync and codex-profile-sync emit.

Run:  python3 test_launch_function.py

Each test sources a sync script in bash and asks it for the function text. It
writes that text to a temp file and runs the function in zsh. Stub scripts stand
in for the check and for claude or codex, so nothing touches a real credential.
"""

import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.join(HERE, "..", "..")

CASES = {
    "claude": {
        "sync": os.path.join(HERE, "claude-profile-sync"),
        "function_name": "claude-work",
        "profile": ".claude-work",
        "env_var": "CLAUDE_CONFIG_DIR",
        "cli": "claude",
    },
    "codex": {
        "sync": os.path.join(SKILLS, "manage-codex-profile", "scripts", "codex-profile-sync"),
        "function_name": "codex-work",
        "profile": ".codex-work",
        "env_var": "CODEX_HOME",
        "cli": "codex",
    },
}

# The stub check logs its arguments and exits with the code in STUB_CHECK_EXIT.
CHECK_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_LOG_DIR/check.log"
exit "${STUB_CHECK_EXIT:-0}"
"""

# The stub CLI logs the profile variable and its arguments, one line per call.
CLI_STUB = """#!/bin/sh
printf 'env=%s args=%s\\n' "${PROFILE_VAR}" "$*" >> "$STUB_LOG_DIR/cli.log"
"""


class LaunchFunctionTest(unittest.TestCase):
    case = None

    def setUp(self):
        if shutil.which("zsh") is None:
            self.skipTest("zsh is not installed")
        self.root = tempfile.mkdtemp(prefix="launch-function-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        # The space in the folder name checks the quoting of the check path.
        self.bin_dir = os.path.join(self.root, "stub bin")
        os.makedirs(self.bin_dir)
        self.profile = os.path.join(self.root, self.case["profile"])
        os.makedirs(self.profile)
        self.check_path = os.path.join(self.bin_dir, "profile-check")
        self.write_stub(self.check_path, CHECK_STUB)
        cli_stub = CLI_STUB.replace("${PROFILE_VAR}", "${%s}" % self.case["env_var"])
        self.write_stub(os.path.join(self.bin_dir, self.case["cli"]), cli_stub)
        self.snippet_path = os.path.join(self.root, "snippet.zsh")
        with open(self.snippet_path, "w", encoding="utf-8") as handle:
            handle.write(self.build_snippet() + "\n")

    @staticmethod
    def write_stub(path, text):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(path, 0o755)

    def build_snippet(self):
        script = (
            'source "$1"; '
            'build_launch_function "$2" "$(printf %q "$3")" "$(printf %q "$4")"'
        )
        result = subprocess.run(
            ["bash", "-c", script, "bash", self.case["sync"], self.case["function_name"],
             self.check_path, self.profile],
            capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def run_function(self, *args, check_exit=0):
        env = {
            "PATH": self.bin_dir + os.pathsep + "/usr/bin:/bin",
            "HOME": self.root,
            "STUB_LOG_DIR": self.root,
            "STUB_CHECK_EXIT": str(check_exit),
        }
        script = 'source "$1"; shift; %s "$@"' % self.case["function_name"]
        result = subprocess.run(
            ["zsh", "-f", "-c", script, "zsh", self.snippet_path, *args],
            capture_output=True, text=True, env=env, timeout=30, check=False,
        )
        return result

    def read_log(self, name):
        path = os.path.join(self.root, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return handle.read().splitlines()

    def test_snippet_has_one_function_with_yes_comment(self):
        with open(self.snippet_path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.startswith(self.case["function_name"] + "() {\n"))
        self.assertTrue(text.rstrip().endswith("}"))
        self.assertIn("# --yes: no prompt, but an expired credential still stops the launch.", text)

    def test_default_launch_asks(self):
        result = self.run_function()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_log("check.log"), ["--quiet --ask " + self.profile])
        self.assertEqual(
            self.read_log("cli.log"), ["env=%s args=" % self.profile]
        )

    def test_yes_uses_gate_and_is_not_forwarded(self):
        result = self.run_function("--yes", "--resume", "abc")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_log("check.log"), ["--quiet --gate " + self.profile])
        self.assertEqual(
            self.read_log("cli.log"), ["env=%s args=--resume abc" % self.profile]
        )

    def test_other_arguments_are_forwarded(self):
        result = self.run_function("--resume", "two words")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_log("check.log"), ["--quiet --ask " + self.profile])
        self.assertEqual(
            self.read_log("cli.log"), ["env=%s args=--resume two words" % self.profile]
        )

    def test_yes_after_another_argument_is_forwarded(self):
        # Only a leading --yes belongs to the function. A later one is the CLI's.
        result = self.run_function("--resume", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_log("check.log"), ["--quiet --ask " + self.profile])
        self.assertEqual(
            self.read_log("cli.log"), ["env=%s args=--resume --yes" % self.profile]
        )

    def test_stop_early_adds_the_deadline_to_the_launch(self):
        script = 'source "$1"; build_launch_function "$2" /check /profile true'
        result = subprocess.run(
            ["bash", "-c", script, "bash", self.case["sync"], self.case["function_name"]],
            capture_output=True, text=True, timeout=30, check=True,
        )
        self.assertIn("  local expiry=$(/check --expiry /profile)\n", result.stdout)
        launch = '%s=/profile _run_until_deadline "$expiry" %s "$@"\n}'
        self.assertTrue(
            result.stdout.endswith(launch % (self.case["env_var"], self.case["cli"]))
        )

    def test_failing_check_stops_the_launch(self):
        result = self.run_function(check_exit=11)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.read_log("check.log"), ["--quiet --ask " + self.profile])
        self.assertEqual(self.read_log("cli.log"), [])

    def test_failing_check_stops_the_launch_with_yes(self):
        result = self.run_function("--yes", check_exit=11)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.read_log("check.log"), ["--quiet --gate " + self.profile])
        self.assertEqual(self.read_log("cli.log"), [])


class ClaudeLaunchFunctionTest(LaunchFunctionTest):
    case = CASES["claude"]


class CodexLaunchFunctionTest(LaunchFunctionTest):
    case = CASES["codex"]


# The base class has no case, so unittest must not run it on its own.
del LaunchFunctionTest

if __name__ == "__main__":
    unittest.main()
