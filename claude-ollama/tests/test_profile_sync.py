import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from profile_sync import ABSENT, NEEDS_ANSWER, decide, sync  # noqa: E402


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
        self.config, self.repo = root / "profile", root / "kesi"
        for directory in (self.config / "commands", self.repo / "settings", self.repo / "instructions",
                          self.repo / "commands"):
            directory.mkdir(parents=True)
        self.write_kesi({"model": "x", "env": {"A": "1"}})
        (self.repo / "instructions" / "CLAUDE.md").write_text("rules\n")
        (self.repo / "commands" / "go.md").write_text("see __CONFIG_DIR__/notes\n")
        self.run_sync("install")

    def tearDown(self):
        self.tmp.cleanup()

    def run_sync(self, mode, answers=None, interactive=True):
        ask = answers if answers is not None else Answers()
        return sync(mode, self.config, self.repo, ask=ask, interactive=interactive)

    def live(self):
        return json.loads((self.config / "settings.json").read_text())

    def kesi(self):
        return json.loads((self.repo / "settings" / "settings.json").read_text())

    def write_live(self, settings):
        (self.config / "settings.json").write_text(json.dumps(settings))

    def write_kesi(self, settings):
        (self.repo / "settings" / "settings.json").write_text(json.dumps(settings))

    def test_fresh_install_copies_everything(self):
        self.assertEqual(self.live(), {"model": "x", "env": {"A": "1"}})
        self.assertEqual((self.config / "CLAUDE.md").read_text(), "rules\n")
        self.assertEqual((self.config / "commands" / "go.md").read_text(), f"see {self.config}/notes\n")

    def test_install_takes_a_kesi_only_change(self):
        self.write_kesi({"model": "y", "env": {"A": "1"}})
        self.run_sync("install")
        self.assertEqual(self.live()["model"], "y")

    def test_install_keeps_a_live_only_change(self):
        self.write_live({"model": "mine", "env": {"A": "1"}})
        self.run_sync("install")
        self.assertEqual(self.live()["model"], "mine")

    def test_publish_takes_a_live_only_change(self):
        self.write_live({"model": "mine", "env": {"A": "2"}})
        self.run_sync("publish")
        self.assertEqual(self.kesi(), {"model": "mine", "env": {"A": "2"}})

    def test_publish_leaves_a_kesi_only_change(self):
        self.write_kesi({"model": "y", "env": {"A": "1"}})
        self.run_sync("publish")
        self.assertEqual(self.live()["model"], "x")
        self.assertEqual(self.kesi()["model"], "y")

    def test_conflict_keep_mine_on_install_then_publish_shares_it(self):
        self.write_live({"model": "mine", "env": {"A": "1"}})
        self.write_kesi({"model": "theirs", "env": {"A": "1"}})
        self.run_sync("install", Answers("m"))
        self.assertEqual(self.live()["model"], "mine")
        self.run_sync("publish")
        self.assertEqual(self.kesi()["model"], "mine")

    def test_conflict_take_kesi(self):
        self.write_live({"model": "mine", "env": {"A": "1"}})
        self.write_kesi({"model": "theirs", "env": {"A": "1"}})
        self.run_sync("publish", Answers("k"))
        self.assertEqual(self.live()["model"], "theirs")
        self.assertEqual(self.kesi()["model"], "theirs")

    def test_conflict_skip_asks_again(self):
        self.write_live({"model": "mine", "env": {"A": "1"}})
        self.write_kesi({"model": "theirs", "env": {"A": "1"}})
        self.run_sync("install", Answers("s"))
        answers = Answers("s")
        self.run_sync("install", answers)
        self.assertEqual(len(answers.asked), 1)

    def test_conflict_without_a_terminal_changes_nothing(self):
        self.write_live({"model": "mine", "env": {"A": "1"}})
        self.write_kesi({"model": "theirs", "env": {"A": "2"}})
        before = ((self.config / "settings.json").read_text(), (self.repo / "settings" / "settings.json").read_text())
        self.assertEqual(self.run_sync("install", interactive=False), NEEDS_ANSWER)
        after = ((self.config / "settings.json").read_text(), (self.repo / "settings" / "settings.json").read_text())
        self.assertEqual(before, after)

    def test_closed_input_mid_run_changes_nothing(self):
        self.write_live({"model": "mine", "env": {"A": "1"}})
        self.write_kesi({"model": "theirs", "env": {"A": "1"}})
        (self.repo / "commands" / "go.md").write_text("new text\n")

        def closed(question, choices):
            raise EOFError

        before = (self.config / "commands" / "go.md").read_text()
        self.assertEqual(sync("install", self.config, self.repo, ask=closed), NEEDS_ANSWER)
        self.assertEqual((self.config / "commands" / "go.md").read_text(), before)
        self.assertEqual(self.live()["model"], "mine")

    def test_new_live_item_asks_before_publishing(self):
        self.write_live({"model": "x", "env": {"A": "1", "MINE": "1"}})
        self.run_sync("publish", Answers("p"))
        self.assertEqual(self.kesi()["env"]["MINE"], "1")

    def test_keep_local_is_remembered(self):
        self.write_live({"model": "x", "env": {"A": "1", "MINE": "1"}})
        self.run_sync("publish", Answers("l"))
        self.write_live({"model": "x", "env": {"A": "1", "MINE": "2"}})
        answers = Answers()
        self.run_sync("publish", answers)
        self.assertEqual(answers.asked, [])
        self.assertNotIn("MINE", self.kesi()["env"])

    def test_private_settings_never_publish(self):
        self.write_live({"model": "x", "env": {"A": "1", "OTEL_HEADERS": "secret"},
                         "hooks": {"Stop": []}, "statusLine": {"type": "command"},
                         "claudeMdExcludes": ["a"],
                         "extraKnownMarketplaces": {"kesi": {"source": {"source": "directory"}}}})
        self.run_sync("publish", Answers())
        self.assertEqual(self.kesi(), {"model": "x", "env": {"A": "1"}})

    def test_private_overrides_stay_in_profile_after_install(self):
        safe = {"permissions": {"defaultMode": "auto", "allow": []}, "model": "x"}
        self.write_kesi(safe)
        self.run_sync("install")
        live = self.live()
        live["permissions"] = {"defaultMode": "bypassPermissions", "allow": ["private-tool"]}
        live.update({
            "model": "updated",
            "skipDangerousModePermissionPrompt": True,
            "apiKeyHelper": "private-helper",
            "extraKnownMarketplaces": {"private-market": {"source": {"path": "private-directory"}}},
            "accessToken": "private-placeholder",
            "env": {"SERVICE_ENDPOINT": "private-service", "AWS_CREDENTIALS": "private-setting"},
        })
        self.write_live(live)
        state_path = self.config / ".kesi-sync.json"
        state = json.loads(state_path.read_text())
        state["agreed"].append([["settings", "apiKeyHelper"], "private-obsolete-helper"])
        state_path.write_text(json.dumps(state))
        self.run_sync("publish")
        self.assertEqual(self.kesi(), {**safe, "model": "updated"})
        self.run_sync("install")
        self.assertEqual(self.live(), live)
        self.assertNotIn("private-", (self.config / ".kesi-sync.json").read_text())

    def test_external_instruction_link_is_private_on_install_and_publish(self):
        private = self.config.parent / "private-note.md"
        private.write_text("personal fixture")
        instructions = self.config / "CLAUDE.md"
        instructions.unlink()
        instructions.symlink_to(private)
        public = self.repo / "instructions" / "CLAUDE.md"
        self.run_sync("publish")
        self.assertEqual(public.read_text(), "rules\n")
        public.write_text("updated rules\n")
        self.run_sync("install")
        self.assertTrue(instructions.is_symlink())
        self.assertEqual(private.read_text(), "personal fixture")

    def test_linked_command_directory_stays_local(self):
        commands = self.config / "commands"
        renamed = self.config.parent / "personal-commands"
        commands.rename(renamed)
        commands.symlink_to(renamed, target_is_directory=True)
        (renamed / "go.md").write_text("personal fixture")
        self.run_sync("publish")
        public = self.repo / "commands" / "go.md"
        self.assertEqual(public.read_text(), "see __CONFIG_DIR__/notes\n")
        public.unlink()
        self.run_sync("install")
        self.assertEqual((commands / "go.md").read_text(), "personal fixture")

    def test_link_to_another_managed_command_can_publish(self):
        commands = self.config / "commands"
        (commands / "alias.md").symlink_to("go.md")
        self.run_sync("publish", Answers("p"))
        self.assertEqual((self.repo / "commands/alias.md").read_text(), "see __CONFIG_DIR__/notes\n")

    def test_previously_shared_alias_skips_a_keep_local_target_in_both_directions(self):
        commands = self.config / "commands"
        private = commands / "personal.md"
        private.write_text("private fixture")
        self.run_sync("publish", Answers("l"))
        alias = commands / "go.md"
        alias.unlink()
        alias.symlink_to(private.name)
        public = self.repo / "commands" / alias.name
        self.run_sync("publish")
        self.assertEqual(public.read_text(), "see __CONFIG_DIR__/notes\n")
        public.write_text("new public command")
        self.run_sync("install")
        self.assertEqual(private.read_text(), "private fixture")
        self.assertTrue(alias.is_symlink())

    def test_instruction_link_to_a_new_command_waits_for_its_own_agreement(self):
        private = self.config / "commands" / "new.md"
        private.write_text("draft fixture")
        live = self.config / "CLAUDE.md"
        live.unlink()
        live.symlink_to(private)
        public = self.repo / "instructions" / live.name
        answers = Answers("s")
        self.run_sync("publish", answers)
        self.assertEqual(len(answers.asked), 1)
        self.assertFalse((self.repo / "commands" / private.name).exists())
        self.assertEqual(public.read_text(), "rules\n")
        public.write_text("updated public instructions")
        self.run_sync("install")
        self.assertEqual(private.read_text(), "draft fixture")
        self.assertTrue(live.is_symlink())

    def test_external_settings_link_stays_local_without_blocking_instruction_sync(self):
        target = self.config.parent / "personal-settings.json"
        settings = self.config / "settings.json"
        settings.rename(target)
        settings.symlink_to(target)
        self.write_live({"model": "private-alias"})
        (self.config / "CLAUDE.md").write_text("updated rules")
        self.run_sync("publish")
        self.assertEqual(self.kesi()["model"], "x")
        self.assertEqual((self.repo / "instructions/CLAUDE.md").read_text(), "updated rules")
        self.run_sync("install")
        self.assertEqual(self.live(), {"model": "private-alias"})

    def test_linked_state_file_stops_sync_before_writes(self):
        state = self.config / ".kesi-sync.json"
        target = self.config.parent / "personal-state"
        target.write_text("private fixture")
        state.unlink()
        state.symlink_to(target)
        self.assertNotEqual(self.run_sync("publish"), 0)
        self.assertEqual(target.read_text(), "private fixture")

    def test_install_adds_the_marketplace_only_when_missing(self):
        self.write_kesi({"model": "x", "env": {"A": "1"},
                         "extraKnownMarketplaces": {"kesi": {"source": {"source": "github"}}}})
        self.run_sync("install")
        self.assertEqual(self.live()["extraKnownMarketplaces"]["kesi"]["source"]["source"], "github")
        live = self.live()
        live["extraKnownMarketplaces"]["kesi"] = {"source": {"source": "directory"}}
        self.write_live(live)
        self.run_sync("install")
        self.assertEqual(self.live()["extraKnownMarketplaces"]["kesi"]["source"]["source"], "directory")

    def test_command_paths_round_trip(self):
        command = self.config / "commands" / "go.md"
        command.write_text(f"see {self.config}/notes and more\n")
        self.run_sync("publish")
        self.assertEqual((self.repo / "commands" / "go.md").read_text(), "see __CONFIG_DIR__/notes and more\n")

    def test_new_live_command_asks(self):
        (self.config / "commands" / "mine.md").write_text("private\n")
        self.run_sync("publish", Answers("l"))
        self.assertFalse((self.repo / "commands" / "mine.md").exists())

    def test_status_line_script_syncs_like_a_file(self):
        (self.repo / "statusline").mkdir()
        (self.repo / "statusline" / "statusline-command.sh").write_text("echo hi\n")
        self.run_sync("install")
        self.assertEqual((self.config / "statusline-command.sh").read_text(), "echo hi\n")

    def test_theme_files_sync_both_ways(self):
        (self.repo / "themes").mkdir()
        (self.repo / "themes" / "moss.json").write_text('{"name": "Moss"}\n')
        self.run_sync("install")
        self.assertEqual((self.config / "themes" / "moss.json").read_text(), '{"name": "Moss"}\n')
        (self.config / "themes" / "moss.json").write_text('{"name": "Moss 2"}\n')
        self.run_sync("publish")
        self.assertEqual((self.repo / "themes" / "moss.json").read_text(), '{"name": "Moss 2"}\n')

    def test_new_live_theme_asks(self):
        (self.config / "themes").mkdir()
        (self.config / "themes" / "mine.json").write_text("{}\n")
        self.run_sync("publish", Answers("l"))
        self.assertFalse((self.repo / "themes" / "mine.json").exists())

    def test_kesi_theme_deletion_reaches_live(self):
        (self.repo / "themes").mkdir()
        (self.repo / "themes" / "moss.json").write_text("{}\n")
        self.run_sync("install")
        (self.repo / "themes" / "moss.json").unlink()
        self.run_sync("install")
        self.assertFalse((self.config / "themes" / "moss.json").exists())

    def test_linked_theme_directory_stays_local(self):
        themes = self.config / "themes"
        themes.mkdir()
        renamed = self.config.parent / "personal-themes"
        themes.rename(renamed)
        themes.symlink_to(renamed, target_is_directory=True)
        (renamed / "mine.json").write_text("personal fixture")
        self.run_sync("publish")
        self.assertFalse((self.repo / "themes" / "mine.json").exists())

    def test_kesi_deletion_reaches_live(self):
        (self.repo / "commands" / "go.md").unlink()
        self.run_sync("install")
        self.assertFalse((self.config / "commands" / "go.md").exists())


if __name__ == "__main__":
    unittest.main()
