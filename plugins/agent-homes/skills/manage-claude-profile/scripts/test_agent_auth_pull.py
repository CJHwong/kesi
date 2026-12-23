"""Check agent-auth-pull against a fake ssh and a temp home folder.

The fake ssh is a shell stub. It cats fixture files from a temp folder, so no
test touches the network, the real home folder, or the Keychain.
"""

import base64
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = SCRIPT_DIR / "agent-auth-pull"
LOADER = importlib.machinery.SourceFileLoader("agent_auth_pull", str(SCRIPT_PATH))
SPEC = importlib.util.spec_from_loader("agent_auth_pull", LOADER)
PULL = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(PULL)

CODEX_CHECK = SCRIPT_DIR.parent.parent / "manage-codex-profile" / "scripts" / "codex-profile-check"

FAKE_SSH = """#!/bin/sh
# First argument: the fixture folder. The rest: the arguments ssh would get.
fixtures="$1"
shift
echo "$@" >> "$fixtures/ssh-args.log"
for remote_command; do :; done
if [ -e "$fixtures/ssh-fail" ]; then
  echo "ssh: connect to host fake-host port 22: Connection refused" >&2
  exit 255
fi
case "$remote_command" in
  "cat ~/.codex/auth.json") cat "$fixtures/codex.json" ;;
  "cat ~/.claude/.credentials.json") cat "$fixtures/claude.json" ;;
  *"agent-auth-pull.XXXXXX"*)
    # Run the remote command as the host would, but with a stand-in script.
    grep -q "^move_entry()" || { echo "the script did not arrive" >&2; exit 1; }
    echo move >> "$fixtures/order.log"
    cat "$fixtures/move-stub" | sh -c "$remote_command" ;;
  *) echo "unexpected command: $remote_command" >&2; exit 1 ;;
esac
"""

FAKE_REFRESH = """#!/bin/sh
echo "$@" >> "$0.calls"
echo "refresh-stub-output-that-must-stay-hidden"
echo "refresh-stub-error-that-must-stay-hidden" >&2
[ -e "$0.fail" ] && exit 3
exit 0
"""

ACCESS_TOKEN_MARK = "fake-access-token-aaaa"
REFRESH_TOKEN_MARK = "fake-refresh-token-bbbb"


def fake_jwt(expiry_seconds):
    def encode(part):
        raw = json.dumps(part).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{encode({'alg': 'none'})}.{encode({'exp': expiry_seconds})}.sig"


def codex_credential(expiry_seconds, refresh_token=REFRESH_TOKEN_MARK):
    return json.dumps(
        {
            "auth_mode": "chatgpt",
            "tokens": {
                "access_token": fake_jwt(expiry_seconds),
                "refresh_token": refresh_token,
            },
        }
    )


def claude_credential(expiry_ms, access_token=ACCESS_TOKEN_MARK):
    return json.dumps(
        {
            "claudeAiOauth": {
                "accessToken": access_token,
                "refreshToken": REFRESH_TOKEN_MARK,
                "expiresAt": int(expiry_ms),
                "refreshTokenExpiresAt": int(expiry_ms) + 20 * 86400 * 1000,
            }
        }
    )


def write_executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


class PullTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home = root / "home"
        self.fixtures = root / "fixtures"
        self.tools = root / "tools"
        for folder in (self.home, self.fixtures, self.tools):
            folder.mkdir()
        write_executable(self.tools / "ssh", FAKE_SSH)
        self.refresh_stub = self.tools / "claude-profile-refresh"
        write_executable(self.refresh_stub, FAKE_REFRESH)
        self.settings = PULL.Settings(
            home=str(self.home),
            ssh_command=[str(self.tools / "ssh"), str(self.fixtures)],
            script_dir=str(SCRIPT_DIR),
            overrides={
                "claude-profile-refresh": str(self.refresh_stub),
                "codex-profile-check": str(CODEX_CHECK),
            },
        )
        # The real check scripts scan ~ for other profiles. Point ~ at the temp home.
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_profile(self, kind, name, old_content="OLD-CONTENT"):
        folder = self.home / f".{kind}-{name}"
        folder.mkdir()
        target = folder / ("auth.json" if kind == "codex" else "token.json")
        target.write_text(old_content)
        target.chmod(0o644)
        return folder, target

    def offer(self, kind, text):
        name = "codex.json" if kind == "codex" else "claude.json"
        (self.fixtures / name).write_text(text)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = PULL.main(list(argv), settings=self.settings)
        return code, out.getvalue(), err.getvalue()

    def refresh_calls(self):
        calls = Path(str(self.refresh_stub) + ".calls")
        return calls.read_text().splitlines() if calls.exists() else []


