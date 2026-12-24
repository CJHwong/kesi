---
name: manage-claude-profile
description: "Manage isolated Claude Code profiles, accounts, sessions, and login or token issues."
---

# Claude Code profile folders

## Start here

Ask before you explain. Two questions put the user on one rung of the ladder
below, and the rung carries the mechanics. The user does not need the mechanics
to answer.

**Q1. Whose Claude account should this profile run on?**

- The user's own account. Go to Q2a.
- Somebody else's account. Go to Q2b.

**Q2a. Does the profile need to keep working past today?**

- Yes. The user runs `/login` inside the profile. That is rung 3, and it is the
  durable answer for a second profile of your own. Config mode sets the folder
  up first.
- No. Auth mode of the sync script copies this machine's token in. It stops
  working when that token expires, usually within 8 hours.

**Q2b. Can the account owner spend two minutes clicking a link right now?**

- Yes. Rung 3, the login handover. The most durable option, and it asks nothing
  of them afterwards.
- No, and they still use that account on their own computer. Rung 1, carry
  their token as handed over. Say the expiry out loud before anyone depends
  on it.
- No, and they have handed the account over for good. Rung 2, install the
  credential into Claude Code's own store. Get the handover in writing first.

**Q3. What should the profile see?**

- **Everything the user has, including their session history.** Config mode,
  scenario 2. One transcript tree and one prompt history across both profiles.
  Right for a second profile of your own, on a second account.
- **The user's config, with its own session history.** Config mode, scenario 1.
  Shared skills and settings, separate transcripts. Right when the two profiles
  should not see each other's work.
- **A clean one**, for a demo, a recording, or a test. Skip config mode. An
  empty folder is the clean profile.

Never offer scenario 2 for a profile that belongs to somebody else. It shares
the user's transcripts, which is a disclosure, not a convenience.

State the chosen rung, the chosen scenario, and their one real cost each in a
sentence. Then set it up.

### Handing over a script command

Both scripts need a terminal, so the user runs them without you. Decide every
prompt first and print an answer sheet next to the command:

```
Run this, and answer three prompts:

  /path/to/claude-profile-sync

  Profile folder:  ~/profiles/intern
  Mode:            2
  Scenario:        1
  Private items:   no

Then launch it with:

  CLAUDE_CONFIG_DIR=~/profiles/intern claude
```

The user types answers, not decisions. That includes the settings versus
keychain prompt, which rotates a credential and belongs to whoever understands
the consequence.

A profile is a directory passed to Claude Code as `CLAUDE_CONFIG_DIR`. It holds
two independent things:

- **A credential.** Either `token.json` plus an `ANTHROPIC_AUTH_TOKEN` line in
  `settings.json`, or a Keychain entry that Claude Code manages on its own.
- **Config.** `CLAUDE.md`, `settings.json`, `agents`, `skills`, `commands`, and
  whatever else the user lists.

Keeping these two separate is the whole point. Config can be shared freely.
A credential belongs to exactly one person, and mixing the two is how someone
ends up unknowingly running on a colleague's subscription.

## Choosing how a profile authenticates

Three options, ordered by how much they ask of the account owner. Start at the
top and only move down when the option above does not hold. Each step buys more
durability and costs more coordination.

### 1. Carry their token, as handed over

They give you a folder with `token.json`, you run config mode against it, done.
Nothing is asked of them again.

What it costs: the access token dies within hours, the credential has a hard
ceiling ~28 days from *their* login, and the banner reads "API Usage Billing"
rather than their plan, because Claude Code reads the plan from its own
credential store and a carried file is not in it. Refreshing is possible but
rotates the token and can log them out, so it needs their agreement.

This is the right default when the handover is short-lived, or when they are
still using that account themselves and must not be disturbed.

### 2. Install their credential into Claude Code's own store

```
claude-profile-refresh <profile-dir> --install-keychain
```

This writes the credential under the service name Claude Code derives for that
config directory, so the CLI treats it as its own: the banner shows the real
plan, and it refreshes on its own schedule with no token juggling and no expiry
to manage.

What it costs: the CLI's first automatic refresh rotates the token, and any copy
the owner still holds elsewhere stops working without warning. Only reach for
this when they have genuinely handed the account over and are not using it on
their own machine. Get that in writing, not assumed. The command confirms before
acting and prints the exact `security delete-generic-password` line to undo it.

