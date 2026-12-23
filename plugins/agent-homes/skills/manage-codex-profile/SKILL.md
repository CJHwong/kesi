---
name: manage-codex-profile
description: "Create an isolated Codex profile home (CODEX_HOME) with auth, config, and optional shared history."
---

# Codex profile homes

A Codex profile is a directory that `CODEX_HOME` points at. Codex resolves
`config.toml`, `auth.json`, `sessions`, and the state databases under that
directory. This skill builds one from an existing `~/.codex`.

## The script

```
<this-skill-directory>/scripts/codex-profile-sync
```

Run it in a terminal. It opens with a setup mode:

- `1` auth copies an existing `auth.json` into the profile.
- `2` config carries config, and optionally history.

Auth mode asks two questions: profile folder, then source CODEX_HOME.

Config mode asks five: profile folder, source CODEX_HOME, scenario, sync mode,
then whether to carry private items. Scenario `2` is the default. It shares
conversation history with the profile. Use it only for a second profile of your
own. A profile for somebody else gets scenario `1`.

Then launch it:

```
CODEX_HOME=~/profiles/work codex
```

## Scenario 1: config only

The profile gets the config items and keeps its own history.

| Item | Why |
|---|---|
| `AGENTS.md` | instructions, and in this setup a link to `~/.claude/CLAUDE.md` |
| `config.toml` | model, providers, feature flags, plugin enablement, project trust |
| `hooks.json` | hook commands |
| `rules` | rule files |
| `agents` | agent definitions, often a link to `~/.agents/agents` |
| `skills` | skills, often a link to `~/.agents/skills` |
| `plugins` | installed plugin records |
| `ollama-launch.config.toml` | local provider config |

Items after `[private]` are carried only when you opt in. The bundled list marks
`memories` private.

## Scenario 2: everything

The same config, plus the session-state items in
`scripts/inherited-items.txt`. These are always symlinked, never copied. A
copied rollout tree diverges the moment either profile runs.

| Item | Why |
|---|---|
| `sessions` | rollout files |
| `session_index.jsonl` | thread titles |
| `history.jsonl` | prompt history |
| `shell_snapshots` | per-session shell state |
| `state_5.sqlite` | thread index |
| `thread_history_1.sqlite` | thread turns |

What that means:

- Both profiles read and write one history. A new thread in either appears in both.
- `resume` lists every shared thread. The picker filters by the current directory, so use `resume --all` to see them all.
- Both daemons write one SQLite file. Never resume the same thread in both at once. `thread-writer-locks` is per home and will not stop that.
- Heavy parallel use can surface `SQLITE_BUSY`. Stop one daemon if it does.

### Why the databases can be symlinked

SQLite resolves a symlinked database to its real path, so both profiles use one
`state_5.sqlite-wal` and one `-shm`. Tested on macOS: two connections through
different paths wrote one `real.db-wal` and saw each other's rows. A separate
WAL per path would be silent corruption. Do not replace this with a copied
database that leaves the WAL behind.

## What it never carries

| Item | Why |
|---|---|
| `auth.json` | carried only by auth mode. Config mode never touches it. Two profiles on one credential are one identity in two places. |
| `installation_id` | identifies one install |
| `.codex-global-state.json` | window and workspace state, rewritten by the app |
| `browser-profiles` | cookies and logged-in sessions |
| `logs_*`, `goals_*`, `memories_*`, `queue_*` | per-profile runtime databases |
| `model.json`, `models_cache.json` | written by the CLI |
| `thread-writer-locks`, `tui-thread-reference-capabilities` | live process state |
| `app-server-*`, `packages`, `vendor_imports` | runtime and regenerated downloads |
| `.stfolder`, `.stignore` | Syncthing markers |

The item lists refuse `auth.json`, `installation_id`,
`.codex-global-state.json`, and `browser-profiles`. They also refuse session
state in the shared list, so history can only arrive through the scenario
prompt.

## Existing history

Scenario 2 keeps a profile that already has its own records and reports `kept:`.
Linking over them would discard them. To replace them by hand, follow
`references/inherit-existing.md`. That procedure takes a backup first. The old
sessions stay in the backup and are not merged.

## Auth mode

Auth mode copies `<source>/auth.json` into the profile and writes it mode 600.
It keeps an existing credential as `auth.json.previous` before replacing it.

Copying a credential makes one identity live in two places. If Codex rotates
the refresh token, the first home to refresh can log the other out. That
rotation was not measured on Codex; treat it as the OAuth norm. When both homes
must keep working, log in inside the profile instead:

```
CODEX_HOME=~/profiles/work codex login
```

Config mode never reads or moves `auth.json`.

