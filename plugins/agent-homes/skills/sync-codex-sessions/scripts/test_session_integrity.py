"""Per-part comparisons and interrupted imports against disposable SQLite homes."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_merge_sessions import FIRST, SECOND, HEADER, MERGE, make_home


class SessionIntegrityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.left, self.right = self.root / "left", self.root / "right"
        self.baseline, self.incoming = self.root / "original", self.root / "incoming"
        self.backup = self.root / "backup"

    def export(self):
        MERGE.export_home(self.left, self.baseline)
        MERGE.export_home(self.right, self.incoming)

    def split(self, home, earlier, current):
        base = make_home(home, FIRST, HEADER + earlier)
        last = base.with_name(base.stem + "_33333333-3333-4333-8333-333333333333.jsonl")
        last.write_bytes(HEADER + current)
        with sqlite3.connect(home / MERGE.DATABASES[0]) as state:
            state.execute("UPDATE threads SET rollout_path=?", (str(last),))
        return base, last

    def test_divergent_earlier_part_blocks_equal_and_extended_current_in_both_directions(self):
        timestamp = b'{"timestamp":"2026-10-21T11:00:00Z"}\n'
        base, last = self.split(self.left, b'{"private":"left"}\n', timestamp)
        other, current = self.split(self.right, b'{"private":"right"}\n', timestamp)
        initial = [path.read_bytes() for path in (base, last, other, current)]
        for extension in (b"", b'{"timestamp":"2026-10-22T11:00:00Z"}\n'):
            current.write_bytes(initial[-1] + extension)
            self.baseline = self.root / f"left-{len(extension)}"
            self.incoming = self.root / f"right-{len(extension)}"
            self.export()
            for home, first, second in ((self.left, self.baseline, self.incoming),
                                        (self.right, self.incoming, self.baseline)):
                for prefer in (False, True):
                    with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
                        MERGE.apply_merge(home, first, second, self.backup, True, True, prefer)
                    report = json.loads((self.root / "conflicts.json").read_text())
                    self.assertEqual(Path(report["conflicts"][0]["baseline_snapshot"]).name, base.name)
                    self.assertNotIn("private", json.dumps(report))
                    self.assertEqual([path.read_bytes() for path in (base, last, other, current)],
                                     initial[:-1] + [initial[-1] + extension])
        self.assertFalse(self.backup.exists())

    def test_new_rollover_cannot_overwrite_its_divergent_base_as_an_extension(self):
        first = b'{"timestamp":"2026-10-21T11:00:00Z"}\n'
        newer = first + b'{"timestamp":"2026-10-22T11:00:00Z"}\n'
        original = make_home(self.left, FIRST, HEADER + first)
        self.split(self.right, b'{"other":"branch"}\n', newer)
        self.export()
        with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
            MERGE.make_plan(self.baseline, self.incoming, True, True)
        self.assertEqual(original.read_bytes(), HEADER + first)

    def test_newer_continuation_cannot_authorize_replacing_a_divergent_base(self):
        base = make_home(self.left, FIRST, HEADER + b'{"timestamp":"2026-10-21T11:00:00Z","side":"left"}\n')
        other, current = self.split(self.right, b'{"timestamp":"2026-10-21T11:00:00Z","side":"right"}\n',
                                    b'{"timestamp":"2026-10-22T11:00:00Z","part":"new"}\n')
        originals = [path.read_bytes() for path in (base, other, current)]
        self.export()
        for home, before, after in ((self.left, self.baseline, self.incoming),
                                    (self.right, self.incoming, self.baseline)):
            with self.subTest(home=home.name):
                with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
                    MERGE.apply_merge(home, before, after, self.backup, update_existing=True,
                                      allow_running=True, prefer_newer=True)
                self.assertEqual([path.read_bytes() for path in (base, other, current)], originals)
                self.assertFalse(base.with_name(current.name).exists())
                self.assertFalse(self.backup.exists())

    def test_extension_of_earlier_part_only_is_copied(self):
        base, _ = self.split(self.left, b"", b'{"current":1}\n')
        other, _ = self.split(self.right, b'{"more":1}\n', b'{"current":1}\n')
        self.export()
        self.assertEqual(MERGE.make_plan(self.incoming, self.baseline, True)["keep_longer"], 1)
        result = MERGE.apply_merge(self.left, self.baseline, self.incoming, self.backup, True, True)
        self.assertEqual(result["extended"], 1)
        self.assertEqual(base.read_bytes(), other.read_bytes())

    def test_prefixes_in_opposite_directions_conflict(self):
        self.split(self.left, b'{"more":1}\n', b"")
        self.split(self.right, b"", b'{"more":2}\n')
        self.export()
        with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
            MERGE.make_plan(self.baseline, self.incoming, True, True)

    def test_missing_earlier_part_is_named_in_report(self):
        base, _ = self.split(self.left, b"", b"")
        self.split(self.right, b"", b"")
        base.unlink()
        self.export()
        with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
            MERGE.make_plan(self.baseline, self.incoming, True)
        self.assertIn(base.name, (self.root / "conflicts.md").read_text())

    def prepare(self, extend=False):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST if extend else SECOND, HEADER + b'{"more":1}\n', "Imported")
        for name in MERGE.DATABASES:
            with sqlite3.connect(self.left / name) as db:
                db.execute("PRAGMA journal_mode=WAL")
        self.export()

    def verify(self, ids):
        with sqlite3.connect(self.left / MERGE.DATABASES[0]) as db:
            rows = db.execute("SELECT id, rollout_path FROM threads").fetchall()
            self.assertEqual({row[0] for row in rows}, ids)
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
        self.assertEqual({Path(row[1]) for row in rows}, set((self.left / "sessions").glob("*.jsonl")))
        with sqlite3.connect(self.left / MERGE.DATABASES[1]) as db:
            for table in ("thread_items", "thread_history_projection_state"):
                self.assertEqual({row[0] for row in db.execute(f"SELECT thread_id FROM {table}")}, ids)
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
        self.assertFalse((self.left / MERGE.PENDING).exists())

    def fail_commit(self, name):
        original = sqlite3.connect

        class Broken(sqlite3.Connection):
            def commit(self):
                raise sqlite3.OperationalError("commit failed")

        def connect(path, *args, **kwargs):
            if path == self.left / name:
                kwargs["factory"] = Broken
            return original(path, *args, **kwargs)

        with mock.patch.object(sqlite3, "connect", side_effect=connect):
            with self.assertRaisesRegex(sqlite3.OperationalError, "commit failed"):
                MERGE.apply_merge(self.left, self.baseline, self.incoming, self.backup, True, True)

    def test_failure_at_either_commit_leaves_no_orphans_and_retry_succeeds(self):
        self.prepare()
        for name in MERGE.DATABASES:
            self.fail_commit(name)
            self.verify({FIRST})
        MERGE.apply_merge(self.left, self.baseline, self.incoming, self.backup)
        self.verify({FIRST, SECOND})

    def test_failed_extension_restores_history_rows_and_transcript(self):
        self.prepare(extend=True)
        self.fail_commit(MERGE.DATABASES[0])
        self.verify({FIRST})
        self.assertEqual(next((self.left / "sessions").glob("*.jsonl")).read_bytes(), HEADER)
        with sqlite3.connect(self.left / MERGE.DATABASES[1]) as db:
            self.assertEqual(db.execute("SELECT item_json FROM thread_items").fetchone()[0],
                             json.dumps({"text": "Original"}))

    def interrupt(self, phase):
        # Kill a separate interpreter without unwinding context managers or closing SQLite.
        script = """