Pick this rung yourself and put the mode number on the answer sheet. The prompt
asks whoever sits at the keyboard, and the cost lands on the account owner.

### 3. Have them log in, by passing a URL back and forth

The most durable option and the last one to reach for, because it needs them
available for a couple of minutes.

1. Run the profile: `CLAUDE_CONFIG_DIR=<profile-dir> claude`, then `/login`
2. Choose the manual option, the one that shows a URL instead of opening a browser
3. Send them the URL
4. They open it, authenticate as themselves, and copy the code it gives them
5. They send the code back, you paste it in

No password is ever shared. The credential is minted on your machine, bound to
that config directory, and Claude Code renews it indefinitely. The account record
it writes also makes the banner show their real plan.

One step that is easy to miss: if the profile already carried a token, remove the
`env.ANTHROPIC_AUTH_TOKEN` line from its `settings.json` afterwards. A static
token in the environment shadows the freshly minted credential, so leaving it
there means the login bought you nothing. Delete `token.json` too, since nothing
reads it once Claude Code owns the credential.

### A note on sharing accounts

Sharing one account between people is usually against the provider's terms. Say
so once if it comes up, then do what the user asks. It is their arrangement.

## The scripts

They live in `scripts/` next to this file. The sync and refresh scripts are
interactive and refuse to run without a terminal, so hand the user the command
instead of trying to drive them from a non-interactive context.
`claude-profile-check` is read-only and safe to run directly.

### scripts/claude-profile-sync

Sets up a profile folder. Two modes, independent, either order, or on their own.

| Mode | What it does | Takes a token from this machine? |
|---|---|---|
| `1` auth | Writes this machine's credential into the profile as `token.json` | Yes |
| `2` config | Carries config items in by symlink or copy | Never |

#### The two scenarios

Config mode asks what the profile inherits before it asks how to carry it.

| Scenario | Carries | Session history |
|---|---|---|
| `1` config only | `CLAUDE.md`, `settings.json`, `agents`, `skills` (all but `skills/synced`), and the rest of the config list | The profile keeps its own |
| `2` everything | the same config, plus the session-state items | Shared with the source |

Scenario 2 adds `projects`, `history.jsonl`, `sessions`, `session-env`, `tasks`,
`teams`, `shell-snapshots`, `paste-cache`, `file-history` and `cache`. They are
always symlinked, never copied, whatever the symlink-or-copy answer was. A
copied transcript tree diverges the moment either profile runs, which is the
opposite of inheriting.

Two consequences to say out loud before choosing it:

- The resume picker in the new profile lists every project the source has ever
  seen, which in a long-lived config directory can be thousands of entries.
- Per-project memory lives inside the transcript tree, at
  `projects/<slug>/memory/`. Sharing `projects` shares that memory too.

**Some items can never be inherited**, whichever scenario runs. They are
per-account rather than per-profile, so linking one merges two identities:

| Item | Why |
|---|---|
| `token.json` | the credential itself |
| `.claude.json` | carries `oauthAccount`, and is rewritten every turn, so two writers race |
| `backups` | holds nothing but `.claude.json` snapshots, and inherits that constraint. A restore could install the wrong account's config. |
| `_statusline` | holds rate-limit counters, which are per account |

Neither list carries them, and neither should any personal list.

When the target profile already has session state of its own, the script keeps
it and reports `kept:` rather than linking over it. Merging an existing profile
is a manual job, because prompt history has to be merged on timestamp rather
than replaced. See `references/inherit-existing.md`.

**Mode 1 picks the default profile's credential**, the one Claude Code stores
under the bare service name `Claude Code-credentials`. Every other Keychain entry
belongs to a different profile, and possibly to a different person, so choosing
by recency would quietly clone whoever authenticated last. If there is no default
credential it falls back to the newest entry and says so:

```
warning: no credential for the default config directory.
Using <entry>, which belongs to another profile. Check whose it is
before you use the result.
```

Mode 1 also states its own cost, because the profile it produces is short-lived:
nothing renews a copied credential, so it stops working when the token expires
and the banner reads "API Usage Billing" instead of the plan. For a second
profile that keeps working, a `/login` inside it is the durable answer.

**Mode 2 never reads the Keychain**, which is what makes it safe against a folder
somebody handed over. It preserves their `token.json` byte for byte.

When the profile already holds a token, mode 2 asks how Claude Code should use
it, because the two answers have very different consequences:

