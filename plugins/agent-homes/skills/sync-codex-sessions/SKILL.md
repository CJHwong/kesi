---
name: sync-codex-sessions
description: Sync Codex sessions with another machine over SSH, diagnose conflicting histories, and clean verified backups.
---

# Codex session sync

Use the bundled script when the user requests a session sync between their machines.
Run it from the primary workstation. Pass the SSH alias of the other machine as `--peer`.
The script uses Python's standard library and an existing `ssh` connection.

## Normal sync

```sh
python3 <this-skill-directory>/scripts/merge-sessions.py --peer <ssh-alias> --interactive --prefer-newer
```

The user's `codex-sync` shell alias runs this command.
It imports missing sessions in both directions and asks before extending shared sessions.
If Codex is active, it requires a second confirmation: type `override`.
Active writers can conflict with the merge or keep writing to an old file.
Backups and target-change checks remain enabled.
The alias uses the user's chosen policy: the newer history replaces the older history.
The script compares the latest record timestamp, with timezone support. Missing or equal timestamps still stop.
It captures active sessions at one point in time. Later messages need another sync.

For a preview, add `--dry-run`. A preview does not import records or clean old backups.
A completed preview removes its own snapshots on both machines.
Its latest plan stays in `~/.codex/last-session-sync-plan.json` on the calling machine.

## Existing sessions and conflicts

Read [the usage guide](references/usage.md) before updating shared sessions or investigating a failed run.

Use `--interactive` to confirm updates and explicitly override active Codex processes.
Without interactive mode, `--update-existing` requires closed Codex processes on both machines.
Do not stop active Codex processes merely to bypass this guard.
A split session extends only when all shared parts agree on the direction of the extension.
An earlier conflict stops the merge even when the current file is identical or longer.
The current file's timestamp cannot settle disagreements in an earlier part.
Without `--prefer-newer`, it stops on divergent histories.
Use `--prefer-newer` only when the user chooses newer-history replacement.
The replacement includes the session's related transcript files and database records.
It writes `conflicts.md` and `conflicts.json` with evidence, possible causes, and proposed repairs.
Possible causes are inferences. Do not present them as proven writer activity.
Preserve both histories during a repair. Do not concatenate transcripts or replace session identifiers with text substitutions.

## Storage and cleanup

SQLite databases remain local to each machine. Never copy a live database over its peer's database.
The script imports session records from SQLite snapshots and copies the associated transcripts.
After an interrupted import, a normal sync first checks the pending changes on each machine.
It restores incomplete imports and keeps completed ones. A preview stops if recovery is pending.
If the files or affected rows have changed independently, preserve the recovery record and backups for review.
Extra profiles that link their history to the base profile share it. Sync that history once.

Runtime data stays under `~/.codex/`. Backups stay under `~/.codex/session-merge-backups/` on each machine.
After both imports succeed, the script records success and removes all successful backup sets.
This includes rollback snapshots from an approved history replacement.
After a later successful sync, cleanup can remove a failed conflict run whose history is now present in live transcripts.
That run must have both conflict reports, complete snapshots, and no unknown artifacts.
Cleanup keeps unique, incomplete, unknown, and specially named runs for review.
A run with no missing sessions removes its empty scratch folders and performs the same cleanup.

## Validation

```sh
python3 -m unittest discover -s <this-skill-directory>/scripts -p 'test_*.py' -q
```

Report each machine's import result and any remaining conflict or deferred update.
In `--missing-only` mode, do not claim that shared sessions are current.
