---
name: reconcile-syncthing
description: "Diagnose and fix Syncthing folders that claim to sync but differ between devices."
---

# Reconciling Syncthing across two machines

## The mistake this skill exists to prevent

Syncthing reporting `needTotalItems: 0` on both machines does not mean the two
machines hold the same data. It means neither has anything queued *that it
agreed to track*. If one side ignores a path, that side never queues it, never
conflicts on it, and reports a clean folder forever while the data silently
stops crossing.

`.stignore` is per device and Syncthing never syncs it. So the rules can drift
apart without any signal at all. That drift is the single most common cause of
"both machines say synced, but my files are not there."

The fix is to compare what each machine actually **tracks**, not what it says it
needs. `scripts/syncthing_check.py` does that by reading each host's own index.

## Workflow

Everything runs from one self-contained script. It only needs `python3` and it
reads the API key out of Syncthing's `config.xml`, so nothing is ever passed as
an argument or stored.

### 1. Take a report from both machines

```bash
S=scripts/syncthing_check.py
python3 $S report --files > /tmp/local.json
ssh <peer> python3 - report --files < $S > /tmp/peer.json
```

`--files` pulls the tracked inventory from each host's index. Without it you get
counts only, which is exactly the weak check that hides the problem above. It is
cheap: roughly 5 seconds for 22k files.

Piping the script over stdin means the peer needs no install and no copy of the
skill. If the peer has no SSH route, run `report` there by hand and bring the
JSON back; `compare` only needs two files.

### 2. Compare

```bash
python3 $S compare /tmp/local.json /tmp/peer.json
```

You get a verdict per folder and the evidence behind it. Exit code is 0 only
when everything is `CONVERGED`.

| Verdict | Meaning | Usually |
|---|---|---|
| `CONVERGED` | same tracked files, same sizes, same ignore rules | done |
| `ONE-SIDED` | folder configured on one machine only | deliberate; confirm |
| `SYNCING` | items still queued | wait, then re-report |
| `CONFLICTS` | `.sync-conflict` copies present | go to step 3 |
| `IGNORE-DRIFT` | `.stignore` differs between hosts | go to step 4 |
| `DIVERGED` | tracked file sets or sizes differ | investigate before acting |
| `ERRORS` | folder or pull errors | read the error text; it is specific |

### 3. Classify conflict copies before touching them

```bash
python3 $S conflicts ~/.claude               # walk a folder
python3 $S conflicts ~/.claude --delete-safe # remove only the provably redundant
```

Each copy is compared against its live counterpart by binary-searching the
longest shared prefix, then counting lines unique to each side:

- `SAFE_TO_DELETE` — the conflict copy holds **zero** unique lines. It is a
  strict prefix of the live file. Deleting it loses nothing. Append-only files
  (JSONL logs, transcripts, ledgers) land here almost every time.
- `CONFLICT_IS_SUPERSET` — the live file is the prefix and the conflict copy has
  the newer content. Promote the copy instead of deleting it.
- `DIVERGED` — both sides hold unique lines. A human decides. Do not guess.
- `IDENTICAL` — byte-identical, safe.

Deleting the safe ones without asking is fine, because "zero unique lines" is a
proof, not an estimate. Anything else stops and asks.

### 4. Reconcile `.stignore`, then rescan

`compare` prints a unified diff of the two ignore files. Merge them into one
version and put the same file on both machines. Take the union of intent, not
whichever file is longer.

```bash
python3 $S rescan .claude .agents --wait
```

A rescan after an ignore change is mandatory: Syncthing does not re-evaluate
existing index entries until the folder is scanned again. Expect the file count
to move a lot, and expect the API to stall while a large folder scans. The
script retries rather than failing.

### 5. Verify

Re-run steps 1 and 2. Convergence is the report saying so, not the absence of
complaints.

## The judgment the script cannot make

The script tells you what differs. Deciding what *should* differ is yours.

**What belongs in `.stignore`.** The reliable test is two questions: does a
daemon or background process write this path on both machines at the same time,
and would a human ever open it on the other machine? Anything that is "yes, no"
is a conflict factory and belongs in the ignore file. Live daemon state, pids,
sockets, in-flight task dirs, per-machine caches, plugin install trees with
absolute paths, per-boot temp directories. Anything that is "no, yes" must sync
regardless of size.

Beware the middle: a directory full of session transcripts looks like machine
state, but if the point is resuming work on the other machine, ignoring it
quietly destroys the feature while making every symptom disappear. Ask what the
folder is *for* before excluding a large noisy subtree.

**Asymmetric ignores are a decision, not a bug.** One side ignoring a path stops
conflicts on it, because divergence needs two writers. That is sometimes exactly
right, and it always looks identical to "working" in the status output. Whenever
you find one, say plainly which of the two it is.

**Gates.** Rescans and `--delete-safe` need no permission. Editing a `.stignore`,
resolving a `DIVERGED` conflict, or changing what a peer syncs always gets
confirmed first, because each one changes what the other machine keeps.

## Traps worth knowing

**A file that differs while both hosts are idle is usually a live writer, not a
conflict.** Before calling it divergence, look for a process holding it:

```bash
ps aux | grep <distinctive-part-of-the-filename> | grep -v grep
```

A single writer with the other side trailing by a few KB is healthy. Two writers
on one path is the actual hazard, and no ignore rule fixes it.

**Do not compare `localBytes` between hosts.** Some filesystems report a
directory entry as 128 bytes and others as 0, so two perfectly converged folders
differ by exactly `128 x localDirectories`. Chasing that number wastes real time.
The script compares file bytes summed from the index, which is host-independent.

**Do not hand-roll `.stignore` matching to decide what is tracked.** The pattern
semantics have real corners (`(?d)`, `!` negation, bare names matching at any
depth). Ask each host's own index instead, which is what `report --files` does.

**`(?d)` is what lets Syncthing delete an ignored file.** Without it, a directory
the peer deleted stays behind forever with:

```
syncing: delete dir: directory has been deleted on a remote device
but contains ignored files (see ignore documentation for (?d) prefix)
```

Add `(?d)` to the pattern covering those paths, then rescan. The script only
raises this when the error is actually present, since most ignore entries never
need it.

**Comparing files by byte count gives false divergence.** Checking only the first
`min(len_a, len_b)` bytes misreports a clean append as a fork whenever the
shorter file ends where the longer one continues. Binary-search the shared
prefix; the script does.

**Conflict copies name the device that produced the losing version**, as in
`...sync-conflict-20260828-152514-LP5VHZU.jsonl`. That short ID tells you which
machine to investigate, and matching it against `report`'s `device_id` is the
fastest way to identify the writer.