| Choice | Renews itself | Banner | Effect on other copies |
|---|---|---|---|
| `1` settings | No, dies at expiry | API Usage Billing | None. The owner is undisturbed. |
| `2` keychain | Yes, Claude Code owns it | the real plan | The first renewal rotates the token and every other copy stops working, including the owner's. |

Choosing `keychain` also strips `ANTHROPIC_AUTH_TOKEN` from `settings.json`,
since an environment token shadows the stored credential and would defeat the
install. The prompt prints the exact `security delete-generic-password` line to
undo it, and explains what happens when a credential is shared across two
machines. Do not pick it for an account somebody is still using elsewhere.
Answer this prompt for the user from Q2b, rather than leaving them to read the
consequences at the prompt.

Two smaller behaviours worth knowing:

- If the source `settings.json` or `settings.local.json` contains auth-related
  configuration, mode 2 warns and asks before carrying it, so a credential does
  not travel inside a config file.
- If a config item already exists in the target as a real directory, it is kept
  rather than replaced, and reported as `kept: <name> (delete the directory to
  refresh it)`. Replacing it silently could destroy work that is not in the
  source.
- The `skills` item is never linked as one folder. Claude Code writes an account
  bucket into `skills/synced/`. A shared folder would put that bucket in the
  source and in every profile. An agent that scans the folder recursively then
  sees each account skill twice and reports name collisions. So mode 2 gives
  the profile a real `skills/` folder with its own empty `synced/`. It carries
  every other top-level entry of the source `skills/` by symlink or copy, and
  never carries `synced`.
  - If the profile has `skills` as a symlink, mode 2 replaces the symlink with
    the real folder and reports `replaced: skills`. No data lives behind that
    symlink in the profile.
  - If the profile has a real `skills/` folder, mode 2 keeps each existing entry
    (`kept: skills/<name>`) and adds only the missing ones.

Config items come from a list, not from the script. Resolution order:

1. `CLAUDE_PROFILE_SHARED_ITEMS`, if set, pointing at a file
2. `$XDG_CONFIG_HOME/claude-profile/shared-items.txt`, default `~/.config/...`
3. `scripts/shared-items.txt` bundled here

Scenario 2 layers a second list on top of that one, resolved the same way
through `CLAUDE_PROFILE_INHERITED_ITEMS`,
`$XDG_CONFIG_HOME/claude-profile/inherited-items.txt`, and the bundled
`scripts/inherited-items.txt`. Layering rather than replacing means a personal
config list keeps working when the scenario changes.

The list is one item per line with `#` comments. Items after a `[private]`
marker are carried only when the user opts in at the prompt, which is where
personal notes and memory directories belong. Tell users to put their own list
at the `~/.config` path rather than editing the bundled file, so an update to
this skill does not overwrite it.

### scripts/claude-profile-refresh

Renews the OAuth token a profile folder carries.

```
claude-profile-refresh <profile-dir> [--check] [--force] [--margin-hours N]
                       [--allow-keychain-overlap]
                       [--install-keychain [--force-install]]
```

- Default: refreshes only when less than `--margin-hours` remain, so it is cheap
  to call on every launch.
- `--check`: reports state and makes no network call. Exit `0` fresh,
  `10` needs refresh, `11` unusable.
- Writes the previous credential to `token.json.previous` before replacing it,
  so a bad refresh is recoverable.
- Puts the new credential where Claude Code actually reads that profile's from,
  and says which place it chose. A profile wired to the Keychain gets its entry
  updated. Any other profile gets the new access token in `settings.json`. Never
  both, because an `ANTHROPIC_AUTH_TOKEN` overrides the Keychain entry and
  nothing renews it, so writing one into a wired profile would silently undo the
  wiring and drop the banner back to "API Usage Billing".
- Warns before refreshing any profile whose credential is **not** in the local
  Keychain, since that absence is the signal it belongs to someone else and
  rotation will strand their copy. The warning prints before the network call,
  and does not block, so a launch-time wrapper still runs unattended.

It refuses by default when the same credential also sits in the Keychain, and
names the entry it found. That guard matters: a refresh **does** rotate the
refresh token, verified with two live refreshes, so the Keychain copy would die
and force that account to log in again.

