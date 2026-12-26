#!/usr/bin/env python3
"""Exchange Codex sessions with an SSH peer. Keep each SQLite database local.

Run here: python3 <this-skill-directory>/scripts/merge-sessions.py --peer <ssh-alias>
Preview: add --dry-run.
Use --interactive to confirm shared transcript updates and active-process overrides.
Split histories must agree across all transcript parts before an extension.
Successful runs remove their temporary backup sets on each machine.
Failed and unverified runs remain available for review.
"""

import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import uuid
from itertools import zip_longest
from pathlib import Path


DATABASES = ("state_5.sqlite", "thread_history_1.sqlite")
PENDING = ".session-merge-pending.json"
ARCHIVE_ROOTS = {"local.tar.gz": "original", "original.tar.gz": "original",
                 "peer.tar.gz": "peer/snapshot", "incoming.tar.gz": "received/snapshot"}
UUID_PATTERN = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
STATE_TABLES = (
    "thread_dynamic_tools", "thread_attachments", "guardian_review_feedback",
    "thread_read_receipts",
)


class MergeError(RuntimeError):
    """A merge cannot proceed without risking session history."""


def announce(message):
    print(message, file=sys.stderr, flush=True)


def fingerprint(path):
    digest = hashlib.sha256()
    length = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            length += len(block)
    return {"sha256": digest.hexdigest(), "size": length}


def read_database(path):
    # SQLite must be able to initialize WAL sidecars for a live database.
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=30)
    connection.execute("PRAGMA query_only=ON")
    connection.row_factory = sqlite3.Row
    return connection


def backup_database(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(read_database(source)) as original:
        with contextlib.closing(sqlite3.connect(destination)) as backup:
            original.backup(backup)
            verdict = backup.execute("PRAGMA quick_check").fetchone()[0]
            if verdict != "ok":
                raise MergeError(f"Invalid SQLite snapshot: {source.name}: {verdict}")


def export_home(home, destination, only_ids=None):
    destination.mkdir(parents=True, exist_ok=False)
    for name in DATABASES:
        backup_database(home / name, destination / name)
    inventory = {}
    for directory in ("sessions", "archived_sessions"):
        for path in sorted((home / directory).rglob("*.jsonl")):
            capture_transcript(home, destination, path, inventory, only_ids)
    sessions = select_current_transcripts(destination, inventory)
    with contextlib.closing(read_database(destination / DATABASES[0])) as state:
        indexed_ids = {row[0] for row in state.execute("SELECT id FROM threads")}
    considered = indexed_ids if only_ids is None else indexed_ids & only_ids
    missing = sorted(considered - set(sessions))
    unindexed = sorted(set(sessions) - indexed_ids)
    manifest = {"home": str(home), "sessions": sessions,
                "indexed_without_transcript": missing, "transcripts_without_index": unindexed}
    if missing:
        announce(f"Preserve {len(missing)} index entries without captured transcripts in the backup.")
    if unindexed:
        announce(f"Copy {len(unindexed)} unindexed transcripts; Codex can scan them later.")
    (destination / "manifest.json").write_text(json.dumps(manifest))
    return manifest


def capture_transcript(home, destination, path, inventory, only_ids=None):
    if ".sync-conflict-" in path.name:
        raise MergeError(f"Resolve transcript conflict first: {path}")
    session_id = transcript_id(path)
    if session_id is None:
        announce(f"Keep non-session probe local: {path}")
        return
    if only_ids is not None and session_id not in only_ids:
        return
    relative = path.relative_to(home)
    if path.is_symlink():
        raise MergeError(f"Refusing transcript symlink: {path}")
    captured = destination / relative
    captured.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, captured)
    with captured.open("rb+") as stream:
        stream.seek(0, os.SEEK_END)
        length = stream.tell()
        if length:
            stream.seek(-1, os.SEEK_END)
            if stream.read(1) != b"\n":
                raise MergeError(f"Transcript has an incomplete final record; retry: {path}")
    inventory.setdefault(session_id, []).append({"path": str(relative), **fingerprint(captured)})


def transcript_id(path):
    with path.open("rb") as stream:
        first = json.loads(stream.readline())
    session_id = first.get("payload", {}).get("id", "")
    if isinstance(session_id, str) and UUID_PATTERN.fullmatch(session_id):
        return session_id
    match = UUID_PATTERN.search(path.name)
    return match.group() if match else None


def session_inventory(home):
    identifiers = set()
    for directory in ("sessions", "archived_sessions"):
        for path in (home / directory).rglob("*.jsonl"):
            if ".sync-conflict-" in path.name:
                raise MergeError(f"Resolve transcript conflict first: {path}")
            session_id = transcript_id(path)
            if session_id is not None:
                identifiers.add(session_id)
    return identifiers


def select_current_transcripts(destination, inventory):
    with contextlib.closing(read_database(destination / DATABASES[0])) as state:
        indexed = {row["id"]: row["rollout_path"] for row in state.execute("SELECT id,rollout_path FROM threads")}
    sessions = {}
    for session_id, entries in inventory.items():
        current = choose_current(session_id, entries, indexed.get(session_id))
        sessions[session_id] = {**current, "files": entries}
    return sessions


def choose_current(session_id, entries, indexed_path):
    if len(entries) == 1:
        return entries[0]
    matches = [entry for entry in entries if indexed_path and indexed_path.endswith("/" + entry["path"])]
    if len(matches) != 1:
        raise MergeError(f"Cannot identify the current transcript for {session_id}")
    return matches[0]


