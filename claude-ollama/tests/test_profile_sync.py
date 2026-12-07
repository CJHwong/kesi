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

    def test_kesi_deletion_reaches_live(self):
        (self.repo / "commands" / "go.md").unlink()
        self.run_sync("install")
        self.assertFalse((self.config / "commands" / "go.md").exists())


if __name__ == "__main__":
    unittest.main()