`--allow-keychain-overlap` proceeds anyway, and then the script writes the
refreshed credential back into that Keychain entry and reads it back to confirm.
The entry holds the whole credential, so it is rewritten on every refresh, not
only on the ones that rotate the refresh token.
If the write-back fails it says so loudly, and `token.json.previous` still holds
the superseded credential. Prefer letting Claude Code refresh its own entry;
reach for the override when you want the profile and the Keychain resynced in
one step.

For a launch-time renewal, wrap the profile in a shell function rather than an
alias:

```sh
claude-work() {
  claude-profile-refresh ~/profiles/work >/dev/null &&
  CLAUDE_CONFIG_DIR=~/profiles/work claude "$@"
}
```

### scripts/claude-profile-check

Read-only inventory across profiles. It reports the access expiry, the
refresh-token hard expiry, the credential source, and duplicate credentials.

```
claude-profile-check [PROFILE ...] [--margin-hours N] [--gate] [--ask] [--quiet] [--json] [--expiry]
```

Each profile prints one row. The columns match `codex-profile-check`, so mixed
output lines up:

```
.claude-work         ok        12-19 11:43  4h06m    0123abcd4567 source keychain, refresh-exp 01-08
.claude-spare        expired   12-19 06:36  expired  89abcdef0123 source token.json, refresh-exp 12-31
```

- Columns: profile, status, expiry (local time), time left, credential id, detail.
- The detail column holds the source and the refresh-token hard expiry (date only).
- The status `hard-expired` prints as `hard-exp`, so it fits its column. `--json` keeps the full word.
- Default margin: 1 hour.
- Exit `0` usable, `10` expiring, `11` expired or missing.
- A Keychain credential past its access expiry shows `renews`, because Claude Code renews it on use. A `token.json` or env token shows `expired`, because nothing renews it.
- The source shows `keychain` when this profile's Keychain entry holds the same refresh token as `token.json`. The check only reads the Keychain and never prints a token.
- The credential id is a hash of the refresh token. Two profiles with the same id share one credential, and a refresh in one can log out the other.
- No token and no email are printed.
- `--expiry` prints only the earliest access expiry, in epoch seconds. It prints nothing when no expiry is known.

`--ask` asks before every launch that has a usable credential. A Claude access
token lives at most about 8 hours. A check at launch cannot stop a renewal that
happens later inside the session. For a credential carried from another
machine, a renewal rotates the refresh token and logs out the owner. So the
prompt gives the expiry and a deadline (the expiry minus 8 minutes):

```
Credential expires at 11:43. End this session by 11:35, or a renewal here can log out the owner's copy.
Continue? [y/N]
```

- Answer `y` or `yes`, then Enter, to continue (exit `0`). Any other answer exits `11`.
- An expired or missing credential exits `11` with no prompt.
- In a non-interactive shell, the check prints `Credential expires soon; not launching from a non-interactive shell.`, then the row, and exits `11`.
- A `renews` credential and an env token have no known expiry to show, so they pass without a prompt.

Auth mode runs the check after it writes a credential. The sync script then
offers a launch function instead of an alias:

```sh
claude-work() {
  # --yes: no prompt, but an expired credential still stops the launch.
  local check=--ask
  [[ $1 == --yes ]] && { check=--gate; shift; }
  ~/.local/bin/claude-profile-check --quiet "$check" ~/profiles/work || return 1
  CLAUDE_CONFIG_DIR=~/profiles/work claude "$@"
}
```

The function calls a copy of the check at `${XDG_BIN_HOME:-~/.local/bin}`, which
the script writes. The plugin folder is named after its version, so a call into it
breaks on the next update. Rerun the script after an update to refresh the copy.

By default the function runs `claude-profile-check --ask`. It asks before every
launch that has a usable credential.

`claude-work --yes` skips the prompt. The function then runs the check with
`--gate`. An expiring credential passes the gate. An expired or missing
credential still stops the launch. The function removes `--yes` from the
arguments, so `claude` never sees it. Only a first argument of `--yes` counts.
Any other argument goes to `claude` unchanged.

With `--yes`, an expiring credential still prints its row with the expiry time.
No deadline line and no prompt follow. Use it only when you already know the
session ends before the expiry. A Keychain credential renews on use. A carried
`token.json` or env token does not, so it will stop at its expiry.

**Automatic stop.** The script asks whether the credential is borrowed. The default
is yes in auth mode and no in config mode. With yes, the last line becomes:

```sh
  local expiry=$(~/.local/bin/claude-profile-check --expiry ~/profiles/work)
  CLAUDE_CONFIG_DIR=~/profiles/work _run_until_deadline "$expiry" claude "$@"
```

