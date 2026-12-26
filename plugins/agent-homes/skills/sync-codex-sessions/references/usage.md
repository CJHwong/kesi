# Manual Codex session merge

Run this command on this machine:

```sh
codex-sync
```

The alias runs `--peer <ssh-alias> --interactive --prefer-newer`. Add `--dry-run` for a preview.
It lists shared sessions with newer history and asks before updating them.
If Codex is active, type `override` at the second prompt to continue.
Active sessions can change during the merge or keep writing to an old file.
Backups and target-change checks remain enabled.
For divergent histories, the alias keeps the version with the latest transcript record timestamp.
Equal or missing timestamps still stop the merge.

The script connects through SSH. It imports missing sessions in both directions.
It keeps each machine's SQLite databases local. Syncthing rules stay unchanged.

Missing sessions can transfer while Codex is active. Shared sessions need confirmation.
The other machine receives a snapshot of each transferred session.
Changes after the snapshot need another run.

To import only missing sessions while Codex remains active:

```sh
python3 <this-skill-directory>/scripts/merge-sessions.py --peer <ssh-alias> --missing-only
```

This mode transfers only missing transcripts and database snapshots. It does
not compare or update shared sessions. If none are missing, it skips the transfer.

To inspect the plans without importing records:

```sh
python3 <this-skill-directory>/scripts/merge-sessions.py --peer <ssh-alias> --interactive --prefer-newer --dry-run
```

The dry run creates backups and transfers snapshots. It does not change live
session records.
A completed preview removes its own snapshots on both machines.
Its latest plan stays in `~/.codex/last-session-sync-plan.json` on the calling machine.
An unsuccessful preview retains its snapshots and conflict reports for review.

If a shared session has a longer transcript on one machine:

1. Close Codex processes on both machines.
2. Run this command from a normal terminal here:

```sh
python3 <this-skill-directory>/scripts/merge-sessions.py --peer <ssh-alias> --update-existing
```

This option accepts strict transcript extensions. Without `--prefer-newer`, it stops if both histories contain separate changes.
It checks each part of a split transcript. A longer current part cannot replace a divergent earlier part.
Conflicting directions or missing earlier parts appear in the conflict reports.
It also stops if the target changes after its snapshot.
With `--prefer-newer`, it copies the newer history and updates the current transcript path.

If histories diverge without an approved newer-history choice, the script stops and writes `conflicts.md` and
`conflicts.json` beside the snapshot folders. Each report identifies the session,
the shared record count, and the first different record. It states the observed
cause and labels possible causes as inferences. It proposes a repair that keeps
both histories. It does not repair conflicts automatically or copy message text
into the report.

The script preserves local names and metadata for identical shared transcripts.
It imports session records and related history. It does not combine settings,
credentials, logs, process state, goals, or queues.

Index entries without transcripts remain on their original machine and in its
backups. The manifest lists these entries. Unindexed transcripts transfer, but
Codex must scan them to add their local index entries.

Backups use `~/.codex/session-merge-backups/` on both machines.
Each run records its plans in the local `plans.json` file. Each import preserves
the previous databases under `before-import/`. Imports commit separately on each
machine. If the second machine fails, the first import can remain complete.

During publication, `~/.codex/.session-merge-pending.json` records the affected session IDs,
file fingerprints, database row fingerprints and backup location. On an interruption,
run a normal sync again. Before taking snapshots it checks both machines, rolls back
an incomplete import or verifies a completed one. Recovery touches only the affected
history rows and transcript files. If another process changed these records, recovery
stops. Keep the pending file and its referenced backup together for review.
A dry run stops when recovery is pending so it cannot change live session data.

After both imports succeed, the script writes `success.json` on both machines.
It then removes all successful backup sets on each machine.
This includes rollback snapshots from an approved history replacement.
After a later successful sync, cleanup can remove a failed conflict run whose history is now present in live transcripts.
That run must have both conflict reports, complete snapshots, and no unknown artifacts.
Cleanup keeps unique, incomplete, unknown, and specially named runs for review.
Other backups without a success marker still require separate review.
A completed dry run removes only its own snapshots. It never cleans old backups.

If no sessions are missing, the script removes its empty scratch folders and runs
the same cleanup. It does not count that run as a new backup set.
The `codex-sync` alias includes this behavior without a shell change.

Snapshots can use several gigabytes while a run is active.
A failed import on either machine prevents success markers and automatic cleanup for that run.

To check the script:

```sh
python3 -m unittest discover -s <this-skill-directory>/scripts -p 'test_*.py' -q
```
