---
name: prune-projects
description: "Clean stale Claude Code project folders when their source directories no longer exist."
---

# Prune Projects

Scan each Claude Code `projects/` tree for folders whose source directory no longer exists on the filesystem. Detect renames and present findings, then clean up on confirmation: merge renamed folders into their current home, consolidate temp sessions, and delete dead/empty stubs.

## Scope

Run against **every** Claude config dir's `projects/` tree: the default `~/.claude/projects/` plus any `CLAUDE_CONFIG_DIR` instance (an alternate `~/.<config>/projects/`). Treat each root independently and report per root.

## Path Encoding

Claude Code encodes a project path by replacing each of `/`, `.`, `_`, `-`, space, and `%` with `-`. A single `-` in a folder name is therefore ambiguous, and `--` more so.

A component may hold several dashes. `-Users-example-Documents-Active-Work` decodes to `/Users/example/Documents/Active Work`. That name holds no `--`, and one space became one dash.

Decoding strategy: depth-first search over the dashes, with every candidate checked against the filesystem. Take the dashes in order. Each dash takes one replacement character from `/`, `-`, `_`, `.`, space or `%`, then the literal run that follows it.

Check existence only when the replacement character is `/`, because that closes a component. A partial component does not exist on disk, so an early check throws away a valid path. Prune a partial component when it is no longer a prefix of any real entry in the current directory, compared case-insensitively. This keeps the search small on names with many dashes.

The folder is **live** only when the search reaches a full path that exists on disk. A search that finds no such path means the source directory is gone. Because `%` also encodes to `-`, percent-encoded characters in a path lose their escaping and add ambiguity.

Bench the decoder before you classify anything: run it on a folder whose decoded path you know, such as the current working directory. A decoder that cannot resolve a space reports live projects as dead.

## Ground Truth

The **folder name** is the source of truth for whether a project is live, not the transcript `cwd`. Claude re-files resumed sessions under the current (renamed) folder, but historical `cwd` entries keep the old name. So a folder can be live (its decoded path exists) while its transcripts' `cwd` points at a gone path. Use the decoded folder path for liveness; use `cwd` only as context and to detect that a rename happened.

## Execution

### Step 1: Scan

For each directory in each projects root:

1. Skip non-directories and `.DS_Store`.
2. If it has no `*.jsonl` and no UUID-named session dirs (ignore hidden metadata such as `.session-aliases`, `.DS_Store`): classify as **Empty stub**. These are deleted regardless of whether their path still exists (the folder recreates on next use).
3. Otherwise decode the folder name to a filesystem path (see Path Encoding). If any decoding exists on disk: **live**, skip.
4. Otherwise classify below.

### Step 2: Categorize

Group non-live, non-empty folders into:

- **Temp**: `cwd` under `/private/tmp/`, `/private/var/folders/`, `/tmp/`, or `/var/folders/`, OR folder name starts with `-private-tmp`, `-private-var`, or `-tmp` (covers 0-jsonl stubs whose `cwd` is `None`). Action: merge into the root's `-private-tmp` consolidation folder.
- **Worktree**: folder contains `.claude-worktrees` or `.claude/worktrees`. Action: merge sessions into the parent project folder, then delete.
- **Workspace subpath**: encoded name is a subpath of another project folder that still exists. Action: merge into that parent.
- **Renamed**: decoded path is gone, but the project was renamed/moved to a path that exists. Action: detect current home, merge.
- **Dead**: no current home found. Action: delete.

### Step 3: Detect renames and present

For each **Renamed** candidate, auto-suggest the current home:

- Read the stale `cwd` from the transcripts to learn the old name.
- Search the filesystem by leaf name with Spotlight (`mdfind -onlyin ~ 'kMDItemFSName == "*<name>*"'`, case-insensitive) and list candidates under known project roots.
- Present the closest match as the suggested target.

Present a table per root: folder, old `cwd`, category, suggested current home (or "none found"). Ask the user to confirm each rename target and each delete. **Do not merge to a guessed target**: verify the target path exists on disk before acting.

### Step 4: Act on confirmation

- **Delete** (empty, dead, worktree-after-merge): use `rm` (aliased to trash-cli, so deletions are recoverable). Never `rm -rf`.
- **Merge** (temp, worktree, subpath, renamed):
  1. Target = the existing current-home folder, or the root's `-private-tmp` for temp (create it if missing).
  2. Move `*.jsonl`, UUID-named session dirs, and `memory/` contents into the target.
  3. `memory/` merges without overwriting existing files.
  4. Collision: if the target already has a same-named `*.jsonl` or session dir, the target holds the continued session. Keep the target's, trash the stale duplicate, and report it.
  5. Trash the source folder. Leftover empty `memory/` directories and the stale duplicates go with it.
  6. Check the source folders again after the merge. A running session can rewrite a transcript into a source folder, and the folder then reappears. Leave that folder in place and report it, because the session owns it.

## Rules

- Always present findings first. Do NOT delete or merge without user confirmation.
- Classify liveness by decoded folder path, never by transcript `cwd` alone.
- Detect an empty stub before the liveness check; empty stubs are deleted regardless of path.
- Verify a merge target exists on disk before merging into it.
- After cleanup, list remaining project folders per root so the user can verify.