See the section on `run-until-deadline`.

Both modes also offer to add the alias or function to `~/.zshrc.local`, the
machine-local file that `~/.zshrc` sources. A linked `~/.zshrc` belongs to
a dotfiles repo, so it stays untouched. The script writes one managed block, backs up the file first, and refuses when the same
name is defined outside the block.

### scripts/run-until-deadline

Stops a session before a borrowed credential can renew. Claude and Codex
profiles both use it. It has two parts:

- `run-until-deadline <epoch-seconds> <command> [args]` becomes the command and
  sends it SIGTERM at the deadline. The setup scripts copy it to
  `${XDG_BIN_HOME:-~/.local/bin}`.
- `_run_until_deadline`, from `scripts/session-deadline.zsh`, sets the deadline to
  the expiry minus 8 minutes. Both tools renew 5 minutes before the expiry, so
  the stop comes 3 minutes before a renewal. The setup scripts add it to `~/.zshrc.local` as
  one managed block that every launch function shares.

What the user sees:

- Inside the last 8 minutes, a launch is refused, also with `--yes`.
- At the deadline, the session ends and a line says why. After Ctrl-Z and `fg`,
  the session still ends, but that line does not appear.
- A task that runs at the deadline is cut off. No warning comes first.
- The deadline is fixed at launch. A fresh credential does not extend it.
- If the machine sleeps past the deadline, the stop comes up to 5 seconds after
  it wakes. A renewal can happen in that gap.
- With no known expiry, the session starts with a warning and has no stop.

Use it only for a borrowed credential. A profile with its own login renews safely.

If `claude` or `codex` is itself a shell function, it must pass the launcher on:
`command ${deadline_launcher[@]} claude "$@"`. Leave the array unquoted. When it is
unset, the quoted form becomes an empty command name and plain `claude` fails.

### scripts/agent-auth-pull

Fetches a profile's credential from the machine that owns it. It covers Codex
and Claude profiles.

```
agent-auth-pull <host> [profile] [--move-from-keychain [--tmux-socket PATH]]
```

`profile` defaults to `host`. The script handles each folder that exists:

| Folder | Fetches from the host | Writes |
|---|---|---|
| `~/.codex-<profile>` | `~/.codex/auth.json` | `auth.json` |
| `~/.claude-<profile>` | `~/.claude/.credentials.json` | `token.json` |

Examples:

```
agent-auth-pull work-mac
agent-auth-pull laptop work
```

The first example uses `work-mac` as the host and as the profile name. The second
fetches from `laptop` into `~/.codex-work` and `~/.claude-work`.

For a Claude profile, the script then runs `claude-profile-refresh <profile-dir>
--install-keychain --force-install`. Claude Code reads the Keychain entry, not
`token.json`. It hides the output of that command.

**Why it beats `scp`.** `scp` overwrites the target even when the fetch is
empty or partial. This script checks the fetch first:

1. The text must be valid JSON.
2. Codex needs `.tokens.refresh_token`. Claude needs `.claudeAiOauth.accessToken`.
3. The script writes a temp file in the same folder, sets mode 600, and renames it.

If a check fails, the old file stays. The script prints `agent-auth-pull: cannot
fetch <remote> from <host>. Kept <target>.`, adds the last line of the ssh
error if there is one, and exits 1. The other profiles still run. A symlinked
target keeps its link, and the script writes the real file.

At the end the script prints one table for the updated profiles:

```
PROFILE              STATUS    EXPIRES      LEFT     CREDENTIAL
.codex-work          ok        12-23 04:42  85h04m   0123abcd4567
.claude-work         ok        12-19 19:57  4h19m    89abcdef0123
```

`EXPIRES` is local time. The script never prints a token.

**When a Mac host keeps the login in its Keychain.** The fetch reads
`~/.claude/.credentials.json`. On macOS, Claude Code stores the login in the
Keychain and uses the file only when the Keychain rejects the write, for example
in an SSH session. No documented setting forces the file. So a `/login` on the
host's desktop can remove the file, and the fetch then fails.

`--move-from-keychain` repairs that before the fetch. It sends
`claude-keychain-to-file` to the host, which does this:

1. Look for the default Keychain entry. If there is none, do nothing.
2. Read the entry inside a tmux server, because SSH cannot open the Keychain.
3. Write it to the file with mode 600.
4. Read the entry again. If it still matches the file, delete the entry.

