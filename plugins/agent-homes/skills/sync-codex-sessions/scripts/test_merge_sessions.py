"""Check the Codex sync skill against real SQLite files."""

import importlib.util
import io
import json
import sqlite3
import subprocess
import tempfile
import tarfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace


SPEC = importlib.util.spec_from_file_location(
    "merge_sessions", Path(__file__).with_name("merge-sessions.py")
)
MERGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MERGE)


def make_home(root, session_id, content, title="Original"):
    root.mkdir(parents=True, exist_ok=True)
    rollout = root / "sessions" / f"rollout-{session_id}.jsonl"
    rollout.parent.mkdir(exist_ok=True)
    rollout.write_bytes(content)
    connection = sqlite3.connect(root / "state_5.sqlite")
    connection.executescript("""
        CREATE TABLE threads (
            id TEXT PRIMARY KEY, rollout_path TEXT NOT NULL,
            title TEXT NOT NULL, project_id TEXT, thread_section_id TEXT
        );
        CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE project_roots (project_id TEXT, path TEXT,
            PRIMARY KEY(project_id, path));
        CREATE TABLE thread_sections (id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE thread_dynamic_tools (thread_id TEXT, name TEXT,
            PRIMARY KEY(thread_id, name));
    """)
    connection.execute("INSERT INTO projects VALUES ('project', 'Work')")
    connection.execute("INSERT INTO project_roots VALUES ('project', '/work')")
    connection.execute("INSERT INTO thread_sections VALUES ('section', 'Tasks')")
    connection.execute("INSERT INTO threads VALUES (?, ?, ?, 'project', 'section')",
                       (session_id, str(rollout), title))
    connection.execute("INSERT INTO thread_dynamic_tools VALUES (?, 'tool')", (session_id,))
    connection.commit()
    connection.close()
    connection = sqlite3.connect(root / "thread_history_1.sqlite")
    connection.executescript("""
        CREATE TABLE thread_items (thread_id TEXT, item_id TEXT, item_json TEXT,
            PRIMARY KEY(thread_id, item_id));
        CREATE TABLE thread_history_projection_state (
            thread_id TEXT PRIMARY KEY, next_rollout_byte_offset INTEGER);
    """)
    connection.execute("INSERT INTO thread_items VALUES (?, 'item', ?)",
                       (session_id, json.dumps({"text": title})))
    connection.execute("INSERT INTO thread_history_projection_state VALUES (?, ?)",
                       (session_id, len(content)))
    connection.commit()
    connection.close()
    return rollout