def read_manifest(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    entries = [item for session in manifest["sessions"].values() for item in session["files"]]
    for entry in entries:
        relative = Path(entry["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise MergeError("Unsafe transcript path in manifest")
        if relative.parts[0] not in ("sessions", "archived_sessions"):
            raise MergeError("Transcript path is outside the session folders")
    return manifest


def is_prefix(shorter, longer):
    with shorter.open("rb") as prefix, longer.open("rb") as complete:
        for block in iter(lambda: prefix.read(1024 * 1024), b""):
            if complete.read(len(block)) != block:
                return False
    return True


def make_plan(baseline, incoming, update_existing=False, prefer_newer=False):
    original = read_manifest(baseline)["sessions"]
    received = read_manifest(incoming)["sessions"]
    plan = {"new": [], "extend": [], "unchanged": 0, "keep_longer": 0}
    if prefer_newer:
        plan.update(replace=[], keep_newer=0)
    conflicts = {}
    for session_id, entry in received.items():
        classify_session(session_id, entry, original, baseline, incoming, plan, conflicts, prefer_newer)
    if conflicts:
        report = write_conflict_reports(baseline, incoming, conflicts)
        raise MergeError("Session histories diverge:\n" + "\n".join(conflicts)
                         + f"\nCause and proposed fix: {report}")
    if session_updates(plan) and not update_existing:
        description = "updated" if plan.get("replace") else "longer"
        raise MergeError(
            f"{len(session_updates(plan))} existing sessions need {description} transcripts. "
            "Close Codex on both machines, then use --update-existing.\n"
            + "\n".join(plan["extend"])
        )
    return plan


def compare_part(baseline, incoming, old, new):
    """Return the direction of a strict extension, or a conflict for incomparable parts."""
    if old["sha256"] == new["sha256"]:
        return "unchanged"
    left, right = baseline / old["path"], incoming / new["path"]
    if old["size"] < new["size"] and is_prefix(left, right):
        return "extend"
    if old["size"] > new["size"] and is_prefix(right, left):
        return "keep_longer"
    return "conflict"


def classify_session(session_id, entry, original, baseline, incoming, plan, conflicts, prefer_newer=False):
    previous = original.get(session_id)
    if previous is None:
        plan["new"].append(session_id)
        return
    before = {part["path"]: part for part in previous["files"]}
    after = {part["path"]: part for part in entry["files"]}
    split = len(before) > 1 or len(after) > 1
    if split:
        parts = [(before[path], after[path]) for path in sorted(before.keys() & after.keys())]
    else:
        parts = [(previous, entry)]
    changed = [(old, new, compare_part(baseline, incoming, old, new))
               for old, new in parts if old["sha256"] != new["sha256"]]
    directions = {direction for _, _, direction in changed}
    # A rollover can append a new current part to an intact earlier history.
    # A missing side file with the same current part has no proof of lineage.
    layout_changed = split and (before.keys() != after.keys() or previous["path"] != entry["path"])
    if layout_changed:
        if before.keys() < after.keys() and entry["path"] not in before:
            directions.add("extend")
        elif after.keys() < before.keys() and previous["path"] not in after:
            directions.add("keep_longer")
        else:
            directions.add("conflict")
    if not directions:
        plan["unchanged"] += 1
    elif directions == {"extend"}:
        plan["extend"].append(session_id)
    elif directions == {"keep_longer"}:
        plan["keep_longer"] += 1
    else:
        # After a rollover one side's current file can be the other's earlier
        # part. Only compare timestamps when both sides agree on the layout
        # and the shared current part is the sole disagreement.
        can_choose = not split or (
            not layout_changed and all(old["path"] == previous["path"] for old, _, _ in changed)
        )
        if (prefer_newer and can_choose
                and choose_newer_history(session_id, baseline / previous["path"], incoming / entry["path"], plan)):
            return
        pairs = [(old, new) for old, new, direction in changed if direction == "conflict"]
        if not pairs:
            pairs = [(old, new) for old, new, _ in changed] or [(previous, entry)]
        conflicts[session_id] = (pairs, sorted(before.keys() ^ after.keys()) if split else [])


def session_updates(plan):
    return plan["extend"] + plan.get("replace", [])


def latest_record_time(path):
    latest = None
    with path.open("rb") as stream:
        for line in stream:
            record = json.loads(line)
            timestamp = record.get("timestamp")
            if timestamp:
                latest = newer_record_time(latest, timestamp)
    return latest


def newer_record_time(previous, timestamp):
    current = datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if current.tzinfo is None:
        raise MergeError("Transcript timestamps require a timezone")
    return current if previous is None or current > previous else previous


def choose_newer_history(session_id, baseline, incoming, plan):
    previous = latest_record_time(baseline)
    received = latest_record_time(incoming)
    if previous is None or received is None or previous == received:
        return False
    if received > previous:
        plan["replace"].append(session_id)
    else:
        plan["keep_newer"] += 1
    return True


def compare_records(baseline, incoming):
    evidence = {"shared_records": 0, "baseline_records_after_prefix": 0,
                "incoming_records_after_prefix": 0, "first_different_record": None}
    with baseline.open("rb") as original, incoming.open("rb") as received:
        for ordinal, pair in enumerate(zip_longest(original, received), 1):
            left, right = pair
            if evidence["first_different_record"] is None and left == right:
                evidence["shared_records"] += 1
                continue
            if evidence["first_different_record"] is None:
                evidence["first_different_record"] = ordinal
            evidence["baseline_records_after_prefix"] += int(left is not None)
            evidence["incoming_records_after_prefix"] += int(right is not None)
    return evidence


def has_history_base(path):
    with path.open("rb") as stream:
        first = json.loads(stream.readline())
    return bool(first.get("payload", {}).get("history_base"))


def explain_conflict(session_id, baseline, incoming, original, received):
    left = baseline / original["path"]
    right = incoming / received["path"]
    evidence = compare_records(left, right)
    cause, possible = conflict_cause(left, right, evidence)
    return {
        "session_id": session_id, "baseline_snapshot": str(left), "incoming_snapshot": str(right),
        "baseline_fingerprint": {key: original[key] for key in ("size", "sha256")},
        "incoming_fingerprint": {key: received[key] for key in ("size", "sha256")},
        "evidence": evidence, "cause": cause, "possible_cause": possible,
        "proposed_fix": [
            "Close Codex on both machines before any repair.",
            "Keep both snapshot files and their related database records.",
            "Review both snapshots in isolated Codex homes.",
            "Fork each preserved history through Codex into separate sessions with different IDs.",
            "Choose one preserved session to continue, then run the merge again.",
        ],
    }


def conflict_cause(left, right, evidence):
    if has_history_base(left) or has_history_base(right):
        return ("A current transcript contains a history_base reference.",
                "Codex may have created a rollover or split history. Review its lineage before any repair.")
    if evidence["shared_records"] == 0:
        return ("The files differ from the first record.",
                "Rewritten metadata or separate histories may explain this. The snapshots cannot establish which process wrote them.")
    return ("Both files contain records after a shared prefix; neither file contains the other.",
            "The same session may have continued separately, or a process may have rewritten its transcript.")


def write_conflict_reports(baseline, incoming, identifiers):
    conflicts = []
    for identifier, (pairs, unmatched) in identifiers.items():
        for old, new in pairs:
            detail = explain_conflict(identifier, baseline, incoming, old, new)
            if unmatched or old["sha256"] == new["sha256"] or not all(
                    detail["evidence"][key] for key in ("baseline_records_after_prefix", "incoming_records_after_prefix")):
                detail["cause"] = "The split histories lack one consistent direction of extension."
                detail["possible_cause"] = "A part may be missing, or the parts may have advanced separately."
                detail["unmatched_paths"] = unmatched
            conflicts.append(detail)
    report = {"stage": "planning", "conflicts": conflicts}
    destination = baseline.parent
    (destination / "conflicts.json").write_text(json.dumps(report, indent=2) + "\n")
    markdown = ["# Session conflicts", "", "This plan stops before import. Both snapshots remain available.",
                "", "Possible causes are inferences. The files do not identify the writers.", ""]
    for conflict in conflicts:
        markdown.extend(format_conflict(conflict))
    path = destination / "conflicts.md"
    path.write_text("\n".join(markdown) + "\n")
    return path


def format_conflict(conflict):
    evidence = conflict["evidence"]
    lines = [f"## {conflict['session_id']}", "", f"Cause: {conflict['cause']}",
             "", f"Possible cause: {conflict['possible_cause']}", "",
             f"Shared records: {evidence['shared_records']}", "",
             f"First different record: {evidence['first_different_record']}", "",
             f"Baseline records after the prefix: {evidence['baseline_records_after_prefix']}", "",
             f"Incoming records after the prefix: {evidence['incoming_records_after_prefix']}", "",
             f"Baseline snapshot: `{conflict['baseline_snapshot']}`", "",
             f"Incoming snapshot: `{conflict['incoming_snapshot']}`", "", "Proposed fix:", ""]
    if conflict.get("unmatched_paths"):
        lines[2:2] = ["Unmatched parts: " + ", ".join(conflict["unmatched_paths"]), ""]
    lines.extend(f"{index}. {step}" for index, step in enumerate(conflict["proposed_fix"], 1))
    return lines + [""]


def quoted(identifier):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", identifier):
        raise MergeError(f"Unsafe SQLite identifier: {identifier}")
    return '"' + identifier + '"'


def table_names(connection):
    return {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )}


def columns(connection, table):
    return [tuple(row) for row in connection.execute(f"PRAGMA table_info({quoted(table)})")]


def validate_schema(target, source):
    target_tables = table_names(target)
    for table in table_names(source):
        if table not in target_tables or columns(target, table) != columns(source, table):
            raise MergeError(f"SQLite schema differs for {table}; use matching Codex versions")


def validate_database_files(home, incoming):
    for name in DATABASES:
        with contextlib.closing(read_database(home / name)) as target:
            with contextlib.closing(read_database(incoming / name)) as source:
                validate_schema(target, source)


def rows_for(connection, table, field, value):
    return connection.execute(
        f"SELECT * FROM {quoted(table)} WHERE {quoted(field)}=?", (value,)
    ).fetchall()


def insert_rows(connection, table, rows, ignore=False):
    if not rows:
        return
    names = list(rows[0].keys())
    field_list = ",".join(quoted(name) for name in names)
    placeholders = ",".join("?" for _ in names)
    action = "INSERT OR IGNORE" if ignore else "INSERT"
    connection.executemany(
        f"{action} INTO {quoted(table)} ({field_list}) VALUES ({placeholders})",
        [tuple(row[name] for name in names) for row in rows],
    )


def import_parent(target, source, table, parent_id):
    if not parent_id or table not in table_names(source):
        return
    existing = rows_for(target, table, "id", parent_id)
    if existing:
        return
    insert_rows(target, table, rows_for(source, table, "id", parent_id))
    if table == "projects" and "project_roots" in table_names(source):
        insert_rows(target, "project_roots", rows_for(source, "project_roots", "project_id", parent_id))


def import_thread(target, source, session_id, path, replace):
    records = rows_for(source, "threads", "id", session_id)
    if not records:
        return False
    record = dict(records[0])
    import_parent(target, source, "projects", record.get("project_id"))
    import_parent(target, source, "thread_sections", record.get("thread_section_id"))
    record["rollout_path"] = str(path)
    if replace and rows_for(target, "threads", "id", session_id):
        assignments = ",".join(f"{quoted(name)}=?" for name in record if name != "id")
        target.execute(f"UPDATE threads SET {assignments} WHERE id=?",
                       [value for name, value in record.items() if name != "id"] + [session_id])
    else:
        insert_rows(target, "threads", [record])
    for table in STATE_TABLES:
        copy_thread_table(target, source, table, session_id, replace)
    return True


def copy_thread_table(target, source, table, session_id, replace):
    if table not in table_names(source):
        return
    if "thread_id" not in {column[1] for column in columns(source, table)}:
        raise MergeError(f"Unsupported session table schema: {table}")
    if replace:
        target.execute(f"DELETE FROM {quoted(table)} WHERE thread_id=?", (session_id,))
    insert_rows(target, table, rows_for(source, table, "thread_id", session_id))


def check_target(home, baseline, incoming, plan, state):
    original = read_manifest(baseline)["sessions"]
    received = read_manifest(incoming)["sessions"]
    with contextlib.closing(read_database(baseline / DATABASES[0])) as snapshot:
        for session_id in plan["new"]:
            if rows_for(state, "threads", "id", session_id):
                raise MergeError(f"Target session appeared after snapshot: {session_id}")
            check_new_transcripts(home, received[session_id])
        for session_id in session_updates(plan):
            check_existing(home, original[session_id], session_id, snapshot, state)
            known = {part["path"] for part in original[session_id]["files"]}
            for part in received[session_id]["files"]:
                if part["path"] not in known and (home / part["path"]).exists():
                    raise MergeError(f"Target transcript appeared after snapshot: {part['path']}")


def check_new_transcripts(home, entry):
    for transcript in entry["files"]:
        if (home / transcript["path"]).exists():
            raise MergeError(f"Target transcript appeared after snapshot: {transcript['path']}")


def check_existing(home, entry, session_id, snapshot, state):
    for transcript in entry["files"]:
        path = home / transcript["path"]
        if not path.is_file() or fingerprint(path)["sha256"] != transcript["sha256"]:
            raise MergeError(f"Target transcript changed after snapshot: {session_id}")
    previous = [dict(row) for row in rows_for(snapshot, "threads", "id", session_id)]
    current = [dict(row) for row in rows_for(state, "threads", "id", session_id)]
    if previous != current:
        raise MergeError(f"Target session changed after snapshot: {session_id}")


def codex_processes():
    completed = subprocess.run(["ps", "-axo", "pid=,comm="], check=True, capture_output=True, text=True)
    found = []
    for line in completed.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) == 2 and Path(fields[1]).name.lower() in ("codex", "codex-cli"):
            found.append(fields[0])
    return found


@contextlib.contextmanager
def import_lock(home):
    # Peer helpers run in separate processes, outside the initiating machine's lock.
    with (home / ".session-merge-import.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def sync_directory(directory):
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def record_phase(home, journal, phase):
    journal["phase"] = phase
    temporary = home / (PENDING + ".tmp-" + uuid.uuid4().hex)
    try:
        with temporary.open("x") as stream:
            json.dump(journal, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, home / PENDING)
        sync_directory(home)
    finally:
        temporary.unlink(missing_ok=True)


def clear_pending(home):
    (home / PENDING).unlink()
    sync_directory(home)


def selected_digest(connection, tables, selected):
    # Hash only this import's rows. Another session may have advanced since the crash.
    digest = hashlib.sha256()
    for table, field in sorted(tables.items()):
        for session_id in selected:
            rows = rows_for(connection, table, field, session_id)
            records = sorted(repr(tuple(row)) for row in rows)
            digest.update(repr((table, session_id, records)).encode())
    return digest.hexdigest()


def database_digests(connections, journal):
    return [selected_digest(db, tables, journal["selected"])
            for db, tables in zip(connections, journal["tables"])]


def transcript_hash(path):
    if path.is_symlink():
        raise MergeError(f"Refusing transcript symlink: {path}")
    return fingerprint(path)["sha256"] if path.exists() else None


def durable_copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    with destination.open("rb") as stream:
        os.fsync(stream.fileno())
    sync_directory(destination.parent)


def stage_transcripts(home, baseline, incoming, backup, selected):
    original = read_manifest(baseline)["sessions"]
    incoming_sessions = read_manifest(incoming)["sessions"]
    changes = {}
    for session_id in selected:
        previous = {item["path"]: item["sha256"] for item in original.get(session_id, {}).get("files", [])}
        for part in incoming_sessions[session_id]["files"]:
            relative = part["path"]
            old, new = previous.get(relative), part["sha256"]
            if old == new:
                continue
            if relative in changes or transcript_hash(home / relative) != old:
                raise MergeError(f"Target transcript changed after snapshot: {relative}")
            if old is not None:
                copy = backup / "transcripts" / relative
                durable_copy(home / relative, copy)
                if transcript_hash(copy) != old:
                    raise MergeError(f"Target transcript changed during backup: {relative}")
            changes[relative] = [old, new]
    return changes


def publish_transcript(home, source, relative, old, new):
    destination = home / relative
    temporary = destination.with_name(destination.name + ".merge-" + uuid.uuid4().hex)
    try:
        durable_copy(source, temporary)
        if transcript_hash(temporary) != new or transcript_hash(destination) != old:
            raise MergeError(f"Transcript changed during import: {relative}")
        if old is None:
            os.link(temporary, destination)
        else:
            os.replace(temporary, destination)
        sync_directory(destination.parent)
    finally:
        temporary.unlink(missing_ok=True)


def recover_pending(home):
    marker = home / PENDING
    if not marker.exists():
        return
    journal = json.loads(marker.read_text())
    backup = Path(journal["backup"])
    with contextlib.ExitStack() as stack:
        targets = open_targets(home, stack)
        current = database_digests(targets, journal)
        before, after = journal["before"], journal["after"]
        # A crash can fall after a commit but before its phase record.
        finished = current == after and (current[0] != before[0] or journal["phase"] == "committed")
        if not finished and (current[0] != before[0] or current[1] not in (before[1], after[1])):
            raise MergeError(f"Selected database rows changed since interruption. Inspect {backup}")
        restore = []
        for relative, (old, new) in journal["files"].items():
            parts = Path(relative).parts
            if not parts or parts[0] not in ("sessions", "archived_sessions") or ".." in parts:
                raise MergeError("Unsafe transcript path in recovery record")
            live = transcript_hash(home / relative)
            if live not in (old, new) or (finished and live != new):
                raise MergeError(f"Transcript changed since interruption: {relative}. Inspect {backup}")
            if not finished and live == new:
                saved = backup / "transcripts" / relative
                if old is not None and transcript_hash(saved) != old:
                    raise MergeError(f"Missing or damaged rollback transcript: {saved}")
                restore.append((relative, saved, old, new))
        if not finished and current[1] != before[1]:
            history = stack.enter_context(contextlib.closing(read_database(backup / DATABASES[1])))
            for table in journal["tables"][1]:
                for session_id in journal["selected"]:
                    copy_thread_table(targets[1], history, table, session_id, replace=True)
            if database_digests(targets, journal) != before:
                raise MergeError(f"History rollback verification failed. Inspect {backup}")
            check_integrity(targets)
            targets[1].commit()
        for relative, saved, old, new in restore:
            if old is None:
                if transcript_hash(home / relative) != new:
                    raise MergeError(f"Transcript changed during recovery: {relative}")
                (home / relative).unlink()
                sync_directory((home / relative).parent)
            else:
                publish_transcript(home, saved, relative, new, old)
        clear_pending(home)
    action = "Verified" if finished else "Rolled back"
    announce(f"{action} interrupted import. Backups: {backup}")


def recover_before_sync(home, dry_run):
    with import_lock(home):
        if dry_run and (home / PENDING).exists():
            raise MergeError("An interrupted import needs recovery. Run a normal sync before previewing.")
        recover_pending(home)


def open_targets(home, stack):
    targets = []
    for name in DATABASES:
        connection = stack.enter_context(contextlib.closing(sqlite3.connect(home / name, timeout=60)))
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN IMMEDIATE")
        targets.append(connection)
    return targets


def apply_merge(home, baseline, incoming, backup, update_existing=False, allow_running=False, prefer_newer=False):
    with import_lock(home):
        recover_pending(home)
        try:
            return import_sessions(home, baseline, incoming, backup, update_existing, allow_running, prefer_newer)
        except BaseException:
            # Closing the connections rolled back any transaction that had not committed.
            recover_pending(home)
            raise


def import_sessions(home, baseline, incoming, backup, update_existing, allow_running, prefer_newer):
    plan = make_plan(baseline, incoming, update_existing, prefer_newer)
    if session_updates(plan) and not allow_running and codex_processes():
        raise MergeError("Close running Codex processes before updating existing sessions")
    selected = plan["new"] + session_updates(plan)
    if not selected:
        return {"imported": 0, "extended": 0, "unchanged": plan["unchanged"]}
    backup.mkdir(parents=True, exist_ok=True)
    with contextlib.ExitStack() as stack:
        sources = [stack.enter_context(contextlib.closing(read_database(incoming / name))) for name in DATABASES]
        targets = open_targets(home, stack)
        for name, target, source in zip(DATABASES, targets, sources):
            validate_schema(target, source)
            backup_database(home / name, backup / name)
        check_target(home, baseline, incoming, plan, targets[0])
        state = {"threads": "id"}
        state.update({table: "thread_id" for table in STATE_TABLES if table in table_names(sources[0])})
        if "thread_spawn_edges" in table_names(sources[0]):
            state["thread_spawn_edges"] = "child_thread_id"
        history = {table: "thread_id" for table in table_names(sources[1]) - {"_sqlx_migrations"}}
        journal = {"backup": str(backup.resolve()), "selected": selected, "tables": [state, history]}
        journal["before"] = database_digests(targets, journal)
        count = import_selected(home, incoming, plan, sources, targets, history)
        check_integrity(targets)
        journal["after"] = database_digests(targets, journal)
        journal["files"] = stage_transcripts(home, baseline, incoming, backup, selected)
        record_phase(home, journal, "prepared")
        for relative, (old, new) in journal["files"].items():
            publish_transcript(home, incoming / relative, relative, old, new)
        record_phase(home, journal, "published")
        targets[1].commit()
        record_phase(home, journal, "history")
        targets[0].commit()
        record_phase(home, journal, "committed")
        clear_pending(home)
    result = {"imported": len(plan["new"]), "extended": len(plan["extend"]),
              "indexed": count, "backup": str(backup)}
    if prefer_newer:
        result["replaced"] = len(plan["replace"])
    return result


def import_selected(home, incoming, plan, sources, targets, history):
    received = read_manifest(incoming)["sessions"]
    count = 0
    for session_id in plan["new"] + session_updates(plan):
        path = home / received[session_id]["path"]
        replace = session_id in session_updates(plan)
        if not import_thread(targets[0], sources[0], session_id, path, replace):
            continue  # Unindexed transcripts transfer without orphan history rows.
        count += 1
        for table in history:
            copy_thread_table(targets[1], sources[1], table, session_id, replace)
        copy_spawn_edge(targets[0], sources[0], session_id)
    return count


def copy_spawn_edge(target, source, session_id):
    if "thread_spawn_edges" in table_names(source):
        insert_rows(target, "thread_spawn_edges",
                    rows_for(source, "thread_spawn_edges", "child_thread_id", session_id), ignore=True)


def check_integrity(connections):
    for connection in connections:
        verdict = connection.execute("PRAGMA quick_check").fetchone()[0]
        if verdict != "ok":
            raise MergeError(f"SQLite integrity check failed: {verdict}")


def pack(directory, archive):
    with tarfile.open(archive, "w:gz", compresslevel=1) as bundle:
        bundle.add(directory, arcname="snapshot")


def unpack(archive, directory):
    directory.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as bundle:
        members = bundle.getmembers()
        for member in members:
            path = Path(member.name)
            if path.is_absolute() or ".." in path.parts or not (member.isdir() or member.isfile()):
                raise MergeError("Unsafe archive entry")
            if not (directory / path).resolve().is_relative_to(directory.resolve()):
                raise MergeError("Archive path escapes the destination")
        # Older Python versions lack extraction filters; only checked files enter here.
        bundle.extractall(directory, members=members)
    return directory / "snapshot"


def ssh(peer, command, **kwargs):
    return subprocess.run(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ClearAllForwardings=yes",
         "-o", "ConnectTimeout=15", peer, command], check=True, **kwargs,
    )


def remote_command(helper, *arguments):
    return shlex.join(["python3", str(helper), *map(str, arguments)])


def mark_success(workspace):
    snapshot = workspace / "original"
    required = [snapshot / name for name in (*DATABASES, "manifest.json")]
    if workspace.is_symlink() or not all(path.is_file() for path in required):
        raise MergeError("Cannot mark success without complete database snapshots")
    marker = {"status": "success", "run_id": workspace.name,
              "completed_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    temporary = workspace / "success.json.tmp"
    temporary.write_text(json.dumps(marker, indent=2) + "\n")
    os.replace(temporary, workspace / "success.json")


def successful_backups(root):
    successful = []
    for folder in root.iterdir():
        if folder.is_symlink() or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", folder.name):
            continue
        marker = folder / "success.json"
        if not folder.is_dir() or marker.is_symlink() or not marker.is_file():
            continue
        if valid_success_marker(marker, folder.name):
            successful.append(folder)
    return sorted(successful, key=lambda path: path.name, reverse=True)


def valid_success_marker(marker, run_id):
    try:
        record = json.loads(marker.read_text())
    except (OSError, ValueError):
        return False
    return isinstance(record, dict) and record.get("status") == "success" and record.get("run_id") == run_id


def transcript_is_covered(path, home):
    if path.is_symlink():
        return False
    parts = path.parts
    positions = [index for index, part in enumerate(parts) if part in ("sessions", "archived_sessions")]
    if not positions:
        return False
    relative = Path(*parts[positions[-1]:])
    alternate = "archived_sessions" if relative.parts[0] == "sessions" else "sessions"
    candidates = [home / relative, home / alternate / Path(*relative.parts[1:])]
    return any(candidate.is_file() and is_prefix(path, candidate) for candidate in candidates)


def backup_requires_retention(folder, home):
    for archive, snapshot in ARCHIVE_ROOTS.items():
        if (folder / archive).exists() and not (folder / snapshot / "manifest.json").is_file():
            return True
    return any(not transcript_is_covered(path, home) for path in folder.rglob("*.jsonl"))


def cleanup_backups(home, keep=0):
    root = home / "session-merge-backups"
    result = {"removed": [], "preserved": [], "errors": []}
    if root.is_symlink():
        raise MergeError("Refusing a backup root that is a symlink")
    if not root.is_dir():
        return result
    if keep < 0:
        raise MergeError("Backup retention cannot be negative")
    for folder in successful_backups(root)[keep:]:
        remove_successful_backup(folder, result)
    cleanup_recovered_backups(root, home, result)
    return result


def cleanup_recovered_backups(root, home, result):
    for folder in sorted(root.iterdir()):
        marker = folder / "success.json"
        if (folder.is_symlink() or not folder.is_dir() or marker.exists() or marker.is_symlink()
                or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", folder.name)):
            continue
        remove_recovered_backup(folder, home, result)


def completed_conflict_failure(folder):
    paths = [folder / name for name in ("conflicts.json", "conflicts.md")]
    if not all(path.is_file() and not path.is_symlink() and path.stat().st_size for path in paths):
        return False
    try:
        report = json.loads(paths[0].read_text())
    except (OSError, ValueError):
        return False
    return (isinstance(report, dict) and report.get("stage") == "planning"
            and isinstance(report.get("conflicts"), list) and bool(report["conflicts"]))


def known_run_artifacts(folder):
    root_names = {"original", "peer", "received", "before-import", "local.tar.gz", "peer.tar.gz",
                  "original.tar.gz", "incoming.tar.gz", "plans.json", "conflicts.json", "conflicts.md",
                  "merge-sessions.py", ".DS_Store"}
    database_names = {name + suffix for name in DATABASES for suffix in ("", "-wal", "-shm")}
    if any(path.name not in root_names for path in folder.iterdir()):
        return False
    for path in folder.rglob("*"):
        if path.is_symlink():
            return False
        if path.is_dir() or path.parent == folder:
            continue
        if path.name in database_names | {"manifest.json", ".DS_Store"}:
            continue
        if path.suffix == ".jsonl" and any(part in ("sessions", "archived_sessions") for part in path.parts):
            continue
        return False
    return True


def complete_run_snapshots(folder):
    snapshots = {folder / "original"}
    snapshots.update(folder / snapshot for archive, snapshot in ARCHIVE_ROOTS.items() if (folder / archive).exists())
    return all(complete_snapshot(snapshot) for snapshot in snapshots)


def complete_snapshot(snapshot):
    required = [snapshot / name for name in (*DATABASES, "manifest.json")]
    if snapshot.is_symlink() or not all(path.is_file() and not path.is_symlink() and path.stat().st_size for path in required):
        return False
    try:
        manifest = read_manifest(snapshot)
        entries = [entry for session in manifest["sessions"].values() for entry in session["files"]]
        return all((snapshot / entry["path"]).is_file()
                   and fingerprint(snapshot / entry["path"]) == {"sha256": entry["sha256"], "size": entry["size"]}
                   for entry in entries)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, MergeError):
        return False


def remove_recovered_backup(folder, home, result):
    try:
        if (not completed_conflict_failure(folder) or not known_run_artifacts(folder)
                or not complete_run_snapshots(folder) or backup_requires_retention(folder, home)):
            result["preserved"].append(folder.name)
            return
        shutil.rmtree(folder)
        result["removed"].append(folder.name)
    except OSError as error:
        result["errors"].append(f"{folder.name}: {error}")


def remove_successful_backup(folder, result):
    try:
        shutil.rmtree(folder)
        result["removed"].append(folder.name)
    except OSError as error:
        result["errors"].append(f"{folder.name}: {error}")


def discard_empty_run(workspace):
    if workspace.is_symlink() or not workspace.is_dir():
        raise MergeError("Refusing an unexpected scratch workspace")
    entries = list(workspace.iterdir())
    if any(path.name != "merge-sessions.py" or not path.is_file() or path.is_symlink() for path in entries):
        raise MergeError("Refusing to remove unexpected scratch contents")
    for path in entries:
        path.unlink()
    workspace.rmdir()


def discard_run(workspace, home):
    root = home / "session-merge-backups"
    if (root.is_symlink() or workspace.is_symlink() or not workspace.is_dir()
            or workspace.parent != root or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", workspace.name)):
        raise MergeError("Refusing an unexpected scratch workspace")
    plan = workspace / "plans.json"
    if plan.is_file():
        destination = home / "last-session-sync-plan.json"
        if plan.is_symlink() or destination.is_symlink():
            raise MergeError("Refusing a preview report symlink")
        destination.write_bytes(plan.read_bytes())
        announce(f"Preview plan: {destination}")
    shutil.rmtree(workspace)


def finalize_backups(args, workspace, remote_root, helper, no_changes=False):
    if args.dry_run:
        ssh(args.peer, remote_command(helper, "--internal", "discard-run", "--directory", remote_root))
        discard_run(workspace, args.home)
        return
    if no_changes:
        remote_arguments = ["--internal", "cleanup", "--directory", remote_root, "--discard-empty"]
        ssh(args.peer, remote_command(helper, *remote_arguments))
        discard_empty_run(workspace)
    else:
        mark_success(workspace)
        ssh(args.peer, remote_command(helper, "--internal", "mark-success", "--directory", remote_root))
        ssh(args.peer, remote_command(helper, "--internal", "cleanup", "--directory", remote_root))
    announce("Local backup cleanup: " + json.dumps(cleanup_backups(args.home)))


def run_peer_sync(args):
    args.prefer_newer = getattr(args, "prefer_newer", False)
    args.update_existing = args.update_existing or getattr(args, "interactive", False) or args.prefer_newer
    args.allow_running = getattr(args, "allow_running", False)
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", args.peer):
        raise MergeError("Use an SSH host alias without shell syntax")
    recover_before_sync(args.home, args.dry_run)
    run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    workspace = args.home / "session-merge-backups" / run_id
    workspace.mkdir(parents=True, mode=0o700)
    announce(f"Local backups: {workspace}")
    setup = "from pathlib import Path; import sys; root=Path.home()/'.codex'/'session-merge-backups'/sys.argv[1]; root.mkdir(parents=True,mode=448); print(root)"
    remote_root = Path(ssh(args.peer, shlex.join(["python3", "-c", setup, run_id]),
                           capture_output=True, text=True).stdout.strip())
    helper = remote_root / "merge-sessions.py"
    announce(f"Peer backups: {remote_root}")
    ssh(args.peer, f"umask 077; cat > {shlex.quote(str(helper))}",
        input=Path(__file__).read_bytes())
    recovery = ["--internal", "recover"]
    if args.dry_run:
        recovery.append("--dry-run")
    ssh(args.peer, remote_command(helper, *recovery))
    selected_local = selected_peer = None
    if args.missing_only:
        selected_local, selected_peer = select_missing_sessions(args, helper)
        if not selected_local and not selected_peer:
            announce("No missing sessions. Shared sessions remain unchanged.")
            finalize_backups(args, workspace, remote_root, helper, no_changes=True)
            return
    announce("Capture peer databases and transcripts.")
    export_arguments = ["--internal", "export", "--directory", remote_root / "original"]
    if selected_peer is not None:
        export_arguments.extend(["--only-ids", json.dumps(sorted(selected_peer))])
    ssh(args.peer, remote_command(helper, *export_arguments))
    announce("Capture local databases and transcripts.")
    export_home(args.home, workspace / "original", selected_local)
    local_bundle = workspace / "local.tar.gz"
    pack(workspace / "original", local_bundle)
    with (workspace / "peer.tar.gz").open("wb") as stream:
        ssh(args.peer, f"cat {shlex.quote(str(remote_root / 'original.tar.gz'))}", stdout=stream)
    peer_snapshot = unpack(workspace / "peer.tar.gz", workspace / "peer")
    local_plan = make_plan(workspace / "original", peer_snapshot, args.update_existing, args.prefer_newer)
    peer_plan = make_plan(peer_snapshot, workspace / "original", args.update_existing, args.prefer_newer)
    (workspace / "plans.json").write_text(json.dumps({"local": local_plan, "peer": peer_plan}))
    announce("Local plan: " + json.dumps(plan_summary(local_plan)))
    announce("Peer plan: " + json.dumps(plan_summary(peer_plan)))
    if args.dry_run:
        announce("Dry run complete. No live session records changed.")
        finalize_backups(args, workspace, remote_root, helper)
        return
    authorize_updates(args, helper, local_plan, peer_plan)
    with local_bundle.open("rb") as stream:
        ssh(args.peer, f"umask 077; cat > {shlex.quote(str(remote_root / 'incoming.tar.gz'))}", stdin=stream)
    preflight = ["--internal", "preflight", "--directory", remote_root]
    if args.update_existing:
        preflight.append("--update-existing")
    if args.prefer_newer:
        preflight.append("--prefer-newer")
    ssh(args.peer, remote_command(helper, *preflight))
    announce("Import missing peer sessions here.")
    result = apply_merge(args.home, workspace / "original", peer_snapshot,
                         workspace / "before-import", args.update_existing, args.allow_running, args.prefer_newer)
    announce("Local result: " + json.dumps(result))
    announce("Import local sessions on peer.")
    apply = ["--internal", "apply", "--directory", remote_root]
    if args.update_existing:
        apply.append("--update-existing")
    if args.allow_running:
        apply.append("--allow-running")
    if args.prefer_newer:
        apply.append("--prefer-newer")
    ssh(args.peer, remote_command(helper, *apply))
    finalize_backups(args, workspace, remote_root, helper)
    if args.missing_only:
        announce("Missing-session import complete. Shared sessions remain unchanged.")
    else:
        announce("Merge complete. Later changes to running sessions need another run.")


def select_missing_sessions(args, helper):
    local_ids = session_inventory(args.home)
    command = remote_command(helper, "--internal", "inventory")
    peer_ids = set(json.loads(ssh(args.peer, command, capture_output=True, text=True).stdout))
    local_missing = local_ids - peer_ids
    peer_missing = peer_ids - local_ids
    announce(f"Missing sessions: {len(peer_missing)} here, {len(local_missing)} on peer.")
    announce("Shared sessions remain unchanged while Codex is running.")
    return local_missing, peer_missing


def confirm(prompt, expected):
    try:
        answer = input(prompt).strip().lower()
    except EOFError as error:
        raise MergeError("Confirmation needs an interactive terminal") from error
    if answer not in expected:
        raise MergeError("Session update declined; no imports started")


def authorize_updates(args, helper, local_plan, peer_plan):
    if not session_updates(local_plan) and not session_updates(peer_plan):
        return
    if not getattr(args, "interactive", False):
        check_no_codex_on_either_machine(args.peer, helper)
        return
    if not sys.stdin.isatty():
        raise MergeError("Run codex-sync in an interactive terminal to confirm updates")
    for target, plan in (("here", local_plan), (args.peer, peer_plan)):
        for session_id in session_updates(plan):
            action = "Replace with newer history" if session_id in plan.get("replace", []) else "Extend session"
            announce(f"{action} {target}: {session_id}")
    confirm("Update these existing sessions? [y/N] ", {"y", "yes"})
    local_processes = codex_processes()
    command = remote_command(helper, "--internal", "processes")
    peer_processes = json.loads(ssh(args.peer, command, capture_output=True, text=True).stdout)
    if not local_processes and not peer_processes:
        return
    announce(f"Codex is running: {len(local_processes)} here, {len(peer_processes)} on {args.peer}.")
    announce("An active session can write during the merge. Its changes can conflict or remain on an old file.")
    announce("Backups and target-change checks remain enabled. Closing Codex first reduces this risk.")
    confirm("Type override to update while Codex is running: ", {"override"})
    args.allow_running = True


def check_no_codex_on_either_machine(peer, helper):
    if codex_processes():
        raise MergeError("Close Codex here before updating existing sessions")
    ssh(peer, remote_command(helper, "--internal", "check-idle"))


def plan_summary(plan):
    return {name: len(value) if isinstance(value, list) else value for name, value in plan.items()}


def internal_action(args):
    if args.internal == "recover":
        recover_before_sync(args.home, args.dry_run)
        return
    if args.internal == "discard-run":
        discard_run(args.directory, args.home)
        return
    if args.internal == "mark-success":
        mark_success(args.directory)
        return
    if args.internal == "cleanup":
        if args.discard_empty:
            discard_empty_run(args.directory)
        announce("Peer backup cleanup: " + json.dumps(cleanup_backups(args.home)))
        return
    if args.internal == "inventory":
        print(json.dumps(sorted(session_inventory(args.home))))
        return
    if args.internal == "processes":
        print(json.dumps(codex_processes()))
        return
    if args.internal == "check-idle":
        if codex_processes():
            raise MergeError("Close Codex on peer before updating existing sessions")
        return
    if args.internal == "export":
        selected = set(json.loads(args.only_ids)) if args.only_ids is not None else None
        manifest = export_home(args.home, args.directory, selected)
        pack(args.directory, args.directory.with_suffix(".tar.gz"))
        announce(f"Captured {len(manifest['sessions'])} peer transcripts.")
        return
    incoming = args.directory / "received" / "snapshot"
    if args.internal == "preflight":
        incoming = unpack(args.directory / "incoming.tar.gz", args.directory / "received")
        plan = make_plan(args.directory / "original", incoming, args.update_existing, args.prefer_newer)
        with contextlib.closing(read_database(args.home / DATABASES[0])) as state:
            check_target(args.home, args.directory / "original", incoming, plan, state)
        validate_database_files(args.home, incoming)
        announce("Peer preflight passed.")
        return
    result = apply_merge(args.home, args.directory / "original", incoming,
                         args.directory / "before-import", args.update_existing, args.allow_running, args.prefer_newer)
    announce("Peer result: " + json.dumps(result))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--peer", help="SSH alias of the other machine")
    parser.add_argument("--home", type=Path, default=Path.home() / ".codex")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--update-existing", action="store_true")
    parser.add_argument("--interactive", action="store_true", help="Ask before updating shared sessions and overriding active Codex processes")
    parser.add_argument("--prefer-newer", action="store_true", help="Replace divergent histories only when their record timestamps identify a newer version")
    parser.add_argument("--allow-running", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--missing-only", action="store_true", help="Import missing sessions without changing shared sessions")
    parser.add_argument("--internal", choices=("recover", "export", "preflight", "apply", "check-idle", "processes", "inventory", "mark-success", "cleanup", "discard-run"), help=argparse.SUPPRESS)
    parser.add_argument("--discard-empty", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--only-ids", help=argparse.SUPPRESS)
    parser.add_argument("--directory", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.home = args.home.expanduser().resolve()
    if not args.internal and not args.peer:
        parser.error("--peer is required: the SSH alias of the other machine")
    if args.missing_only and (args.update_existing or args.interactive or args.prefer_newer):
        parser.error("--missing-only cannot be combined with --update-existing, --interactive, or --prefer-newer")
    if args.allow_running and args.internal != "apply":
        parser.error("Active-process overrides require --interactive confirmation")
    try:
        if args.internal:
            internal_action(args)
            return 0
        lock_path = args.home / ".session-merge.lock"
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            run_peer_sync(args)
        return 0
    except (MergeError, OSError, sqlite3.Error, subprocess.SubprocessError, ValueError) as error:
        announce(f"Merge stopped: {error}")
        announce("Backups remain available. No conflict version is discarded.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
