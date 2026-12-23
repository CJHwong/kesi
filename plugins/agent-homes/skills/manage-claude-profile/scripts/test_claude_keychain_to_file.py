"""Check claude-keychain-to-file with fake `security` and `tmux` commands.

The fake Keychain is one file in a temp folder, so no test touches the real
Keychain, a real tmux server, or the real home folder.
"""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "claude-keychain-to-file"

FAKE_SECURITY = """#!/bin/sh
entry="$FAKE_ROOT/entry"
[ -e "$entry" ] || exit 44
case "$*" in
  "find-generic-password -s Claude Code-credentials") exit 0 ;;
  "find-generic-password -s Claude Code-credentials -w")
    [ -n "$INSIDE_TMUX" ] || exit 36
    [ -e "$FAKE_ROOT/locked" ] && exit 36
    cat "$entry"
    [ -e "$FAKE_ROOT/changes" ] && echo '{"claudeAiOauth":{"accessToken":"renewed"}}' >"$entry"
    exit 0 ;;
  "delete-generic-password -s Claude Code-credentials")
    [ -e "$FAKE_ROOT/no-delete" ] && exit 1
    rm "$entry" ;;
  *) echo "unexpected: $*" >&2; exit 1 ;;
esac
"""

FAKE_TMUX = """#!/bin/sh
echo "$@" >>"$FAKE_ROOT/tmux.log"
[ -e "$FAKE_ROOT/no-server" ] && exit 1
for last; do :; done
case "$*" in *new-session*) INSIDE_TMUX=1 sh -c "$last" ;; esac
"""


def login(token, hours):
    return json.dumps({"claudeAiOauth": {
        "accessToken": token,
        "refreshToken": f"refresh-{token}",
        "expiresAt": int((time.time() + hours * 3600) * 1000),
    }})


@unittest.skipUnless(shutil.which("jq"), "needs jq")
class MoveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.claude = self.root / "home with ' quote" / ".claude"
        self.scratch = self.root / "tmp"
        tools = self.root / "tools"
        for folder in (self.claude, self.scratch, tools):
            folder.mkdir(parents=True)
        for name, text in (("security", FAKE_SECURITY), ("tmux", FAKE_TMUX)):
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        self.entry = self.root / "entry"
        self.file = self.claude / ".credentials.json"
        self.environment = {
            "PATH": f"{tools}:{os.environ['PATH']}",
            "HOME": str(self.claude.parent),
            "TMPDIR": str(self.scratch),
            "FAKE_ROOT": str(self.root),
        }

    def flag(self, name):
        (self.root / name).touch()

    def run_script(self, *arguments):
        result = subprocess.run(
            ["sh", str(SCRIPT), *arguments],
            env=self.environment, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.stdout, "")
        self.assertNotIn("refresh-", result.stderr)
        self.assertEqual(list(self.scratch.iterdir()), [], "temp files stay behind")
        self.assertEqual(list(self.claude.glob(".credentials-move*")), [])
        return result.returncode, result.stderr

    def assert_stays(self, reason, file_text, *arguments):
        entry_text = self.entry.read_text()
        code, err = self.run_script(*arguments)
        self.assertEqual(code, 1, err)
        self.assertIn(reason, err)
        self.assertEqual(self.entry.read_text(), entry_text)
        self.assertEqual(self.file.read_text() if self.file.exists() else None, file_text)

    def test_no_entry_changes_nothing_and_says_nothing(self):
        self.file.write_text("ANY")
        self.assertEqual(self.run_script(), (0, ""))
        self.assertEqual(self.file.read_text(), "ANY")

    def test_newer_entry_moves_with_mode_600(self):
        self.file.write_text(login("old", 1))
        fresh = login("new", 5)
        self.entry.write_text(fresh)
        code, err = self.run_script()
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "claude-keychain-to-file: moved the login from the Keychain to the file.\n")
        self.assertEqual(self.file.read_text(), fresh)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertFalse(self.entry.exists())

    def test_missing_file_is_created(self):
        self.entry.write_text(login("new", 5))
        self.assertEqual(self.run_script()[0], 0)
        self.assertTrue(self.file.exists())
        self.assertFalse(self.entry.exists())

    def test_expired_entry_stays(self):
        self.entry.write_text(login("dead", -1))
        self.assert_stays("is expired", None)

    def test_older_entry_stays(self):
        newer = login("file", 6)
        self.file.write_text(newer)
        self.entry.write_text(login("older", 2))
        self.assert_stays("file is newer", newer)

    def test_invalid_entries_stay(self):
        for text in ("not-json", "{}", '{"claudeAiOauth":{"accessToken":"x","expiresAt":9999999999999}}'):
            with self.subTest(text=text):
                self.entry.write_text(text)
                self.assert_stays("not a valid login", None)

    def test_split_entry_stays(self):
        self.entry.write_text(login("new", 5))
        (self.claude / ".credentials.json.overflow-1").touch()
        self.assert_stays("split over several files", None)

    def test_locked_keychain_stays(self):
        self.entry.write_text(login("new", 5))
        self.flag("locked")
        self.assert_stays("cannot read the Keychain entry", None)

    def test_running_renewal_updates_the_file_but_keeps_the_entry(self):
        fresh = login("new", 5)
        self.entry.write_text(fresh)
        (self.claude / ".oauth_refresh.lock").touch()
        self.assert_stays("a renewal is running", fresh)

    def test_entry_that_changes_during_the_move_is_not_deleted(self):
        self.entry.write_text(login("new", 5))
        self.flag("changes")
        code, err = self.run_script()
        self.assertEqual(code, 1)
        self.assertIn("changed during the move", err)
        self.assertIn("renewed", self.entry.read_text())

    def test_failed_delete_is_reported(self):
        fresh = login("new", 5)
        self.entry.write_text(fresh)
        self.flag("no-delete")
        self.assert_stays("cannot be deleted", fresh)

    def test_no_tmux_server_stays(self):
        self.entry.write_text(login("new", 5))
        self.flag("no-server")
        self.assert_stays("no tmux server runs", None)
        self.assertNotIn("new-session", (self.root / "tmux.log").read_text())

    def test_socket_expands_the_home_folder_of_this_machine(self):
        self.entry.write_text(login("new", 5))
        self.assertEqual(self.run_script("--tmux-socket", "~/sockets/main")[0], 0)
        for line in (self.root / "tmux.log").read_text().splitlines():
            self.assertTrue(line.startswith(f"-S {self.claude.parent}/sockets/main "), line)

    def test_wrong_argument_exits_2(self):
        self.entry.write_text(login("new", 5))
        self.assertEqual(self.run_script("--bogus")[0], 2)
        self.assertTrue(self.entry.exists())


if __name__ == "__main__":
    unittest.main()