import os, sys
from pathlib import Path
from test_merge_sessions import MERGE
record = MERGE.record_phase
def stop(home, journal, phase):
    if phase == sys.argv[1]:
        os._exit(53)
    record(home, journal, phase)
MERGE.record_phase = stop
MERGE.apply_merge(*map(Path, sys.argv[2:]), update_existing=True, allow_running=True)
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, phase, self.left, self.baseline,
                                 self.incoming, self.backup], cwd=Path(__file__).parent)
        self.assertEqual(result.returncode, 53)
        self.assertTrue((self.left / MERGE.PENDING).exists())

    def test_restart_after_publication_and_after_history_commit_preserves_unrelated_changes(self):
        self.prepare()
        for phase in ("published", "history"):
            self.interrupt(phase)
            with self.assertRaisesRegex(MERGE.MergeError, "normal sync"):
                MERGE.recover_before_sync(self.left, dry_run=True)
            with sqlite3.connect(self.left / MERGE.DATABASES[1]) as db:
                db.execute("UPDATE thread_items SET item_json=? WHERE thread_id=?", (phase, FIRST))
            MERGE.recover_before_sync(self.left, dry_run=False)
            self.verify({FIRST})
            with sqlite3.connect(self.left / MERGE.DATABASES[1]) as db:
                self.assertEqual(db.execute("SELECT item_json FROM thread_items").fetchone()[0], phase)
        MERGE.apply_merge(self.left, self.baseline, self.incoming, self.backup)
        self.verify({FIRST, SECOND})

    def test_state_commit_before_last_phase_record_is_already_complete(self):
        self.prepare()
        self.interrupt("committed")
        MERGE.recover_before_sync(self.left, dry_run=False)
        self.verify({FIRST, SECOND})

    def test_recovery_refuses_to_remove_an_independent_post_crash_edit(self):
        self.prepare()
        self.interrupt("history")
        path = self.left / "sessions" / f"rollout-{SECOND}.jsonl"
        newer = path.read_bytes() + b'{"late":true}\n'
        path.write_bytes(newer)
        with self.assertRaisesRegex(MERGE.MergeError, "changed since interruption"):
            MERGE.recover_before_sync(self.left, dry_run=False)
        self.assertTrue((self.left / MERGE.PENDING).is_file())
        self.assertEqual(path.read_bytes(), newer)


if __name__ == "__main__":
    unittest.main()