class CodexPullTest(PullTestCase):
    def test_success_writes_file_with_mode_600_and_prints_row(self):
        folder, target = self.make_profile("codex", "work")
        fresh = codex_credential(time.time() + 85 * 3600)
        self.offer("codex", fresh)

        code, out, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 0, err)
        self.assertEqual(target.read_text(), fresh)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("PROFILE"))
        self.assertTrue(lines[1].startswith(".codex-work"))
        self.assertIn(" ok ", lines[1])
        self.assertTrue(lines[1].rstrip().endswith(hashlib.sha256(REFRESH_TOKEN_MARK.encode()).hexdigest()[:12]))
        self.assertEqual(self.refresh_calls(), [])

    def test_profile_defaults_to_host(self):
        _, target = self.make_profile("codex", "laptop")
        self.offer("codex", codex_credential(time.time() + 3600))

        code, _, err = self.run_main("laptop")

        self.assertEqual(code, 0, err)
        self.assertNotEqual(target.read_text(), "OLD-CONTENT")

    def test_ssh_gets_timeout_and_no_tty_options(self):
        self.make_profile("codex", "work")
        self.offer("codex", codex_credential(time.time() + 3600))

        self.run_main("work-mac", "work")

        logged = (self.fixtures / "ssh-args.log").read_text().strip()
        self.assertEqual(
            logged,
            "-o ConnectTimeout=10 -o RequestTTY=no work-mac cat ~/.codex/auth.json",
        )

    def test_missing_refresh_token_keeps_old_file(self):
        _, target = self.make_profile("codex", "work")
        for text in (
            json.dumps({"tokens": {"access_token": "x"}}),
            json.dumps({"tokens": {"refresh_token": ""}}),
            json.dumps({"tokens": "not-an-object"}),
            json.dumps(["list"]),
        ):
            with self.subTest(text=text):
                self.offer("codex", text)
                code, _, err = self.run_main("work-mac", "work")
                self.assertEqual(code, 1)
                self.assertEqual(target.read_text(), "OLD-CONTENT")
                self.assertIn("cannot fetch ~/.codex/auth.json from work-mac", err)

    def test_invalid_json_keeps_old_file(self):
        _, target = self.make_profile("codex", "work")
        for text in ("", "{not json", '{"tokens": {"refresh_to'):
            with self.subTest(text=text):
                self.offer("codex", text)
                code, out, err = self.run_main("work-mac", "work")
                self.assertEqual(code, 1)
                self.assertEqual(target.read_text(), "OLD-CONTENT")
                self.assertEqual(out, "")

    def test_ssh_failure_keeps_old_file_and_leaves_no_temp_files(self):
        folder, target = self.make_profile("codex", "work")
        (self.fixtures / "ssh-fail").write_text("")

        code, out, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 1)
        self.assertEqual(target.read_text(), "OLD-CONTENT")
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["auth.json"])
        self.assertEqual(out, "")
        lines = err.splitlines()
        self.assertEqual(
            lines[0],
            "agent-auth-pull: cannot fetch ~/.codex/auth.json from work-mac. "
            "Kept ~/.codex-work/auth.json.",
        )
        self.assertEqual(lines[1], "ssh: connect to host fake-host port 22: Connection refused")

    def test_replace_failure_removes_temp_file_and_keeps_old_file(self):
        folder, target = self.make_profile("codex", "work")
        self.offer("codex", codex_credential(time.time() + 3600))

        with mock.patch.object(PULL.os, "replace", side_effect=OSError(28, "No space left")):
            code, _, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 1)
        self.assertEqual(target.read_text(), "OLD-CONTENT")
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["auth.json"])
        self.assertIn("No space left", err)

    def test_symlinked_target_writes_the_real_file(self):
        folder, target = self.make_profile("codex", "work")
        real_folder = self.home.parent / "real"
        real_folder.mkdir()
        real_file = real_folder / "auth-real.json"
        real_file.write_text("OLD-REAL")
        target.unlink()
        target.symlink_to(real_file)
        fresh = codex_credential(time.time() + 3600)
        self.offer("codex", fresh)

        code, _, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 0, err)
        self.assertTrue(target.is_symlink())
        self.assertEqual(os.path.realpath(target), str(real_file))
        self.assertEqual(real_file.read_text(), fresh)
        self.assertEqual(stat.S_IMODE(real_file.stat().st_mode), 0o600)
        self.assertEqual(sorted(path.name for path in real_folder.iterdir()), ["auth-real.json"])


