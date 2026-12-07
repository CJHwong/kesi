---
name: resume-session
description: "Resume work from another agent session, transcript, handoff note, or plan. Use this whenever the user gives a session id or path, points at ~/.claude, ~/.claude-ollama, ~/.codex, or ~/.pi, asks what another session left unfinished, or says take over, take over the job, pick up the unfinished task, continue from another session, or imitate another session's flow (接手, 接續). Also use it when the user pastes a session id or a session title without naming the action; the id is the trigger."
---

# Resume a session

The transcript is evidence, not the state. The plan outranks the chat. The
live workspace outranks both.

## Decide the scope first

There are two modes. If the user asks "what's left" or "what's unfinished",
stop at the handoff brief. If the user says take over, continue, or pick up,
act after the brief. Do not start changing files on a read-only question.
The user often asks for the state first and decides next.

## Inputs

One or more of:

- a session id (Claude UUID or Codex ULID), full or partial
- a title, project, or date
- a transcript path
- a handoff note, plan, branch, PR, ticket, or Slack thread
- "the last session in this project"

## Workflow

### 1. Locate the source

Set `SKILL` to the directory that holds this SKILL.md.

```bash
python3 -I "$SKILL/scripts/find_session.py" --id <id>
python3 -I "$SKILL/scripts/find_session.py" --text "<keywords>" --project <path-fragment> --since 30d
python3 -I "$SKILL/scripts/find_session.py" --title "<title>" --project <path-fragment>
```

Vague input has a ladder:

1. `--text` searches the user prompts in `~/.claude/history.jsonl`,
   `~/.claude-ollama/history.jsonl`, and `~/.codex/history.jsonl`. It maps the
   session ids to transcripts and ranks by keyword score and recency. Use the
   current directory as `--project` and a window as `--since`.
2. `--title` matches the custom title or the first prompt.
3. `--project` and `--since` alone list the recent sessions in that project.

The script searches `~/.claude`, `~/.claude-ollama`, `~/.codex`, and `~/.pi`.
It accepts a partial id. If nothing is found, follow the chain: the source
session may name an earlier one. Do not invent an id. When the top three
candidates are plausible, show them and ask; do not pick silently.

If the input is a plan, handoff note, branch, PR, or ticket, there is no
transcript to digest. Treat that artifact as the source and go to step 3.

A session id maps to more than one file when a session was resumed in another
runtime. List all matches and start from the newest that matches the task.

### 2. Triage before reading

```bash
python3 -I "$SKILL/scripts/session_digest.py" <path>
```

The digest gives: metadata, user prompts, the last assistant messages, tool
calls, errors, artifact candidates, the last compaction line, and a tail range.
It redacts common credentials.

Never read a whole transcript. If the file is large, work from the digest and
targeted line ranges. If the file was written in the last few minutes, check
whether the old session is still alive before touching its workspace.

### 3. Read the plan before the chat

The digest lists artifact candidates. Read the plan, todo, handoff, or notes
file first. Then read the tail and the section after the last compaction.
The transcript explains why; the plan says what.

Extract:

- the goal in the user's words
- decisions and constraints
- the working flow: plan format, todo style, verification, commit and PR rules
- every open item and the last error
- exact evidence: paths, branches, PRs, tickets, commands, test results

The user's repeated correction is "learn how it works and imitate its flow".
A task list without the flow is a shallow resume.

### 4. Verify the live state

For every claimed done or open item, check the workspace:

```bash
git status --short
git branch --show-current
git log --oneline -5
git worktree list
gh pr view <n> --json state,mergeable,reviewDecision,statusCheckRollup
```

If the source deployed to servers or environments, check what each target
serves. A repo at `main` can still have a stale deployment.

Check that files exist, services listen, and jobs run. Mark each item:

- verified done
- verified open
- claimed only
- blocked

When the live state disagrees with the transcript, the live state wins.
Report the conflict.

### 5. Write the handoff brief

Use `references/handoff-template.md`. Keep it under one page. Sections: goal,
state with evidence, decisions, flow, next action, decisions needed, sources.

### 6. Act (takeover mode only)

Start with the smallest verified open item. Follow the old session's flow and
vocabulary. Do not redo verified work. Do not widen the scope. Ask only for
decisions that block. On a "what's left" request, stop at step 5.

Keep a todo list and report the delta: done, open, blocked.

### 7. Record

Write the brief to the project's `.claude/handoffs/<date>-<project>-from-<sid>.md`.
If the project has no `.claude` directory, use `handoffs/` under the active
config directory (`$CLAUDE_CONFIG_DIR`, default `~/.claude`). The next resume
reads the brief before the transcript.

## Guardrails

- No full transcript reads. Use the digest and targeted ranges. A file over
  8 MB or 20k lines gets a subagent or a script, never a direct read.
- Secrets: the digest redacts known token shapes, but transcripts still carry
  credentials. Never copy them. Never write them to a handoff or a public repo.
- A live session: coordinate with it or work in a separate worktree. Do not
  rename, delete, or edit the workspace under it.
- Chains: sessions resume sessions. Follow the lineage, newest first, and say
  which source each fact came from.
- Disagreement order: live state, then plan, then transcript.
- Missing id: search by title, project, and date. Ask only when two candidates
  are plausible.
- Cross-runtime: Claude records `type: user/assistant`, Codex records
  `response_item` with a `payload`. Tool names differ. Do not assume a tool
  exists in the new runtime.
- Resume the job, not the meta-conversation about the job.

## Sources

| Runtime | Transcript | Extra |
|---|---|---|
| Claude | `~/.claude/projects/<encoded-cwd>/<uuid>.jsonl` | `custom-title.json`, `~/.claude/history.jsonl`, `~/.claude/plans/` |
| Ollama | `~/.claude-ollama/projects/<encoded-cwd>/<uuid>.jsonl` | same layout |
| Codex | `~/.codex/sessions/<YYYY>/<MM>/<DD>/rollout-*-<id>.jsonl` | `~/.codex/archived_sessions`, `~/.codex/history.jsonl` |
| Pi | `~/.pi/**/*.jsonl` | best effort |

Durable artifacts outrank the transcript: plans, todo lists, handoff notes,
branches, PRs, and tickets. See `references/sources.md` for the record shapes
and the liveness checks.
