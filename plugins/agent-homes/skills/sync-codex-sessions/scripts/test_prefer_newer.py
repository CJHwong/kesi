"""Check explicit replacement of older Codex session histories."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_merge_sessions import FIRST, HEADER, MERGE, make_home


def transcript(timestamp, label):
    record = {"timestamp": timestamp, "type": "event_msg", "payload": {"label": label}}
    return HEADER + json.dumps(record).encode() + b"\n"


class PreferNewerTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.left = self.root / "left"
        self.right = self.root / "right"
        process_check = mock.patch.object(MERGE, "codex_processes", return_value=[])
        process_check.start()
        self.addCleanup(process_check.stop)

    def snapshots(self):
        left = self.root / "left-snapshot"
        right = self.root / "right-snapshot"
        MERGE.export_home(self.left, left)
        MERGE.export_home(self.right, right)
        return left, right

    def test_newer_divergent_history_replaces_transcript_and_database_rows(self):
        old = transcript("2026-10-21T11:13:37Z", "old")
        new = transcript("2026-10-23T13:28:19Z", "new")
        path = make_home(self.left, FIRST, old, title="Old")
        make_home(self.right, FIRST, new, title="New")
        left, right = self.snapshots()
        result = MERGE.apply_merge(self.left, left, right, self.root / "backup",
                                   update_existing=True, prefer_newer=True)
        self.assertEqual(result["replaced"], 1)
        self.assertEqual(path.read_bytes(), new)
        self.assertEqual((self.root / "backup/transcripts/sessions" / path.name).read_bytes(), old)
        with sqlite3.connect(self.left / "state_5.sqlite") as state:
            self.assertEqual(state.execute("SELECT title FROM threads").fetchone()[0], "New")

    def test_older_incoming_history_keeps_the_newer_local_history(self):
        new = transcript("2026-10-21T14:34:35Z", "new")
        path = make_home(self.left, FIRST, new)
        make_home(self.right, FIRST, transcript("2026-10-21T08:36:41Z", "old"))
        left, right = self.snapshots()
        plan = MERGE.make_plan(left, right, update_existing=True, prefer_newer=True)
        self.assertEqual(plan["replace"], [])
        self.assertEqual(plan["keep_newer"], 1)
        MERGE.apply_merge(self.left, left, right, self.root / "backup",
                          update_existing=True, prefer_newer=True)
        self.assertEqual(path.read_bytes(), new)

    def test_equal_timestamps_stop_instead_of_choosing_an_arbitrary_history(self):
        timestamp = "2026-10-21T14:34:35Z"
        make_home(self.left, FIRST, transcript(timestamp, "left"))
        make_home(self.right, FIRST, transcript(timestamp, "right"))
        left, right = self.snapshots()
        with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
            MERGE.make_plan(left, right, update_existing=True, prefer_newer=True)

    def test_timestamp_comparison_uses_timezones(self):
        make_home(self.left, FIRST, transcript("2026-10-21T14:00:00+08:00", "old"))
        make_home(self.right, FIRST, transcript("2026-10-21T07:00:00Z", "new"))
        left, right = self.snapshots()
        plan = MERGE.make_plan(left, right, update_existing=True, prefer_newer=True)
        self.assertEqual(plan["replace"], [FIRST])

    def test_newer_split_history_updates_the_current_rollout_path(self):
        base = transcript("2026-10-21T11:00:00Z", "base")
        old = make_home(self.left, FIRST, base)
        original = make_home(self.right, FIRST, base + b'{"extra":true}\n')
        continuation = original.with_name(original.stem + "_33333333-3333-4333-8333-333333333333.jsonl")
        continuation.write_bytes(transcript("2026-10-23T13:00:00Z", "new"))
        with sqlite3.connect(self.right / "state_5.sqlite") as state:
            state.execute("UPDATE threads SET rollout_path=?", (str(continuation),))
        left, right = self.snapshots()
        result = MERGE.apply_merge(self.left, left, right, self.root / "backup",
                                   update_existing=True, prefer_newer=True)
        self.assertEqual(result["extended"], 1)
        self.assertEqual(old.read_bytes(), original.read_bytes())
        with sqlite3.connect(self.left / "state_5.sqlite") as state:
            current = state.execute("SELECT rollout_path FROM threads").fetchone()[0]
        self.assertEqual(Path(current).name, continuation.name)
        self.assertEqual(Path(current).read_bytes(), continuation.read_bytes())

    def test_failed_replacement_restores_the_older_transcript(self):
        old = transcript("2026-10-21T11:00:00Z", "old")
        path = make_home(self.left, FIRST, old)
        make_home(self.right, FIRST, transcript("2026-10-23T13:00:00Z", "new"))
        left, right = self.snapshots()
        with mock.patch.object(MERGE, "import_thread", side_effect=RuntimeError("test import failure")):
            with self.assertRaisesRegex(RuntimeError, "test import failure"):
                MERGE.apply_merge(self.left, left, right, self.root / "backup",
                                  update_existing=True, prefer_newer=True)
        self.assertEqual(path.read_bytes(), old)

    def test_split_history_change_after_snapshot_stops_replacement(self):
        original = make_home(self.left, FIRST, transcript("2026-10-21T11:00:00Z", "base"))
        continuation = original.with_name(original.stem + "_33333333-3333-4333-8333-333333333333.jsonl")
        continuation.write_bytes(transcript("2026-10-21T12:00:00Z", "current"))
        with sqlite3.connect(self.left / "state_5.sqlite") as state:
            state.execute("UPDATE threads SET rollout_path=?", (str(continuation),))
        peer_base = make_home(self.right, FIRST, original.read_bytes())
        peer_current = peer_base.with_name(continuation.name)
        peer_current.write_bytes(transcript("2026-10-23T13:00:00Z", "new"))
        with sqlite3.connect(self.right / "state_5.sqlite") as state:
            state.execute("UPDATE threads SET rollout_path=?", (str(peer_current),))
        left, right = self.snapshots()
        self.assertEqual(MERGE.make_plan(left, right, True, True)["replace"], [FIRST])
        original.write_bytes(original.read_bytes() + b'{"late":"write"}\n')
        with self.assertRaisesRegex(MERGE.MergeError, "changed after snapshot"):
            MERGE.apply_merge(self.left, left, right, self.root / "backup",
                              update_existing=True, prefer_newer=True)

    def test_missing_record_timestamps_stop_replacement(self):
        make_home(self.left, FIRST, HEADER + b'{"old":true}\n')
        make_home(self.right, FIRST, HEADER + b'{"new":true}\n')
        left, right = self.snapshots()
        with self.assertRaisesRegex(MERGE.MergeError, "diverge"):
            MERGE.make_plan(left, right, update_existing=True, prefer_newer=True)


if __name__ == "__main__":
    unittest.main()