FIRST = "11111111-1111-4111-8111-111111111111"
SECOND = "22222222-2222-4222-8222-222222222222"
HEADER = b'{"type":"session_meta","payload":{}}\n'


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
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

    def test_import_preserves_existing_rows_and_copies_dependencies(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, SECOND, HEADER, "Peer")
        left, right = self.snapshots()
        live = sqlite3.connect(self.left / "state_5.sqlite")
        live.execute("UPDATE threads SET title='Active session changed'")
        live.commit()
        live.close()
        with mock.patch.object(MERGE, "codex_processes", return_value=["123"]):
            result = MERGE.apply_merge(self.left, left, right, self.root / "backup")
        self.assertEqual(result["imported"], 1)
        connection = sqlite3.connect(self.left / "state_5.sqlite")
        self.assertEqual(connection.execute("SELECT count(*) FROM threads").fetchone()[0], 2)
        path = connection.execute("SELECT rollout_path FROM threads WHERE id=?", (SECOND,)).fetchone()[0]
        self.assertTrue(Path(path).is_file())
        self.assertTrue(Path(path).is_relative_to(self.left))
        self.assertEqual(connection.execute("SELECT count(*) FROM thread_dynamic_tools").fetchone()[0], 2)
        self.assertEqual(connection.execute("SELECT title FROM threads WHERE id=?", (FIRST,)).fetchone()[0],
                         "Active session changed")
        connection.close()
        connection = sqlite3.connect(self.left / "thread_history_1.sqlite")
        self.assertEqual(connection.execute("SELECT count(*) FROM thread_items").fetchone()[0], 2)
        connection.close()

    def test_identical_transcripts_preserve_local_title(self):
        make_home(self.left, FIRST, HEADER, "Local name")
        make_home(self.right, FIRST, HEADER, "Peer name")
        left, right = self.snapshots()
        result = MERGE.apply_merge(self.left, left, right, self.root / "backup")
        self.assertEqual(result["imported"], 0)
        connection = sqlite3.connect(self.left / "state_5.sqlite")
        self.assertEqual(connection.execute("SELECT title FROM threads").fetchone()[0], "Local name")
        connection.close()

    def test_longer_transcript_requires_explicit_update(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST, HEADER + b'{"type":"event_msg"}\n')
        left, right = self.snapshots()
        with self.assertRaisesRegex(MERGE.MergeError, "update-existing"):
            MERGE.apply_merge(self.left, left, right, self.root / "backup")
        result = MERGE.apply_merge(self.left, left, right, self.root / "backup", update_existing=True)
        self.assertEqual(result["extended"], 1)
        connection = sqlite3.connect(self.left / "thread_history_1.sqlite")
        offset = connection.execute("SELECT next_rollout_byte_offset FROM thread_history_projection_state").fetchone()[0]
        connection.close()
        self.assertEqual(offset, len(HEADER + b'{"type":"event_msg"}\n'))

    def test_divergent_history_stops_before_import(self):
        make_home(self.left, FIRST, HEADER + b'{"left":1}\n')
        make_home(self.right, FIRST, HEADER + b'{"right":1}\n')
        left, right = self.snapshots()
        with self.assertRaisesRegex(MERGE.MergeError, "diverg"):
            MERGE.apply_merge(self.left, left, right, self.root / "backup")

    def test_conflict_report_explains_evidence_without_message_content(self):
        make_home(self.left, FIRST, HEADER + b'{"type":"response_item","payload":{"text":"PRIVATE LEFT"}}\n')
        make_home(self.right, FIRST, HEADER + b'{"type":"event_msg","payload":{"text":"PRIVATE RIGHT"}}\n')
        left, right = self.snapshots()
        with self.assertRaisesRegex(MERGE.MergeError, "conflicts.md"):
            MERGE.make_plan(left, right)
        report = json.loads((self.root / "conflicts.json").read_text())
        conflict = report["conflicts"][0]
        self.assertEqual(conflict["session_id"], FIRST)
        self.assertEqual(conflict["evidence"]["shared_records"], 1)
        self.assertEqual(conflict["evidence"]["baseline_records_after_prefix"], 1)
        self.assertEqual(conflict["evidence"]["incoming_records_after_prefix"], 1)
        self.assertEqual(conflict["evidence"]["first_different_record"], 2)
        self.assertIn("separately", conflict["possible_cause"])
        self.assertIn("separate sessions", " ".join(conflict["proposed_fix"]))
        markdown = (self.root / "conflicts.md").read_text()
        self.assertNotIn("PRIVATE", markdown)
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertTrue((self.left / "sessions" / f"rollout-{FIRST}.jsonl").read_bytes().endswith(b'PRIVATE LEFT"}}\n'))

    def test_conflict_report_does_not_claim_parallel_writes_from_changed_header(self):
        make_home(self.left, FIRST, b'{"type":"session_meta","payload":{"label":"left"}}\n')
        make_home(self.right, FIRST, b'{"type":"session_meta","payload":{"label":"right"}}\n')
        left, right = self.snapshots()
        with self.assertRaises(MERGE.MergeError):
            MERGE.make_plan(left, right)
        conflict = json.loads((self.root / "conflicts.json").read_text())["conflicts"][0]
        self.assertIn("first record", conflict["cause"])
        self.assertIn("cannot establish", conflict["possible_cause"])

    def test_conflict_report_identifies_split_history(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST, b'{"type":"session_meta","payload":{"history_base":{"thread_id":"parent"}}}\n')
        left, right = self.snapshots()
        with self.assertRaises(MERGE.MergeError):
            MERGE.make_plan(left, right)
        conflict = json.loads((self.root / "conflicts.json").read_text())["conflicts"][0]
        self.assertIn("history_base", conflict["cause"])
        self.assertIn("rollover", conflict["possible_cause"])

    def test_conflict_report_contains_every_conflicting_session(self):
        make_home(self.left, FIRST, HEADER + b'{"left":1}\n')
        make_home(self.right, FIRST, HEADER + b'{"right":1}\n')
        left, right = self.snapshots()
        for snapshot in (left, right):
            manifest = json.loads((snapshot / "manifest.json").read_text())
            manifest["sessions"][SECOND] = manifest["sessions"][FIRST]
            (snapshot / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(MERGE.MergeError):
            MERGE.make_plan(left, right)
        conflicts = json.loads((self.root / "conflicts.json").read_text())["conflicts"]
        self.assertEqual({conflict["session_id"] for conflict in conflicts}, {FIRST, SECOND})

    def test_changed_target_transcript_stops_update(self):
        rollout = make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST, HEADER + b'{"event":1}\n')
        left, right = self.snapshots()
        rollout.write_bytes(HEADER + b'{"live":1}\n')
        with self.assertRaisesRegex(MERGE.MergeError, "changed"):
            MERGE.apply_merge(self.left, left, right, self.root / "backup", update_existing=True)

    def test_schema_mismatch_stops_before_import(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, SECOND, HEADER)
        connection = sqlite3.connect(self.right / "state_5.sqlite")
        connection.execute("ALTER TABLE threads ADD COLUMN new_field TEXT")
        connection.close()
        left, right = self.snapshots()
        with self.assertRaisesRegex(MERGE.MergeError, "schema"):
            MERGE.apply_merge(self.left, left, right, self.root / "backup")

    def test_sqlite_backup_includes_committed_wal_records(self):
        make_home(self.left, FIRST, HEADER)
        connection = sqlite3.connect(self.left / "state_5.sqlite")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("UPDATE threads SET title='From WAL'")
        connection.commit()
        snapshot = self.root / "wal-snapshot"
        MERGE.export_home(self.left, snapshot)
        saved = sqlite3.connect(snapshot / "state_5.sqlite")
        self.assertEqual(saved.execute("SELECT title FROM threads").fetchone()[0], "From WAL")
        saved.close()
        connection.close()

    def test_running_codex_blocks_existing_session_update(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST, HEADER + b'{"event":1}\n')
        left, right = self.snapshots()
        with mock.patch.object(MERGE, "codex_processes", return_value=["123"]):
            with self.assertRaisesRegex(MERGE.MergeError, "running Codex"):
                MERGE.apply_merge(self.left, left, right, self.root / "backup", update_existing=True)

    def test_interactive_update_decline_stops_before_import(self):
        args = SimpleNamespace(interactive=True, peer="peer-host", allow_running=False)
        plan = {"extend": [FIRST]}
        with mock.patch.object(MERGE.sys.stdin, "isatty", return_value=True):
            with mock.patch("builtins.input", return_value="no"):
                with self.assertRaisesRegex(MERGE.MergeError, "declined"):
                    MERGE.authorize_updates(args, self.root / "helper", plan, {"extend": []})

    def test_running_override_requires_exact_confirmation(self):
        args = SimpleNamespace(interactive=True, peer="peer-host", allow_running=False)
        with mock.patch.object(MERGE.sys.stdin, "isatty", return_value=True):
            with mock.patch.object(MERGE, "ssh", return_value=SimpleNamespace(stdout="[]")):
                with mock.patch.object(MERGE, "codex_processes", return_value=["123"]):
                    with mock.patch("builtins.input", side_effect=["yes", "override"]):
                        MERGE.authorize_updates(args, self.root / "helper", {"extend": [FIRST]}, {"extend": []})
        self.assertTrue(args.allow_running)

    def test_peer_running_override_rejects_plain_yes(self):
        args = SimpleNamespace(interactive=True, peer="peer-host", allow_running=False)
        with mock.patch.object(MERGE.sys.stdin, "isatty", return_value=True), \
                mock.patch.object(MERGE, "ssh", return_value=SimpleNamespace(stdout='["456"]')), \
                mock.patch("builtins.input", side_effect=["yes", "yes"]):
            with self.assertRaisesRegex(MERGE.MergeError, "declined"):
                MERGE.authorize_updates(args, self.root / "helper", {"extend": []}, {"extend": [FIRST]})
        self.assertFalse(args.allow_running)

    def test_idle_updates_need_only_one_confirmation(self):
        args = SimpleNamespace(interactive=True, peer="peer-host", allow_running=False)
        with mock.patch.object(MERGE.sys.stdin, "isatty", return_value=True), \
                mock.patch.object(MERGE, "ssh", return_value=SimpleNamespace(stdout="[]")), \
                mock.patch("builtins.input", return_value="yes") as prompt:
            MERGE.authorize_updates(args, self.root / "helper", {"extend": [FIRST]}, {"extend": []})
        prompt.assert_called_once()
        self.assertFalse(args.allow_running)

    def test_interactive_update_never_accepts_piped_confirmation(self):
        args = SimpleNamespace(interactive=True, peer="peer-host", allow_running=False)
        with mock.patch.object(MERGE.sys.stdin, "isatty", return_value=False):
            with self.assertRaisesRegex(MERGE.MergeError, "terminal"):
                MERGE.authorize_updates(args, self.root / "helper", {"extend": [FIRST]}, {"extend": []})

    def test_running_override_preserves_target_change_check(self):
        rollout = make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST, HEADER + b'{"event":1}\n')
        left, right = self.snapshots()
        rollout.write_bytes(HEADER + b'{"live":1}\n')
        with mock.patch.object(MERGE, "codex_processes", return_value=["123"]):
            with self.assertRaisesRegex(MERGE.MergeError, "changed"):
                MERGE.apply_merge(self.left, left, right, self.root / "backup",
                                  update_existing=True, allow_running=True)

    def test_running_override_allows_unchanged_target_extension(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, FIRST, HEADER + b'{"event":1}\n')
        left, right = self.snapshots()
        with mock.patch.object(MERGE, "codex_processes", return_value=["123"]):
            result = MERGE.apply_merge(self.left, left, right, self.root / "backup",
                                       update_existing=True, allow_running=True)
        self.assertEqual(result["extended"], 1)

    def test_snapshot_reader_rejects_database_writes(self):
        make_home(self.left, FIRST, HEADER)
        connection = MERGE.read_database(self.left / "state_5.sqlite")
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            connection.execute("DELETE FROM threads")
        connection.close()

    def test_split_session_preserves_both_transcripts_and_current_path(self):
        make_home(self.left, FIRST, HEADER)
        original = make_home(self.right, SECOND, HEADER)
        continuation = original.with_name(original.stem + '_33333333-3333-4333-8333-333333333333.jsonl')
        continuation.write_bytes(HEADER + b'{"continuation":true}\n')
        connection = sqlite3.connect(self.right / "state_5.sqlite")
        connection.execute("UPDATE threads SET rollout_path=?", (str(continuation),))
        connection.commit()
        connection.close()
        left, right = self.snapshots()
        MERGE.apply_merge(self.left, left, right, self.root / "backup")
        self.assertTrue((self.left / 'sessions' / original.name).exists())
        self.assertTrue((self.left / 'sessions' / continuation.name).exists())
        connection = sqlite3.connect(self.left / "state_5.sqlite")
        current = connection.execute('SELECT rollout_path FROM threads WHERE id=?', (SECOND,)).fetchone()[0]
        connection.close()
        self.assertEqual(Path(current).name, continuation.name)

    def test_failed_import_rolls_back_rows_and_new_transcripts(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, SECOND, HEADER)
        left, right = self.snapshots()
        with mock.patch.object(MERGE, "copy_thread_table", side_effect=sqlite3.OperationalError("forced failure")):
            with self.assertRaises(sqlite3.OperationalError):
                MERGE.apply_merge(self.left, left, right, self.root / "backup")
        self.assertFalse((self.left / "sessions" / f"rollout-{SECOND}.jsonl").exists())
        connection = sqlite3.connect(self.left / "state_5.sqlite")
        self.assertEqual(connection.execute("SELECT count(*) FROM threads").fetchone()[0], 1)
        connection.close()

    def test_non_session_probe_stays_local(self):
        make_home(self.left, FIRST, HEADER)
        probe = self.left / "sessions" / "rollout-probe.jsonl"
        probe.write_text('{"type":"session_meta","payload":{"id":"probe"}}\n')
        manifest = MERGE.export_home(self.left, self.root / "probe-snapshot")
        self.assertEqual(list(manifest["sessions"]), [FIRST])
        self.assertTrue(probe.exists())

    def test_selected_snapshot_keeps_only_requested_session_files(self):
        make_home(self.left, FIRST, HEADER)
        selected = MERGE.export_home(self.left, self.root / "selected", set())
        self.assertEqual(selected["sessions"], {})
        self.assertEqual(selected["indexed_without_transcript"], [])
        self.assertTrue((self.root / "selected/state_5.sqlite").exists())

    def test_inventory_reports_sessions_without_copying_them(self):
        make_home(self.left, FIRST, HEADER)
        self.assertEqual(MERGE.session_inventory(self.left), {FIRST})

    def successful_backup(self, name, content=HEADER):
        backup = self.left / "session-merge-backups" / name
        backup.mkdir(parents=True)
        MERGE.export_home(self.left, backup / "original")
        transcript = backup / "original/sessions" / f"rollout-{FIRST}.jsonl"
        transcript.write_bytes(content)
        MERGE.mark_success(backup)
        return backup

    def test_cleanup_removes_all_successful_backups_by_default(self):
        make_home(self.left, FIRST, HEADER)
        old = self.successful_backup("20261021-120000-11111111")
        second = self.successful_backup("20261021-130000-22222222")
        latest = self.successful_backup("20261021-140000-33333333")
        result = MERGE.cleanup_backups(self.left)
        self.assertEqual(result["removed"], [latest.name, second.name, old.name])
        self.assertFalse(old.exists())
        self.assertFalse(second.exists())
        self.assertFalse(latest.exists())

    def test_cleanup_accepts_explicit_legacy_keep_count(self):
        make_home(self.left, FIRST, HEADER)
        old = self.successful_backup("20261021-120000-11111111")
        second = self.successful_backup("20261021-130000-22222222")
        latest = self.successful_backup("20261021-140000-33333333")
        result = MERGE.cleanup_backups(self.left, keep=2)
        self.assertEqual(result["removed"], [old.name])
        self.assertTrue(second.exists())
        self.assertTrue(latest.exists())

    def test_cleanup_keeps_unverified_and_failed_runs(self):
        make_home(self.left, FIRST, HEADER)
        root = self.left / "session-merge-backups"
        failed = root / "20261021-100000-aaaaaaaa"
        failed.mkdir(parents=True)
        (failed / "conflicts.md").write_text("Unresolved history")
        malformed = root / "20261021-110000-bbbbbbbb"
        malformed.mkdir()
        (malformed / "success.json").write_text("invalid")
        for hour in (12, 13, 14):
            self.successful_backup(f"20261021-{hour}0000-{hour:08x}")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())
        self.assertTrue(malformed.exists())

    def failed_backup(self, name):
        backup = self.left / "session-merge-backups" / name
        backup.mkdir(parents=True)
        MERGE.export_home(self.left, backup / "original")
        (backup / "conflicts.md").write_text("Earlier merge stopped")
        (backup / "conflicts.json").write_text(json.dumps({
            "stage": "planning", "conflicts": [{"session_id": FIRST}],
        }))
        return backup

    def test_later_success_cleans_failed_run_with_covered_history(self):
        live = make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        live.write_bytes(HEADER + b'{"later":1}\n')
        self.successful_backup("20261021-140000-33333333", live.read_bytes())
        result = MERGE.cleanup_backups(self.left)
        self.assertFalse(failed.exists())
        self.assertIn(failed.name, result["removed"])

    def test_later_success_keeps_failed_run_with_unique_history(self):
        live = make_home(self.left, FIRST, HEADER + b'{"old":1}\n')
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        live.write_bytes(HEADER + b'{"current":1}\n')
        self.successful_backup("20261021-140000-33333333", live.read_bytes())
        result = MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())
        self.assertIn(failed.name, result["preserved"])

    def test_later_success_keeps_incomplete_original_snapshot(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.left / "session-merge-backups/20261021-100000-aaaaaaaa"
        snapshot = failed / "original"
        snapshot.mkdir(parents=True)
        (snapshot / "state_5.sqlite").write_bytes(b"partial")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_missing_declared_transcript(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        (failed / "original/sessions" / f"rollout-{FIRST}.jsonl").unlink()
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_truncated_declared_transcript(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        (failed / "original/sessions" / f"rollout-{FIRST}.jsonl").write_bytes(b"")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_unknown_run_artifacts(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        (failed / "manual-notes.txt").write_text("User work")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_archive_with_incomplete_peer_extraction(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, SECOND, HEADER + b'{"unique":true}\n')
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        snapshot = failed / "peer/snapshot"
        MERGE.export_home(self.right, snapshot)
        MERGE.pack(snapshot, failed / "peer.tar.gz")
        (snapshot / "sessions" / f"rollout-{SECOND}.jsonl").unlink()
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())
        self.assertTrue((failed / "peer.tar.gz").exists())

    def test_later_success_keeps_special_legacy_run_names(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("selected-override-20261021-192158-f5849de2")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_malformed_original_manifest(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        (failed / "original/manifest.json").write_text("invalid")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_complete_unmarked_active_run(self):
        make_home(self.left, FIRST, HEADER)
        active = self.left / "session-merge-backups/20261021-100000-aaaaaaaa"
        MERGE.export_home(self.left, active / "original")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(active.exists())

    def test_later_success_keeps_incomplete_conflict_reports(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        (failed / "conflicts.md").unlink()
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_later_success_keeps_unknown_nested_artifacts(self):
        make_home(self.left, FIRST, HEADER)
        failed = self.failed_backup("20261021-100000-aaaaaaaa")
        (failed / "original/manual-notes.txt").write_text("User work")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertTrue(failed.exists())

    def test_successful_cleanup_discards_replaced_transcript_rollback(self):
        make_home(self.left, FIRST, HEADER + b'{"live":1}\n')
        old = self.successful_backup("20261021-120000-11111111", HEADER + b'{"old":1}\n')
        self.successful_backup("20261021-130000-22222222")
        self.successful_backup("20261021-140000-33333333")
        result = MERGE.cleanup_backups(self.left)
        self.assertFalse(old.exists())
        self.assertIn(old.name, result["removed"])

    def test_cleanup_accepts_old_transcript_prefix(self):
        make_home(self.left, FIRST, HEADER + b'{"new":1}\n')
        old = self.successful_backup("20261021-120000-11111111", HEADER)
        self.successful_backup("20261021-130000-22222222")
        self.successful_backup("20261021-140000-33333333")
        MERGE.cleanup_backups(self.left)
        self.assertFalse(old.exists())

    def test_noop_cleanup_removes_only_empty_scratch_workspace(self):
        make_home(self.left, FIRST, HEADER)
        workspace = self.left / "session-merge-backups/20261021-150000-44444444"
        workspace.mkdir(parents=True)
        (workspace / "merge-sessions.py").write_text("helper")
        MERGE.discard_empty_run(workspace)
        self.assertFalse(workspace.exists())
        workspace.mkdir()
        (workspace / "important.txt").write_text("keep")
        with self.assertRaisesRegex(MERGE.MergeError, "unexpected"):
            MERGE.discard_empty_run(workspace)
        self.assertTrue((workspace / "important.txt").exists())

    def test_success_marker_requires_database_snapshots(self):
        workspace = self.root / "empty-run"
        workspace.mkdir()
        with self.assertRaisesRegex(MERGE.MergeError, "snapshot"):
            MERGE.mark_success(workspace)
        self.assertFalse((workspace / "success.json").exists())

    def test_dry_run_removes_its_snapshots_and_preserves_latest_plan(self):
        workspace = self.left / "session-merge-backups/20261021-150000-44444444"
        snapshot = workspace / "original"
        snapshot.mkdir(parents=True)
        (snapshot / "state_5.sqlite").write_bytes(b"snapshot")
        (workspace / "plans.json").write_text('{"local":{"new":["session"]}}')
        failed = workspace.parent / "20261021-100000-aaaaaaaa"
        failed.mkdir()
        args = SimpleNamespace(dry_run=True, home=self.left, peer="peer-host")
        with mock.patch.object(MERGE, "ssh") as remote, mock.patch.object(MERGE, "cleanup_backups") as cleanup:
            MERGE.finalize_backups(args, workspace, workspace, workspace / "helper")
        self.assertFalse(workspace.exists())
        self.assertTrue(failed.exists())
        self.assertEqual(json.loads((self.left / "last-session-sync-plan.json").read_text()),
                         {"local": {"new": ["session"]}})
        self.assertIn("--internal discard-run", remote.call_args.args[1])
        cleanup.assert_not_called()

    def test_preview_discard_refuses_paths_outside_backup_root(self):
        unrelated = self.root / "20261021-150000-44444444"
        unrelated.mkdir()
        with self.assertRaisesRegex(MERGE.MergeError, "scratch"):
            MERGE.discard_run(unrelated, self.left)
        self.assertTrue(unrelated.exists())

    def test_preview_discard_refuses_symlink_run(self):
        root = self.left / "session-merge-backups"
        root.mkdir(parents=True)
        outside = self.root / "outside"
        outside.mkdir()
        workspace = root / "20261021-150000-44444444"
        workspace.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(MERGE.MergeError, "scratch"):
            MERGE.discard_run(workspace, self.left)
        self.assertTrue(outside.exists())

    def test_remote_import_failure_prevents_success_markers_and_cleanup(self):
        make_home(self.left, FIRST, HEADER)
        make_home(self.right, SECOND, HEADER)
        snapshot = self.root / "peer-snapshot"
        MERGE.export_home(self.right, snapshot)
        archive = self.root / "peer.tar.gz"
        MERGE.pack(snapshot, archive)
        def remote_command(peer, command, **keywords):
            if "--internal apply" in command:
                raise subprocess.CalledProcessError(1, command)
            if "stdout" in keywords:
                keywords["stdout"].write(archive.read_bytes())
            return SimpleNamespace(stdout=str(self.root / "remote-run") + "\n")
        args = SimpleNamespace(home=self.left, peer="peer-host", missing_only=False,
                               dry_run=False, update_existing=False)
        with mock.patch.object(MERGE, "ssh", side_effect=remote_command):
            with mock.patch.object(MERGE, "finalize_backups") as finalize:
                with self.assertRaises(subprocess.CalledProcessError):
                    MERGE.run_peer_sync(args)
        finalize.assert_not_called()
        self.assertEqual(list(self.left.rglob("success.json")), [])

    def test_successful_cleanup_removes_transfer_archives(self):
        make_home(self.left, FIRST, HEADER)
        old = self.successful_backup("20261021-120000-11111111")
        (old / "peer.tar.gz").write_bytes(b"preserve")
        self.successful_backup("20261021-130000-22222222")
        self.successful_backup("20261021-140000-33333333")
        result = MERGE.cleanup_backups(self.left)
        self.assertIn(old.name, result["removed"])
        self.assertFalse(old.exists())

    def test_cleanup_refuses_backup_root_symlink(self):
        self.left.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (self.left / "session-merge-backups").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(MERGE.MergeError, "symlink"):
            MERGE.cleanup_backups(self.left)

    def test_archive_rejects_parent_paths(self):
        archive = self.root / "unsafe.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            member = tarfile.TarInfo("../escape")
            member.size = 4
            bundle.addfile(member, io.BytesIO(b"test"))
        with self.assertRaisesRegex(MERGE.MergeError, "Unsafe archive"):
            MERGE.unpack(archive, self.root / "received")

    def test_archive_rejects_links(self):
        archive = self.root / "link.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            member = tarfile.TarInfo("snapshot/link")
            member.type = tarfile.SYMTYPE
            member.linkname = "/tmp"
            bundle.addfile(member)
        with self.assertRaisesRegex(MERGE.MergeError, "Unsafe archive"):
            MERGE.unpack(archive, self.root / "received")


if __name__ == "__main__":
    unittest.main()