class ClaudePullTest(PullTestCase):
    def test_success_writes_token_and_installs_keychain(self):
        folder, target = self.make_profile("claude", "work")
        fresh = claude_credential((time.time() + 4 * 3600) * 1000)
        self.offer("claude", fresh)

        code, out, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 0, err)
        self.assertEqual(target.read_text(), fresh)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        self.assertEqual(
            self.refresh_calls(), [f"{folder} --install-keychain --force-install"]
        )
        self.assertNotIn("refresh-stub", out + err)
        self.assertIn(".claude-work", out)
        self.assertIn(" ok ", out)

    def test_missing_access_token_keeps_old_file_and_skips_keychain(self):
        _, target = self.make_profile("claude", "work")
        for text in (
            json.dumps({"claudeAiOauth": {"refreshToken": "x"}}),
            json.dumps({"claudeAiOauth": {"accessToken": ""}}),
            json.dumps({"accessToken": "top-level-is-not-enough"}),
            "{broken",
        ):
            with self.subTest(text=text):
                self.offer("claude", text)
                code, _, err = self.run_main("work-mac", "work")
                self.assertEqual(code, 1)
                self.assertEqual(target.read_text(), "OLD-CONTENT")
                self.assertIn("cannot fetch ~/.claude/.credentials.json from work-mac", err)
        self.assertEqual(self.refresh_calls(), [])

    def test_keychain_install_failure_exits_1_but_keeps_new_token_and_table(self):
        _, target = self.make_profile("claude", "work")
        Path(str(self.refresh_stub) + ".fail").write_text("")
        fresh = claude_credential((time.time() + 4 * 3600) * 1000)
        self.offer("claude", fresh)

        code, out, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 1)
        self.assertEqual(target.read_text(), fresh)
        self.assertIn(".claude-work", out)
        self.assertIn("claude-profile-refresh failed", err)
        self.assertNotIn("refresh-stub", out + err)


