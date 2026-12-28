import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from profile_sync import ABSENT, NEEDS_ANSWER, decide, sync  # noqa: E402

SNAPSHOT = """\
# Shared Codex settings.
model = "gpt"
model_reasoning_effort = "medium"

[tui]
status_line = ["model", "git-branch"]
status_line_use_colors = true
theme = "moss-dark"

[features]
hooks = true
"""


class Decide(unittest.TestCase):
    def test_one_side_changed(self):
        self.assertEqual(decide("a", "b", "a"), "live")
        self.assertEqual(decide("a", "a", "b"), "kesi")

    def test_both_changed_to_the_same_value(self):
        self.assertEqual(decide("a", "b", "b"), "same")

    def test_both_changed_differently(self):
        self.assertEqual(decide("a", "b", "c"), "conflict")

    def test_no_record_and_one_side_absent(self):
        self.assertEqual(decide(ABSENT, ABSENT, "k"), "kesi")
        self.assertEqual(decide(ABSENT, "l", ABSENT), "live")

    def test_no_record_and_both_present(self):
        self.assertEqual(decide(ABSENT, "l", "k"), "conflict")

    def test_deleted_on_one_side(self):
        self.assertEqual(decide("a", ABSENT, "a"), "live")


class Answers:
    """Stands in for the terminal. Fails the test on an unexpected question."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def __call__(self, question, choices):
        self.asked.append(question)
        return self.answers.pop(0)


class Profiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config, self.repo = root / "profile", root / "codex"
        for directory in (self.config / "themes", self.repo / "settings", self.repo / "instructions",
                          self.repo / "themes"):
            directory.mkdir(parents=True)
        self.write_kesi(SNAPSHOT)
        (self.repo / "instructions" / "AGENTS.md").write_text("rules\n")
        (self.repo / "themes" / "moss-dark.tmTheme").write_text("dark theme\n")
        self.run_sync("install")

    def tearDown(self):
        self.tmp.cleanup()

    def run_sync(self, mode, answers=None, interactive=True):
        ask = answers if answers is not None else Answers()
        return sync(mode, self.config, self.repo, ask=ask, interactive=interactive)

    def live(self):
        return tomllib.loads((self.config / "config.toml").read_text())

    def kesi(self):
        return tomllib.loads((self.repo / "settings" / "config.toml").read_text())

    def write_live(self, text):
        (self.config / "config.toml").write_text(text)

    def write_kesi(self, text):
        (self.repo / "settings" / "config.toml").write_text(text)

    def test_fresh_install_copies_everything(self):
        self.assertEqual(self.live(), tomllib.loads(SNAPSHOT))
        self.assertEqual((self.config / "AGENTS.md").read_text(), "rules\n")
        self.assertEqual((self.config / "themes" / "moss-dark.tmTheme").read_text(), "dark theme\n")

    def test_install_takes_a_kesi_only_change(self):
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"other"'))
        self.run_sync("install")
        self.assertEqual(self.live()["model"], "other")

    def test_install_keeps_a_live_only_change(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.run_sync("install")
        self.assertEqual(self.live()["model"], "mine")

    def test_publish_takes_a_live_only_change(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.run_sync("publish")
        self.assertEqual(self.kesi()["model"], "mine")

    def test_publish_leaves_a_kesi_only_change(self):
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"other"'))
        self.run_sync("publish")
        self.assertEqual(self.live()["model"], "gpt")
        self.assertEqual(self.kesi()["model"], "other")

    def test_conflict_keep_mine_on_install_then_publish_shares_it(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"theirs"'))
        self.run_sync("install", Answers("m"))
        self.assertEqual(self.live()["model"], "mine")
        self.run_sync("publish")
        self.assertEqual(self.kesi()["model"], "mine")

    def test_conflict_take_kesi(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"theirs"'))
        self.run_sync("publish", Answers("k"))
        self.assertEqual(self.live()["model"], "theirs")
        self.assertEqual(self.kesi()["model"], "theirs")

    def test_conflict_skip_asks_again(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"theirs"'))
        self.run_sync("install", Answers("s"))
        answers = Answers("s")
        self.run_sync("install", answers)
        self.assertEqual(len(answers.asked), 1)

    def test_conflict_without_a_terminal_changes_nothing(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"theirs"').replace('"medium"', '"high"'))
        before = ((self.config / "config.toml").read_text(), (self.repo / "settings" / "config.toml").read_text())
        self.assertEqual(self.run_sync("install", interactive=False), NEEDS_ANSWER)
        after = ((self.config / "config.toml").read_text(), (self.repo / "settings" / "config.toml").read_text())
        self.assertEqual(before, after)

    def test_closed_input_mid_run_changes_nothing(self):
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"', '"mine"'))
        self.write_kesi(SNAPSHOT.replace('"gpt"', '"theirs"'))
        (self.repo / "instructions" / "AGENTS.md").write_text("new rules\n")

        def closed(question, choices):
            raise EOFError

        before = (self.config / "AGENTS.md").read_text()
        self.assertEqual(sync("install", self.config, self.repo, ask=closed), NEEDS_ANSWER)
        self.assertEqual((self.config / "AGENTS.md").read_text(), before)
        self.assertEqual(self.live()["model"], "mine")

    def test_private_live_settings_stay_local(self):
        private = (
            'sandbox_mode = "danger-full-access"\n'
            'approval_policy = "never"\n'
            'notify = ["/private/notify"]\n'
            'model = "gpt"\n'
            'model_reasoning_effort = "medium"\n'
            '\n[tui]\n'
            'status_line = ["model", "git-branch"]\n'
            'status_line_use_colors = true\n'
            'theme = "moss-dark"\n'
            'sidebar_width_percent = 44\n'
            '\n[features]\n'
            'hooks = true\n'
            '\n[plugins."tool@market"]\n'
            'enabled = true\n'
            '\n[mcp_servers.private]\n'
            'command = "private-mcp"\n'
        )
        self.write_live(private)
        answers = Answers()
        self.run_sync("publish", answers)
        self.assertEqual(answers.asked, [])
        snapshot = (self.repo / "settings" / "config.toml").read_text()
        self.assertNotIn("danger-full-access", snapshot)
        self.assertNotIn("private", snapshot)
        self.assertNotIn("sidebar_width_percent", snapshot)
        self.assertNotIn("mcp_servers", snapshot)
        self.write_kesi(SNAPSHOT.replace('"medium"', '"high"'))
        self.run_sync("install")
        self.assertEqual(self.live()["sandbox_mode"], "danger-full-access")
        self.assertEqual(self.live()["approval_policy"], "never")
        self.assertEqual(self.live()["plugins"], {"tool@market": {"enabled": True}})
        self.assertEqual(self.live()["tui"]["sidebar_width_percent"], 44)
        self.assertEqual(self.live()["model_reasoning_effort"], "high")

    def test_new_live_setting_is_not_published(self):
        self.write_live((self.config / "config.toml").read_text().replace(
            "[tui]\n", "[tui]\nvim_mode_default = true\n"))
        self.run_sync("publish", Answers())
        self.assertNotIn("vim_mode_default", self.kesi()["tui"])

    def test_comments_and_unmanaged_lines_survive_publish(self):
        live = (
            'model = "gpt"  # keep this comment\n'
            'model_reasoning_effort = "medium"\n'
            'sandbox_mode = "workspace-write"  # private\n'
            '\n[tui]\n'
            'status_line = ["model", "git-branch"]\n'
            'status_line_use_colors = true\n'
            'theme = "moss-dark"\n'
            '\n[features]\n'
            'hooks = true  # local hook setting\n'
        )
        self.write_live(live)
        self.run_sync("install")
        self.write_live((self.config / "config.toml").read_text().replace('"gpt"  # keep', '"changed"  # keep'))
        self.run_sync("publish")
        self.assertEqual(self.kesi()["model"], "changed")
        self.write_kesi((self.repo / "settings" / "config.toml").read_text().replace('"changed"', '"from-kesi"'))
        self.run_sync("install")
        live_after = (self.config / "config.toml").read_text()
        self.assertIn('model = "from-kesi" # keep this comment', live_after)
        self.assertIn('sandbox_mode = "workspace-write"  # private', live_after)
        self.assertIn('hooks = true  # local hook setting', live_after)

    def test_kesi_setting_deletion_reaches_live(self):
        self.write_kesi(SNAPSHOT.replace('theme = "moss-dark"\n', ""))
        self.run_sync("install")
        self.assertNotIn("theme", self.live()["tui"])

    def test_theme_files_sync_both_ways(self):
        self.assertEqual((self.config / "themes" / "moss-dark.tmTheme").read_text(), "dark theme\n")
        (self.config / "themes" / "moss-dark.tmTheme").write_text("dark theme 2\n")
        self.run_sync("publish")
        self.assertEqual((self.repo / "themes" / "moss-dark.tmTheme").read_text(), "dark theme 2\n")

    def test_new_live_theme_asks(self):
        (self.config / "themes" / "mine.tmTheme").write_text("mine\n")
        self.run_sync("publish", Answers("l"))
        self.assertFalse((self.repo / "themes" / "mine.tmTheme").exists())

    def test_kesi_theme_deletion_reaches_live(self):
        (self.repo / "themes" / "moss-dark.tmTheme").unlink()
        self.run_sync("install")
        self.assertFalse((self.config / "themes" / "moss-dark.tmTheme").exists())

    def test_linked_theme_directory_stays_local(self):
        themes = self.config / "themes"
        renamed = self.config.parent / "personal-themes"
        themes.rename(renamed)
        themes.symlink_to(renamed, target_is_directory=True)
        (renamed / "mine.tmTheme").write_text("personal fixture")
        self.run_sync("publish")
        self.assertFalse((self.repo / "themes" / "mine.tmTheme").exists())

    def test_external_instruction_link_is_private(self):
        private = self.config.parent / "private-note.md"
        private.write_text("personal fixture")
        instructions = self.config / "AGENTS.md"
        instructions.unlink()
        instructions.symlink_to(private)
        (self.repo / "instructions" / "AGENTS.md").write_text("updated rules\n")
        self.run_sync("install")
        self.assertTrue(instructions.is_symlink())
        self.assertEqual(private.read_text(), "personal fixture")
        (self.config / "themes" / "moss-dark.tmTheme").write_text("dark theme 2\n")
        self.run_sync("publish")
        self.assertEqual((self.repo / "instructions" / "AGENTS.md").read_text(), "updated rules\n")

    def test_linked_state_file_stops_sync_before_writes(self):
        state = self.config / ".kesi-sync.json"
        target = self.config.parent / "personal-state"
        target.write_text("private fixture")
        state.unlink()
        state.symlink_to(target)
        self.assertNotEqual(self.run_sync("publish"), 0)
        self.assertEqual(target.read_text(), "private fixture")


if __name__ == "__main__":
    unittest.main()
