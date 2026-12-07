# Replace an existing profile's history with links

Scenario 2 keeps a profile that already has its own records and reports
`kept:`. Linking over real records would discard them, so the script stops.

Two choices:

1. Keep both histories separate. Do nothing.
2. Replace the profile's records with links to the source. Follow the steps
   below. The profile's existing sessions stay in a backup and are not merged.

## Warnings first

- The two profiles will share one SQLite database. Never resume the same thread
  in both at once. `thread-writer-locks` is per home and will not stop that.
- Heavy parallel use can surface `SQLITE_BUSY`. Stop one daemon if it does.
- Do not merge histories without a backup. The steps below take one first.

## Steps

1. Stop the target profile's daemon. This step is required. A live daemon
   writes its own WAL.

   ```
   CODEX_HOME=<target> codex app-server daemon stop
   ```

2. Stop any interactive Codex session on that home. Check with `ps` and `lsof`.

3. Take a backup. The backup holds conversation data, so keep it local.

   ```
   stamp=$(date +%Y%m%d-%H%M%S)
   backup="$HOME/codex-profile-backup-<name>-$stamp"
   mkdir -m 700 "$backup"

   sqlite3 <target>/state_5.sqlite 'PRAGMA wal_checkpoint(TRUNCATE);'
   sqlite3 <target>/thread_history_1.sqlite 'PRAGMA wal_checkpoint(TRUNCATE);'
   sqlite3 <target>/state_5.sqlite ".backup '$backup/state_5.sqlite'"
   sqlite3 <target>/thread_history_1.sqlite ".backup '$backup/thread_history_1.sqlite'"

   cp -a <target>/sessions "$backup/"
   cp -a <target>/session_index.jsonl <target>/history.jsonl "$backup/"
   cp -a <target>/shell_snapshots "$backup/"
   ```

4. Verify the backup before you replace anything.

   ```
   find "$backup/sessions" -name 'rollout-*.jsonl' | wc -l
   sqlite3 "$backup/state_5.sqlite" 'select count(*) from threads;'
   ```

5. Move the target records aside. `trash` keeps a second recoverable copy.

   ```
   trash <target>/sessions <target>/session_index.jsonl <target>/history.jsonl \
     <target>/shell_snapshots <target>/state_5.sqlite \
     <target>/state_5.sqlite-wal <target>/state_5.sqlite-shm \
     <target>/thread_history_1.sqlite \
     <target>/thread_history_1.sqlite-wal <target>/thread_history_1.sqlite-shm
   ```

6. Link the source records.

   ```
   ln -s <source>/sessions <target>/sessions
   ln -s <source>/session_index.jsonl <target>/session_index.jsonl
   ln -s <source>/history.jsonl <target>/history.jsonl
   ln -s <source>/shell_snapshots <target>/shell_snapshots
   ln -s <source>/state_5.sqlite <target>/state_5.sqlite
   ln -s <source>/thread_history_1.sqlite <target>/thread_history_1.sqlite
   ```

7. Verify.

   ```
   sqlite3 <target>/state_5.sqlite 'select count(*) from threads;'
   find -L <target>/sessions -name 'rollout-*.jsonl' | wc -l
   CODEX_HOME=<target> codex doctor
   CODEX_HOME=<target> codex resume --all
   ```

The two counts must match the source home. `doctor` must report the same thread
issues the source reports, and no new ones. `resume --all` must list the shared
threads.
