---
description: Resume work from another session, transcript, or handoff note.
argument-hint: <session-id | title | keywords> [--takeover]
---
Use the `kit:resume-session` skill for:

$ARGUMENTS

Default to read-only: produce the handoff brief and stop. Act only when the
arguments include `--takeover`.

If the input is vague, run the skill's keyword search across the session stores
before asking. Only ask when two or more candidates are plausible.