**It deletes a Keychain entry on another machine.** Get the owner's agreement
first, and tell them that their login is then in a plain file. The option is off
by default. It moves instead of copying, because with two copies a renewal of
one makes the other invalid.

- The entry stays if it is expired, invalid, split over several files, or older
  than the file. It also stays if a renewal runs or the entry changes. One line
  says why. The fetch still runs, and the exit code is 1.
- The host needs `jq` and a tmux server that started in the desktop login
  session. A server started over SSH cannot open the Keychain.
- `--tmux-socket` names a socket on the host. Quote a leading `~`, such as
  `--tmux-socket '~/sockets/main'`.
- A later `/login` on the host can put the login back in the Keychain. Run the
  option again.
- A renewal in the instant between the last check and the delete would be lost.
  The owner then needs a new `/login`.

**Known risk.** A session that runs for the same profile can renew its token
later. That renewal can overwrite the fresh file, and it rotates the refresh
token on the owner machine. End the session before you pull. For Claude, end it
before the access token expires, about 8 minutes ahead.

**Install.** Copy the script to a fixed place, such as `~/.local/bin`. Copy
`claude-profile-refresh`, `claude-profile-check` and `claude-keychain-to-file`
there too. If the script
cannot find `codex-profile-check` next to itself, it searches `PATH`, so copy
that script as well. Never point a shell function at the plugin cache path.
That path holds the plugin version and breaks on the next update.

## Workflows

**A second profile for yourself.** Run the sync script twice against the same
folder, auth mode and config mode, in whichever order. Or run config mode alone
and let the account owner log in. Choose scenario 2 in config mode when the two
profiles are both yours and you want one transcript tree and one prompt history
across them. Choose scenario 1 when the profiles should stay unaware of each
other's work.

**Making an existing profile inherit session state.** The sync script only
carries state into a profile that has none, and reports `kept:` otherwise.
Merging a profile that has already been used is manual, because prompt history
merges on timestamp rather than being replaced. Follow
`references/inherit-existing.md`.

**Handing your config to someone else.** Run config mode into a folder for them.
Do not run auth mode. Answer no to the private items prompt, and choose scenario
1, since scenario 2 would hand them your transcripts. How they end up
authenticated is the ladder above: their carried token is the quickest, a login
is the most durable.

**Receiving somebody's profile.** They give you a folder containing their
`token.json`. Run config mode against it to add your tooling. Never run auth
mode on it, which would overwrite their credential with yours and silently move
their work onto your account. If the token has expired, run the refresh script.

**Resuming a session that another account started.** Profiles that share
`projects` see each other's sessions, but each transcript records the account
that owns it. A resume on another account shows a dialog that offers only a
copy, which leaves two near-identical transcripts. To move the session instead,
follow `references/session-ownership.md`.

**A token that stopped working.** Run `claude-profile-refresh <dir> --check`
first. An expired token with a `refreshToken` present renews. A missing
`refreshToken` means the profile must be logged into again.

## Carried profiles, and how long they last

A carried profile is a folder somebody hands over with their `token.json` in it.
It works, and it is the fallback when the owner cannot log in on this machine,
but it behaves differently from a profile that was logged into, in two ways
worth saying out loud before someone depends on it.

**It stops working sooner than people expect.** Three ceilings apply and the
shortest one wins:

| Ceiling | Typical length | Set by |
|---|---|---|
| The access token, if never refreshed | up to 8h | when the token was minted |
| The refresh-token hard expiry | ~28 days, a fixed date | when the **owner** logged in |
| The owner refreshing on their own machine | hours | their normal usage |

The third one usually decides. The owner's Claude Code refreshes whenever its
access token ages out, and that rotation invalidates the carried copy. Someone
who keeps working kills the token they handed over the same day. The 28-day
figure holds only if they stop using that credential entirely, and it counts
from their login, not from the handover, so a token minted three weeks ago is
already nearly spent.

Refreshing does not buy more time at the top end. The refresh-token expiry is
fixed at login and a refresh does not move it, which was measured rather than
assumed. See `references/mechanics.md`.

**Refreshing it can log the owner out.** Their copy lives on their machine,
where no check here can see it. A refresh rotates the token and supersedes
theirs. `claude-profile-refresh` warns whenever a profile's credential is absent
from the local Keychain, since that absence is the signal it belongs to someone
else, but it cannot ask their permission. Get that before rotating a credential
you did not create.