class KeychainMoveTest(PullTestCase):
    def setUp(self):
        super().setUp()
        self.fresh = claude_credential((time.time() + 4 * 3600) * 1000)

    def stub_move(self, code, message, writes=None):
        lines = [f'printf "%s\\n" "$@" > "{self.fixtures}/move-args"']
        if writes is not None:
            (self.fixtures / "moved.json").write_text(writes)
            lines.append(f'cp "{self.fixtures}/moved.json" "{self.fixtures}/claude.json"')
        lines += [f'echo "{message}" >&2', f"exit {code}"]
        (self.fixtures / "move-stub").write_text("\n".join(lines) + "\n")

    def test_off_by_default(self):
        self.make_profile("claude", "work")
        self.offer("claude", self.fresh)
        self.assertEqual(self.run_main("work-mac", "work")[0], 0)
        self.assertFalse((self.fixtures / "order.log").exists())

    def test_move_runs_before_the_fetch(self):
        _, target = self.make_profile("claude", "work")
        self.stub_move(0, "claude-keychain-to-file: moved.", writes=self.fresh)

        code, _, err = self.run_main("work-mac", "work", "--move-from-keychain")

        self.assertEqual(code, 0, err)
        self.assertEqual(target.read_text(), self.fresh)
        self.assertEqual(err, "work-mac: claude-keychain-to-file: moved.\n")

    def test_socket_reaches_the_host_unchanged(self):
        self.make_profile("claude", "work")
        self.offer("claude", self.fresh)
        self.stub_move(0, "")
        socket = "~/odd 'name'; touch $HOME/owned"

        code, _, err = self.run_main(
            "work-mac", "work", "--move-from-keychain", "--tmux-socket", socket)

        self.assertEqual(code, 0, err)
        self.assertEqual(
            (self.fixtures / "move-args").read_text(), f"--tmux-socket\n{socket}\n")
        self.assertFalse((self.home / "owned").exists())

    def test_failed_move_still_fetches_but_exits_1(self):
        _, target = self.make_profile("claude", "work")
        self.offer("claude", self.fresh)
        self.stub_move(1, "claude-keychain-to-file: no tmux server runs.")

        code, _, err = self.run_main("work-mac", "work", "--move-from-keychain")

        self.assertEqual(code, 1)
        self.assertEqual(target.read_text(), self.fresh)
        self.assertIn("no tmux server runs", err)

    def test_needs_a_claude_profile(self):
        self.make_profile("codex", "work")
        code, _, err = self.run_main("work-mac", "work", "--move-from-keychain")
        self.assertEqual(code, 1)
        self.assertIn("needs ~/.claude-work", err)
        self.assertFalse((self.fixtures / "ssh-args.log").exists())

    def test_socket_alone_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            PULL.parse_arguments(["work-mac", "--tmux-socket", "x"])
        self.assertEqual(raised.exception.code, 2)


class MixedProfileTest(PullTestCase):
    def test_one_failure_does_not_stop_the_other_profile(self):
        _, codex_target = self.make_profile("codex", "work")
        _, claude_target = self.make_profile("claude", "work")
        self.offer("codex", "{broken")
        fresh = claude_credential((time.time() + 3600) * 1000)
        self.offer("claude", fresh)

        code, out, err = self.run_main("work-mac", "work")

        self.assertEqual(code, 1)
        self.assertEqual(codex_target.read_text(), "OLD-CONTENT")
        self.assertEqual(claude_target.read_text(), fresh)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn("cannot fetch ~/.codex/auth.json", err)

    def test_no_profile_folder_is_an_error(self):
        code, out, err = self.run_main("work-mac", "ghost")

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no profile folder ~/.codex-ghost or ~/.claude-ghost", err)

    def test_no_argument_prints_usage_and_exits_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            PULL.main([], settings=self.settings)

        self.assertEqual(caught.exception.code, 2)
        self.assertIn("usage: agent-auth-pull <host> [profile]", err.getvalue())

    def test_token_never_reaches_output(self):
        self.make_profile("codex", "work")
        self.make_profile("claude", "work")
        self.offer("codex", codex_credential(time.time() + 3600))
        self.offer("claude", claude_credential((time.time() + 3600) * 1000))

        _, out, err = self.run_main("work-mac", "work")

        for secret in (ACCESS_TOKEN_MARK, REFRESH_TOKEN_MARK):
            self.assertNotIn(secret, out + err)