To fetch a fresh `auth.json` from the machine that owns it, use `agent-auth-pull`
from the `manage-claude-profile` skill, for example `agent-auth-pull laptop work`.
It checks the fetch before it replaces the file. See the section on
`agent-auth-pull` in that skill for the risks and the install steps.

## Expiry and duplicates

`scripts/codex-profile-check` reports the access-token expiry and duplicate
credentials across every `~/.codex*` home.

```
codex-profile-check [PROFILE ...] [--margin-hours N] [--gate] [--ask] [--quiet] [--json] [--expiry]
```

Each home prints one row. The columns match `claude-profile-check`, so mixed
output lines up:

```
.codex-work          ok        12-22 20:36  84h59m   0123abcd4567 chatgpt
```

- Columns: profile, status, expiry (local time), time left, credential id, detail.
- The detail column holds the auth mode.
- Default margin: 24 hours.
- Exit `0` usable, `10` expiring, `11` expired or missing.
- `--gate` lets an expiring credential pass, so a launch wrapper warns but still starts.
- The credential id is a hash of the refresh token. Two homes with the same id share one credential, and one refresh can log out the other.
- No token and no email are printed.
- `--expiry` prints only the earliest access expiry, in epoch seconds. It prints nothing when no expiry is known.

The check is read-only. It never refreshes. Launching Codex is what can trigger
a refresh, and for a copied credential that rotation can log out the source.

Auth mode runs the check after it copies a credential. Both modes then offer a
launch function instead of an alias:

```
codex-work() {
  # --yes: no prompt, but an expired credential still stops the launch.
  local check=--ask
  [[ $1 == --yes ]] && { check=--gate; shift; }
  ~/.local/bin/codex-profile-check --quiet "$check" "$HOME/.codex-work" || return 1
  CODEX_HOME="$HOME/.codex-work" codex "$@"
}
```

By default the function runs `codex-profile-check --ask`.

`codex-work --yes` skips the prompt. The function then runs the check with
`--gate`. An expiring credential passes the gate. An expired or missing
credential still stops the launch. The function removes `--yes` from the
arguments, so `codex` never sees it. Only a first argument of `--yes` counts.
Any other argument goes to `codex` unchanged.

The function calls a copy of the check at `${XDG_BIN_HOME:-~/.local/bin}`, which
the script writes when it emits the function. An installed skill sits in a
plugin cache folder named after its version, so a call into this skill's folder
breaks on the next plugin update. Rerun the script after an update to refresh
the copy.

The function checks one profile, so an expired unrelated home does not block
the launch. `--ask` stops an expired credential. An expiring credential prints a
warning and asks, default no, because launching can refresh the token and log
out a copy. In a non-interactive shell, expiring refuses without asking.

**Automatic stop.** The script asks whether the credential is borrowed. The default
is yes in auth mode and no in config mode. With yes, the last line becomes:

```sh
  local expiry=$(~/.local/bin/codex-profile-check --expiry "$HOME/.codex-work")
  CODEX_HOME="$HOME/.codex-work" _run_until_deadline "$expiry" codex "$@"
```

The session then ends 15 minutes before the expiry. Codex 0.179.0 renews 5
minutes before it. The section on `run-until-deadline` in the
`manage-claude-profile` skill gives the behaviour and the limits.

Both modes also offer to add the alias or function to `~/.zshrc.local`, the
machine-local file that `~/.zshrc` sources. A linked `~/.zshrc` belongs to
a dotfiles repo, so it stays untouched. The script writes one managed block:

```
# >>> codex-profile codex-work >>>
...
# <<< codex-profile codex-work <<<
```

It backs up the file first. A definition of the same name outside the block
stops the write, because zsh resolves the first definition and the new one
would never run.

## Custom lists

Both lists resolve in this order:

1. `CODEX_PROFILE_SHARED_ITEMS` or `CODEX_PROFILE_INHERITED_ITEMS`, if set, pointing at a file.
2. `$XDG_CONFIG_HOME/codex-profile/shared-items.txt` or `inherited-items.txt`, default `~/.config/...`.
3. The bundled files in `scripts/`.

Put personal lists at the `~/.config` path. An update to this skill then does
not overwrite them.

## Verify a profile

```
CODEX_HOME=<dir> codex doctor
CODEX_HOME=<dir> codex debug prompt-input 'hello' | head -40
CODEX_HOME=<dir> codex resume --all
```

`doctor` proves that Codex loaded `<dir>/config.toml` and resolved state under
`<dir>`. `debug prompt-input` lists the skills Codex found through the linked
`skills` directory. `resume --all` lists every thread in the shared history,
without the cwd filter.
