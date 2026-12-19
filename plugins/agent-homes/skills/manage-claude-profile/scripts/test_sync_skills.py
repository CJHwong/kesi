"""Check how claude-profile-sync config mode carries the skills folder.

The tests source the script, which loads its functions and runs nothing, then
call install_shared_item against temp folders. No real config is touched.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SYNC_SCRIPT = Path(__file__).resolve().parent / "claude-profile-sync"


def run_install(sync_mode, source_dir, target_dir, item_name="skills"):
    """Run install_shared_item in bash and return the report lines."""
    command = 'source "$1"; install_shared_item "$2" "$3" "$4" "$5"'
    result = subprocess.run(
        ["bash", "-c", command, "bash", str(SYNC_SCRIPT), sync_mode,
         str(source_dir), str(target_dir), item_name],
        capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise AssertionError(f"script failed: {result.stderr}")
    return result.stdout.splitlines()


class SkillsItemTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.source = self.root / "source"
        self.target = self.root / "target"
        self.target.mkdir()
        self.build_source_skills()

    def build_source_skills(self):
        skills = self.source / "skills"
        (skills / "alpha").mkdir(parents=True)
        (skills / "alpha" / "SKILL.md").write_text("alpha\n")
        (skills / "notes.md").write_text("notes\n")
        (skills / ".hidden").mkdir()
        bucket = skills / "synced" / "org-account-a"
        bucket.mkdir(parents=True)
        (bucket / "SKILL.md").write_text("account skill\n")
        (skills / "synced" / ".bucket-org-account-a").write_text("")

    def test_symlink_mode_links_everything_except_synced(self):
        lines = run_install("symlink", self.source, self.target)

        skills = self.target / "skills"
        self.assertTrue(skills.is_dir() and not skills.is_symlink())
        for name in ("alpha", "notes.md", ".hidden"):
            self.assertTrue((skills / name).is_symlink(), name)
            self.assertEqual(os.readlink(skills / name), str(self.source / "skills" / name))
            self.assertIn(f"linked: skills/{name}", lines)
        self.assertTrue((skills / "synced").is_dir())
        self.assertFalse((skills / "synced").is_symlink())
        self.assertEqual(list((skills / "synced").iterdir()), [])
        self.assertIn("created: skills/synced (empty, this profile keeps its own)", lines)

    def test_copy_mode_copies_everything_except_synced(self):
        lines = run_install("copy", self.source, self.target)

        skills = self.target / "skills"
        self.assertEqual((skills / "alpha" / "SKILL.md").read_text(), "alpha\n")
        self.assertEqual((skills / "notes.md").read_text(), "notes\n")
        self.assertFalse((skills / "alpha").is_symlink())
        self.assertEqual(list((skills / "synced").iterdir()), [])
        self.assertIn("copied: skills/alpha", lines)
        self.assertNotIn("copied: skills/synced", lines)

    def test_symlink_to_source_becomes_real_folder(self):
        (self.target / "skills").symlink_to(self.source / "skills")

        lines = run_install("symlink", self.source, self.target)

        skills = self.target / "skills"
        self.assertFalse(skills.is_symlink())
        self.assertTrue((skills / "alpha").is_symlink())
        self.assertEqual(list((skills / "synced").iterdir()), [])
        self.assertTrue(any(line.startswith("replaced: skills") for line in lines))
        # The source bucket must survive the replacement.
        self.assertTrue((self.source / "skills" / "synced" / "org-account-a").is_dir())

    def test_plain_file_named_skills_is_kept(self):
        (self.target / "skills").write_text("my notes\n")

        lines = run_install("symlink", self.source, self.target)

        self.assertEqual((self.target / "skills").read_text(), "my notes\n")
        self.assertIn("kept: skills (a file, not a folder; delete it to refresh)", lines)

    def test_existing_real_folder_keeps_entries_and_gains_missing_links(self):
        skills = self.target / "skills"
        (skills / "alpha").mkdir(parents=True)
        (skills / "alpha" / "SKILL.md").write_text("my own alpha\n")
        (skills / "synced").mkdir()
        (skills / "synced" / "mine").write_text("keep me\n")

        lines = run_install("symlink", self.source, self.target)

        self.assertIn("kept: skills/alpha", lines)
        self.assertEqual((skills / "alpha" / "SKILL.md").read_text(), "my own alpha\n")
        self.assertFalse((skills / "alpha").is_symlink())
        self.assertIn("linked: skills/notes.md", lines)
        self.assertIn("kept: skills/synced (this profile keeps its own)", lines)
        self.assertEqual((skills / "synced" / "mine").read_text(), "keep me\n")

    def test_second_run_changes_nothing(self):
        run_install("symlink", self.source, self.target)

        lines = run_install("symlink", self.source, self.target)

        self.assertFalse([line for line in lines if line.startswith(("linked", "copied"))])
        self.assertIn("kept: skills/alpha", lines)

    def test_missing_source_skills_is_skipped(self):
        empty_source = self.root / "empty-source"
        empty_source.mkdir()

        lines = run_install("symlink", empty_source, self.target)

        self.assertEqual(lines, [])
        self.assertFalse((self.target / "skills").exists())

    def test_source_skills_folder_reached_through_a_symlink(self):
        real = self.root / "real-skills"
        (self.source / "skills").rename(real)
        (self.source / "skills").symlink_to(real)

        run_install("symlink", self.source, self.target)

        self.assertTrue((self.target / "skills" / "alpha").is_symlink())
        self.assertEqual(list((self.target / "skills" / "synced").iterdir()), [])

    def test_other_items_keep_the_old_behaviour(self):
        (self.source / "agents").mkdir()

        lines = run_install("symlink", self.source, self.target, "agents")

        self.assertEqual(lines, ["linked: agents"])
        self.assertTrue((self.target / "agents").is_symlink())


if __name__ == "__main__":
    unittest.main()