Run `claude-profile-refresh <dir> --check` before relying on one. It reports the
access token, the hard ceiling with its date, and whether the credential looks
like somebody else's.

Both ceilings go away once Claude Code owns the credential rather than reading it
from a file, which is what options 2 and 3 above do. Neither is free: option 2
rotates the owner's token, and option 3 needs a few minutes of their time. Weigh
that against how long the profile has to keep working.

## Who renews what

Only Claude Code renews a credential, and only when it owns one. A token you
hand it through the environment is yours to manage, and it will not touch it.

| Profile is authenticated by | Renews itself? | Banner shows |
|---|---|---|
| `env.ANTHROPIC_AUTH_TOKEN` in settings.json | No | API Usage Billing |
| A credential in Claude Code's own store | Yes | the real plan |

The evidence for the first row is an outcome the CLI records as
`oauth_401_skipped_user_env_token`: on a 401 it deliberately skips recovery when
the token came from a user-supplied environment variable. The recovery paths it
does have are `recovered_from_keychain` and `recovered_from_disk`.

Renewal is triggered by use, not by a daemon. Nothing renews while the app is
closed, so a profile can sit expired for days and then recover on next launch,
provided it owns its credential.

## One credential on two machines

This is the failure people walk into, and it has no safe version. A renewal
rotates the refresh token, which supersedes every other copy at that instant.

| Setup | What happens |
|---|---|
| Both sides on env tokens | Neither renews. Both stop at expiry. |
| One side owns the credential, the other does not | The owning side renews and rotates. The other is locked out at its next request. |
| Both sides own the credential | They fight. Whichever renews second gets `invalid_grant` and is logged out. |

The lock file that prevents double renewal, `.oauth_refresh.lock`, coordinates
processes against one credential store. It has no reach to another machine, or
to a second store on the same machine.

So two people, or two profiles, cannot share one credential and both keep
working. The only arrangement where every side renews independently is a
separate login per profile. Everything else is a race with a loser.

### A launch check covers the launch, not the session

A launch function can refuse an expired credential and ask before an expiring
one. The check cannot stop a renewal later. Claude Code renews inside the running
session, at the first request after the access token expires. No check runs at
that moment.

A Codex profile mostly gets away with a launch check. Its access token lives for
days, and `codex-profile-check --ask` asks only inside a 24-hour margin. A
session started without a prompt has at least 24 hours before it can renew.

A Claude access token lives at most about 8 hours. Example, with a token that
expires at 16:43:

1. 12:30: the launch check passes. The token has 4 hours left.
2. 16:43: the token expires while the session is still open.
3. If Claude Code owns the credential, it renews and rotates the refresh token.
   Every other copy, including the owner's, stops working.

A launch margin cannot fix this, because no Claude token holds more than 8 hours.
Two setups are safe:

- Pass the token in the environment. Claude Code never renews it, so a session
  past the expiry gets a 401 and stops. Nothing rotates. The banner reads "API
  Usage Billing".
- Let Claude Code own the credential, and end every session before the expiry.
  `claude-profile-check --ask` prints the expiry and a deadline 8 minutes
  before it on every launch. Sessions started some other way, such as a resume
  from another tool, show no deadline. `run-until-deadline` ends the session for
  you, for launches through a function that uses it.

## Things that will bite you

- **Nothing re-reads `settings.json` mid-session.** The token is loaded at
  startup. A hook cannot renew the running session, and no amount of rewriting
  the file will rescue a session that outlives its token. Refresh at launch.
- **`apiKeyHelper` does not work with an OAuth token.** A helper printing a
  valid `sk-ant-oat01-` token makes the CLI hang with no output. This was
  verified against the real binary. Use the static `ANTHROPIC_AUTH_TOKEN` line
  the sync script writes.
- **A carried token is short-lived**, typically around 8 hours. Say this out
  loud when setting one up so the expiry is not a surprise later.
- **`token.json` and `settings.json` hold a live credential.** Both are written
  `600`. Never print their contents, never paste them into a message, and never
  commit a profile folder to a repository.
- **`settings.json` is always a local copy, never a symlink**, because the auth
  line is written into it. Symlinking it would write a credential into the
  source config directory.

`references/mechanics.md` has the underlying details, including the OAuth
endpoint, the Keychain naming rule, and how each claim was verified. Read it
when debugging something the above does not explain.
