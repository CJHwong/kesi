# Making an existing profile inherit session state

The sync script carries state items into a profile that does not have its own
yet. When the profile has already been used, it holds transcripts and prompt
history that nothing in the source tree contains. The script stops there and
reports `kept:`, because linking over that content discards it rather than
merges it.

This is the manual path for that case. It is rare enough not to justify a
script, and every step needs a decision the script cannot make.

Warning: a live session appends to these files between turns. Do every step
with the profile's sessions closed.

## 1. Stop every session running in that profile

A session writes its transcript by reopening the path on each turn, so an open
file handle is not a reliable signal. Watch for recent writes instead:

```sh
find "$PROFILE"/projects "$PROFILE"/sessions "$PROFILE"/session-env \
     -type f -mmin -2
```

Empty output for two minutes means the profile is idle. Detecting the sessions
by process environment does not work on macOS, because `ps -E` does not report
`CLAUDE_CONFIG_DIR` for most processes.

If you are running the migration from inside the profile you are migrating, you
cannot satisfy that check. Start the work from another terminal, have it wait
for quiet, and then quit the profile's sessions.

## 2. Merge history.jsonl, never copy it

`history.jsonl` is the prompt history that `↑` recalls. One JSON object per
line, appended on submit, carrying `display`, `pastedContents`, `timestamp`,
`project` and `sessionId`. Both sides usually hold lines the other does not, so
a copy in either direction loses one side entirely.

Merge on `timestamp`, dedupe on the whole line, and confirm nothing was
dropped before you replace anything:

```python
import json
def load(path):
    return [(json.loads(l), l) for l in open(path) if l.strip()]
merged, seen = [], set()
for record, line in load(source) + load(profile):
    if line in seen:
        continue
    seen.add(line)
    merged.append((record.get("timestamp", 0), line))
merged.sort(key=lambda pair: pair[0])
```

Then check that every line of both originals appears in the result. A count
that equals the sum of both inputs, with zero duplicates dropped, is the signal
to proceed.

Note that `pastedContents` means this file holds what was pasted, not only what
was typed. It can be large, and it can hold more than a list of commands.

## 3. Merge the state directories

Every state directory is keyed by a unique name: a session UUID, a process id,
or a content hash. Collisions are therefore rare, but verify rather than assume:

```sh
comm -12 <(cd "$PROFILE/$item" && find . -type f | sort) \
         <(cd "$SOURCE/$item"  && find . -type f | sort)
```

With no collisions, `rsync -a "$PROFILE/$item"/ "$SOURCE/$item"/` adds the
profile's files and leaves the source's untouched. This works with the
`openrsync` that ships with macOS.

## 4. Verify the files you moved, and only those

Compare the profile's own file list against the source, not the whole source
tree. A source `projects` directory can hold gigabytes, and checksumming all of
it to confirm a few dozen files turns a one second check into a run long enough
that somebody interrupts it. An interrupted verify leaves the copies in place,
which then reads as a collision on the next attempt.

```sh
for file in $(cd "$PROFILE/$item" && find . -type f); do
  cmp -s "$PROFILE/$item/$file" "$SOURCE/$item/$file" || echo "MISMATCH $file"
done
```

## 5. Swap, and keep the original until it is proven

Rename the original aside rather than deleting it. Rollback is then one `mv`:

```sh
mv "$PROFILE/$item" "$PROFILE/_preswap/$item"
ln -s "$SOURCE/$item" "$PROFILE/$item"
```

Prove the link is load-bearing before you trash anything. Start a session in the
profile and confirm that a file under the source tree grows, rather than only
confirming that the symlink exists.

## What changes for the user afterwards

- **The resume picker lists every project the source has ever seen.** In a
  profile that had a handful of directories, that can become thousands.
- **Project memory is inherited with the transcripts.** Per-project memory lives
  inside the transcript tree, at `projects/<slug>/memory/`. Linking `projects`
  means the profile now loads the source's memory for those directories. That
  may be wanted. It should be a decision, not a side effect.
- **Prompt history merges in both directions.** Whether `↑` filters by the
  recorded `project` field is worth confirming in the client before promising
  it.