class TableTest(unittest.TestCase):
    NOW = 1_800_000_000  # a fixed instant, as epoch seconds

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"TZ": "UTC"})
        patcher.start()
        time.tzset()
        self.addCleanup(time.tzset)
        self.addCleanup(patcher.stop)

    def test_columns_align_across_rows(self):
        rows = [
            {"profile": ".codex-work", "status": "ok", "credential": "0123abcd4567",
             "expiry_epoch": self.NOW + 85 * 3600 + 5 * 60},
            {"profile": ".claude-laptop-long", "status": "hard-expired",
             "credential": "89abcdef0123", "expiry_epoch": self.NOW - 60},
            {"profile": ".claude-x", "status": "unknown", "credential": "-",
             "expiry_epoch": None},
        ]

        lines = PULL.format_table(rows, self.NOW).splitlines()

        self.assertEqual(len(lines), 4)
        credential_column = lines[0].index("CREDENTIAL")
        self.assertEqual(lines[1][credential_column:], "0123abcd4567")
        self.assertEqual(lines[2][credential_column:], "89abcdef0123")
        self.assertEqual(lines[3][credential_column:], "-")
        for name in ("EXPIRES", "LEFT"):
            column = lines[0].index(name)
            for line in lines[1:]:
                self.assertEqual(line[column - 1], " ")
                self.assertNotEqual(line[column], " ")

    def test_default_widths_are_20_9_12_8(self):
        rows = [{"profile": ".codex-work", "status": "ok", "credential": "abc",
                 "expiry_epoch": self.NOW + 3600}]

        header, row = PULL.format_table(rows, self.NOW).splitlines()

        self.assertEqual(header.index("STATUS"), 21)
        self.assertEqual(header.index("EXPIRES"), 21 + 10)
        self.assertEqual(header.index("LEFT"), 21 + 10 + 13)
        self.assertEqual(header.index("CREDENTIAL"), 21 + 10 + 13 + 9)
        self.assertEqual(row.index("abc"), header.index("CREDENTIAL"))

    def test_expires_is_local_month_day_hour_minute_and_left_is_hours_minutes(self):
        rows = [{"profile": ".codex-work", "status": "ok", "credential": "abc",
                 "expiry_epoch": self.NOW + 5 * 3600 + 30 * 60}]

        row = PULL.format_table(rows, self.NOW).splitlines()[1]

        expected = time.strftime("%m-%d %H:%M", time.gmtime(self.NOW + 5 * 3600 + 1800))
        self.assertIn(expected, row)
        self.assertIn("5h30m", row)

    def test_past_expiry_reads_expired(self):
        rows = [{"profile": ".codex-work", "status": "expired", "credential": "abc",
                 "expiry_epoch": self.NOW - 1}]

        self.assertIn("expired ", PULL.format_table(rows, self.NOW).splitlines()[1])


class UnitScaleTest(PullTestCase):
    """Codex reports seconds, Claude reports milliseconds."""

    def test_both_kinds_give_the_same_instant_for_the_same_expiry(self):
        expiry = int(time.time()) + 30 * 3600
        codex_dir, _ = self.make_profile("codex", "work")
        claude_dir, _ = self.make_profile("claude", "work")
        (codex_dir / "auth.json").write_text(codex_credential(expiry))
        (claude_dir / "token.json").write_text(claude_credential(expiry * 1000))
        codex_kind, claude_kind = PULL.KINDS

        codex_row = PULL.check_profile(self.settings, codex_kind, str(codex_dir))
        claude_row = PULL.check_profile(self.settings, claude_kind, str(claude_dir))

        self.assertEqual(codex_row["expiry_epoch"], expiry)
        self.assertEqual(claude_row["expiry_epoch"], expiry)
        self.assertEqual(codex_row["status"], "ok")
        self.assertEqual(claude_row["status"], "ok")



class ArgumentValidationTests(unittest.TestCase):
    def test_rejects_host_that_looks_like_an_ssh_option(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            PULL.parse_arguments(["--", "-oProxyCommand=touch /tmp/owned"])
        self.assertEqual(raised.exception.code, 2)

    def test_rejects_profile_with_a_path(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            PULL.parse_arguments(["work-mac", "../outside"])

    def test_accepts_user_at_host(self):
        self.assertEqual(PULL.parse_arguments(["alice@work-mac", "work"]).host, "alice@work-mac")

if __name__ == "__main__":
    unittest.main()
