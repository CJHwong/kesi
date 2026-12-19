# Session ownership across accounts

Profiles that share `projects` (config mode, scenario 2) list every session,
whichever account started it. Sharing the folder shares the files. It does not
share the owner.

## What Claude Code records

Every transcript holds `session-owner` records. Claude Code writes one at the
start and then again from time to time, so a long session holds dozens:

```json
{"type":"session-owner","accountUuid":"0123abcd-...","organizationUuid":"4567ef01-...","via":"login","sessionId":"89ab..."}
```

On resume, Claude Code compares these records with the current login. If they
differ, it shows a dialog:

```
This session belongs to another account

  Started as    another account
  Logged in as  alice@example.com (Example Org)

  ❯ Exit Claude Code
    Change login
    Copy to alice@example.com (Example Org) and continue
```

## What Copy does

This was observed with a throwaway session on Claude Code 2.1:

1. Copy asks a second time. It warns that the history, including the files
   Claude read, goes to the new account, and that the organization's admins may
   be able to read it.
2. It writes a new transcript with a new session id. Every owner record in the
   new file names the new account. The prompt bar marks it "(Branch)".
3. The original transcript keeps its id and its owner. Only a `cost-state` line
   is added to it.

The result is two transcripts with the same history up to the copy. New work
goes only into the copy. In a shared `projects` folder, both show up in both
profiles. A 3 MB transcript becomes 6 MB.

## Moving a session instead

A move rewrites the owner records in place, so one transcript keeps one id.
Claude Code has no move command. The format is not documented, so treat this
as a workaround: if an update changes the record, the dialog comes back, and
the transcript is not damaged.

Warning: a move sends the history to the other account, exactly like Copy, but
without Claude Code's warning. Ask the user first, and name the organization.

1. Check that no process has the session open. Claude Code registers each
   running session in `<config dir>/sessions/<pid>.json`, with `pid` and
   `sessionId`. If a file names the session and `kill -0 <pid>` succeeds, stop.
   A file left by a crash names a dead pid, so ignore it.
2. Check that the transcript has not changed for about 10 seconds. A session
   writes its last lines just after the process exits.
3. Rewrite every line whose JSON `type` is `session-owner`. Set `accountUuid`
   and `organizationUuid` to the new account. Leave every other line byte for
   byte. Filter on the parsed `type`, not on the text: tool output inside a
   transcript can quote the words `session-owner`.
4. Write the result to a temporary file in the same folder. Check it: the line
   count must match, and every owner record must name the new account. Only
   then rename it over the transcript. If the check fails, delete the temporary
   file and leave the transcript as it was. No backup file is needed.
5. Resume with `--resume <id>` in the profile of the new owner. No dialog
   appears.

The new owner's ids are in the credential: `.claudeAiOauth.accountUuid` and
`.claudeAiOauth.organizationUuid`. For a profile that Claude Code owns, read
them from its Keychain entry without printing the token.

A wrapper can run steps 1 to 4 before it starts Claude Code, when the arguments
carry an explicit id (`--resume <id>`, `-r <id>`, `--resume=<id>`). The session
picker and `--continue` choose the session inside Claude Code, after the wrapper
has run, so they still show the dialog.
