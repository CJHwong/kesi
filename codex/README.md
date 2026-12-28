# codex

Shared Codex configuration for kesi. It installs into `$CODEX_HOME`
(default `~/.codex`) and leaves local machine settings there.

## What is included

- `instructions/AGENTS.md`, installed as `$CODEX_HOME/AGENTS.md`. The working
  rules match `claude-ollama/instructions/CLAUDE.md`, with `apply_patch` added
  for Codex file edits.
- `settings/config.toml` with common settings: model, reasoning effort,
  context limits, status line, features, and the Moss Dark theme.
- Two custom Codex syntax themes in `themes/`: Moss Light and Moss Dark. Run
  `/theme` in Codex to select one. The snapshot selects `moss-dark`.

## What is not included

Local settings in `$CODEX_HOME/config.toml` stay on the machine. These include
sandbox and approval modes, the `notify` command, model providers, plugins,
MCP servers, project trust, hooks, auth, sessions, and history. Ollama setup
is not included.

## Install

Requirements: Codex CLI, Python 3.11 or later, and git.

```sh
./install.sh
./install.sh --config-dir <dir>
```

The installer backs up the managed files, syncs `config.toml`, `AGENTS.md`,
and `themes/` into `$CODEX_HOME` (default `~/.codex`), then records the state
in `$CODEX_HOME/.kesi-sync.json`. It never copies auth or session state.

Codex profiles that link `AGENTS.md` or `config.toml` to `~/.codex` read the
installed files through those links.

## Update and publish

Each sync compares every managed setting, `AGENTS.md`, and each theme file
against the value both sides last agreed on, kept in
`$CODEX_HOME/.kesi-sync.json`:

- Only the snapshot changed: `install.sh` takes it.
- Only the live profile changed: `install.sh` keeps it, `publish.sh` shares it.
- Both changed differently: both scripts show the two versions and ask which to
  keep, to keep yours local-only, or to skip.

Only keys present in `settings/config.toml` or in the sync state are managed.
Other keys in the live `config.toml` stay local and never sync. Hooks,
providers, sandbox and approval settings, plugins, MCP servers, and trust stay
local even when a snapshot lists them.

```sh
./publish.sh
./publish.sh --config-dir <dir>
```

## Themes

Codex loads custom themes from `$CODEX_HOME/themes/<name>.tmTheme`. Each file
is a TextMate theme. The snapshot sets:

```toml
[tui]
theme = "moss-dark"
```

## License

MIT.
