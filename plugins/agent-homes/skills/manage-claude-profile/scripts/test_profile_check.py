#!/usr/bin/env python3
"""Tests for claude-profile-check and codex-profile-check.

Run:  python3 test_profile_check.py

The tests use temp folders and fake tokens. They never read the real Keychain:
every Keychain lookup is a fake.
"""

import base64
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE_SCRIPT = os.path.join(HERE, "claude-profile-check")
CODEX_SCRIPT = os.path.join(
    HERE, "..", "..", "manage-codex-profile", "scripts", "codex-profile-check"
)

HOUR = 3600
FAKE_REFRESH = "fake-refresh-token-aaaa"
OTHER_REFRESH = "fake-refresh-token-bbbb"


def load_script(path):
    name = os.path.basename(path).replace("-", "_")
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


claude = load_script(CLAUDE_SCRIPT)
codex = load_script(CODEX_SCRIPT)


def setUpModule():
    # Fixed zone, so local-time output is the same on every machine.
    os.environ["TZ"] = "UTC"
    time.tzset()


def fake_jwt(claims):
    def part(value):
        raw = json.dumps(value).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return ".".join([part({"alg": "none"}), part(claims), "sig"])


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle)


def write_claude_token(home, expires_at_ms, refresh_expires_ms=None):
    os.makedirs(home, exist_ok=True)
    oauth = {
        "accessToken": "fake-access-token",
        "refreshToken": FAKE_REFRESH,
        "expiresAt": expires_at_ms,
    }
    if refresh_expires_ms:
        oauth["refreshTokenExpiresAt"] = refresh_expires_ms
    write_json(os.path.join(home, "token.json"), {"claudeAiOauth": oauth})


def write_codex_auth(home, expires_at_s):
    os.makedirs(home, exist_ok=True)
    write_json(
        os.path.join(home, "auth.json"),
        {
            "auth_mode": "chatgpt",
            "tokens": {
                "access_token": fake_jwt({"exp": expires_at_s}),
                "refresh_token": "fake-codex-refresh",
                "id_token": "",
            },
        },
    )


def column_starts(widths):
    starts = [0]
    for width in widths:
        starts.append(starts[-1] + width + 1)
    return starts[:-1]

def cell(row, index):
    """The text of column `index`, located from the shared COLUMN_WIDTHS."""
    start = column_starts(claude.COLUMN_WIDTHS)[index]
    return row[start:start + claude.COLUMN_WIDTHS[index]].rstrip()



class RowAlignmentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 1_800_000_000  # 2027-01-15 08:00 UTC
        self.claude_home = os.path.join(self.tmp.name, ".claude-work")
        self.codex_home = os.path.join(self.tmp.name, ".codex-work")

    def claude_row(self, expires_at_s, refresh_expires_s=None):
        write_claude_token(
            self.claude_home,
            int(expires_at_s * 1000),
            int(refresh_expires_s * 1000) if refresh_expires_s else None,
        )
        report = claude.read_profile(
            self.claude_home, self.now * 1000, keychain_reader=lambda service: None
        )
        return claude.report_row(report, self.now)

    def codex_row(self, expires_at_s):
        write_codex_auth(self.codex_home, expires_at_s)
        codex.MARGIN_SECONDS = 24 * HOUR
        report = codex.read_home(self.codex_home, self.now)
        return codex.report_row(report, self.now)

    def test_both_rows_share_column_offsets(self):
        claude.MARGIN_SECONDS = HOUR
        rows = [
            self.claude_row(self.now + 4 * HOUR, self.now + 485 * HOUR),
            self.codex_row(self.now + 85 * HOUR),
        ]
        for offset in column_starts(claude.COLUMN_WIDTHS)[1:]:
            for row in rows:
                self.assertEqual(row[offset - 1], " ", row)
                self.assertNotEqual(row[offset], " ", row)
        self.assertEqual(claude.COLUMN_WIDTHS, codex.COLUMN_WIDTHS)

    def test_long_profile_name_keeps_alignment(self):
        name = ".claude-account-long"  # 20 characters, the full PROFILE width
        for module in (claude, codex):
            row = module.format_row(name, "ok", "01-15 12:07", "4h07m", "0123abcd4567", "")
            self.assertEqual(cell(row, 0), name)
            self.assertEqual(cell(row, 1), "ok")

    def test_row_cells(self):
        claude.MARGIN_SECONDS = HOUR
        row = self.claude_row(self.now + 4 * HOUR + 7 * 60, self.now + 485 * HOUR)
        self.assertEqual(cell(row, 0), ".claude-work")
        self.assertEqual(cell(row, 1), "ok")
        self.assertEqual(cell(row, 2), "01-15 12:07")
        self.assertEqual(cell(row, 3), "4h07m")
        self.assertTrue(row.endswith("source token.json, refresh-exp 02-04"), row)

    def test_codex_detail_is_auth_mode(self):
        row = self.codex_row(self.now + 85 * HOUR)
        self.assertEqual(cell(row, 1), "ok")
        self.assertEqual(cell(row, 3), "85h00m")
        self.assertTrue(row.endswith(" chatgpt"), row)

    def test_expired_rows_show_expired_in_left_column(self):
        claude.MARGIN_SECONDS = HOUR
        row = self.claude_row(self.now - HOUR)
        self.assertEqual(cell(row, 3), "expired")
        self.assertEqual(cell(row, 1), "expired")

    def test_hard_expired_status_fits_its_column(self):
        claude.MARGIN_SECONDS = HOUR
        row = self.claude_row(self.now + 4 * HOUR, self.now - HOUR)
        self.assertEqual(cell(row, 1), "hard-exp")
        self.assertEqual(row[column_starts(claude.COLUMN_WIDTHS)[2] - 1], " ")

    def test_seconds_and_milliseconds_give_the_same_cells(self):
        claude.MARGIN_SECONDS = 24 * HOUR
        expiry = self.now + 30 * HOUR + 5 * 60
        claude_row = self.claude_row(expiry)
        codex_row = self.codex_row(expiry)
        self.assertEqual([cell(claude_row, 2), cell(claude_row, 3)], [cell(codex_row, 2), cell(codex_row, 3)])
        self.assertEqual(cell(claude_row, 2), "01-16 14:05")
        self.assertEqual(cell(claude_row, 3), "30h05m")

    def test_json_report_keeps_its_keys(self):
        write_claude_token(self.claude_home, int((self.now + 4 * HOUR) * 1000))
        claude.MARGIN_SECONDS = HOUR
        report = claude.read_profile(
            self.claude_home, self.now * 1000, keychain_reader=lambda service: None
        )
        self.assertEqual(
            sorted(report),
            sorted(
                [
                    "name", "home", "status", "source", "renews", "access_exp",
                    "refresh_exp", "credential", "detail",
                ]
            ),
        )
        # Milliseconds stay milliseconds in JSON.
        self.assertEqual(report["access_exp"], int((self.now + 4 * HOUR) * 1000))


class KeychainSourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, ".claude-work")
        self.now_ms = 1_800_000_000 * 1000
        claude.MARGIN_SECONDS = HOUR
        write_claude_token(self.home, self.now_ms + 4 * HOUR * 1000)

    def read(self, lookup):
        return claude.read_profile(self.home, self.now_ms, keychain_reader=lookup)

    def test_same_refresh_token_reports_keychain(self):
        seen = []

        def lookup(service):
            seen.append(service)
            return {"claudeAiOauth": {"refreshToken": FAKE_REFRESH}}

        report = self.read(lookup)
        self.assertEqual(report["source"], "keychain")
        self.assertEqual(seen, [claude.keychain_service(self.home)])
        self.assertTrue(seen[0].startswith("Claude Code-credentials-"))

    def test_different_refresh_token_keeps_token_json(self):
        report = self.read(
            lambda service: {"claudeAiOauth": {"refreshToken": OTHER_REFRESH}}
        )
        self.assertEqual(report["source"], "token.json")

    def test_missing_entry_keeps_token_json(self):
        self.assertEqual(self.read(lambda service: None)["source"], "token.json")

    def test_keychain_match_does_not_change_status_or_renews(self):
        report = self.read(
            lambda service: {"claudeAiOauth": {"refreshToken": FAKE_REFRESH}}
        )
        self.assertEqual(report["status"], "ok")
        self.assertFalse(report["renews"])

    def test_no_token_is_printed(self):
        report = self.read(
            lambda service: {"claudeAiOauth": {"refreshToken": FAKE_REFRESH}}
        )
        text = claude.report_row(report, self.now_ms / 1000) + json.dumps(report)
        self.assertNotIn(FAKE_REFRESH, text)
        self.assertNotIn("fake-access-token", text)


class AskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.join(self.tmp.name, ".claude-work")
        # No real Keychain and no real default homes.
        for patcher in (
            mock.patch.object(claude, "read_keychain", lambda service: None),
            mock.patch.dict(os.environ, {"HOME": self.tmp.name}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_ask(self, tty, answer=None, extra=()):
        argv = ["claude-profile-check", "--ask", *extra, self.home]
        output = io.StringIO()
        asked = mock.Mock(return_value=answer)
        if answer is EOFError:
            asked = mock.Mock(side_effect=EOFError)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", argv))
            stack.enter_context(
                mock.patch.object(sys.stdin, "isatty", return_value=tty)
            )
            stack.enter_context(mock.patch("builtins.input", asked))
            stack.enter_context(contextlib.redirect_stdout(output))
            stack.enter_context(contextlib.redirect_stderr(output))
            code = claude.main()
        return code, output.getvalue(), asked

    def usable_credential(self):
        expiry = time.time() + 4 * HOUR
        write_claude_token(self.home, int(expiry * 1000))
        return expiry

    def test_non_interactive_prints_message_first_then_row_and_exits_11(self):
        self.usable_credential()
        code, text, asked = self.run_ask(tty=False)
        message = "Credential expires soon; not launching from a non-interactive shell."
        self.assertEqual(code, 11)
        asked.assert_not_called()
        self.assertIn(message, text)
        self.assertLess(text.index(message), text.index(".claude-work"))

    def test_yes_exits_0_and_prints_expiry_and_deadline(self):
        expiry = self.usable_credential()
        code, text, asked = self.run_ask(tty=True, answer="y")
        self.assertEqual(code, 0)
        asked.assert_called_once_with("Continue? [y/N] ")
        local = lambda epoch: time.strftime("%H:%M", time.localtime(epoch))
        line = (
            f"Credential expires at {local(expiry)}. "
            f"End this session by {local(expiry - 15 * 60)}, "
            "or a renewal here can log out the owner's copy."
        )
        self.assertIn(line, text)
        self.assertLess(text.index(".claude-work"), text.index(line))

    def test_yes_word_is_accepted_with_any_case(self):
        self.usable_credential()
        self.assertEqual(self.run_ask(tty=True, answer=" YES ")[0], 0)

    def test_no_empty_and_eof_exit_11(self):
        self.usable_credential()
        for answer in ("n", "", "maybe", EOFError):
            with self.subTest(answer=answer):
                self.assertEqual(self.run_ask(tty=True, answer=answer)[0], 11)

    def test_asks_even_when_far_from_expiry(self):
        write_claude_token(self.home, int((time.time() + 7 * HOUR) * 1000))
        code, text, asked = self.run_ask(tty=True, answer="y")
        self.assertEqual(code, 0)
        asked.assert_called_once()

    def test_quiet_still_prints_the_row_it_asks_about(self):
        self.usable_credential()
        code, text, asked = self.run_ask(tty=True, answer="y", extra=("--quiet",))
        self.assertIn(".claude-work", text)

    def test_expired_exits_11_without_prompt(self):
        write_claude_token(self.home, int((time.time() - HOUR) * 1000))
        code, text, asked = self.run_ask(tty=True, answer="y")
        self.assertEqual(code, 11)
        asked.assert_not_called()
        self.assertNotIn("Credential expires at", text)

    def test_missing_exits_11_without_prompt(self):
        os.makedirs(self.home)
        code, text, asked = self.run_ask(tty=True, answer="y")
        self.assertEqual(code, 11)
        asked.assert_not_called()

    def test_without_ask_exit_codes_are_unchanged(self):
        self.usable_credential()
        output = io.StringIO()
        argv = ["claude-profile-check", self.home]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
            self.assertEqual(claude.main(), 0)
        write_claude_token(self.home, int((time.time() + 600) * 1000))
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
            self.assertEqual(claude.main(), 10)
        with mock.patch.object(sys, "argv", argv + ["--gate"]), contextlib.redirect_stdout(output):
            self.assertEqual(claude.main(), 0)


if __name__ == "__main__":
    unittest.main()
