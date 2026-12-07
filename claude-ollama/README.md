# claude-ollama

A small, shareable Claude Code profile for local Ollama models. It installs
into `~/.claude-ollama`, separate from your default `~/.claude`, so your work
plugins and personal instructions do not follow it.

## What is included

- A minimal `settings.json` with `kit` and `distill` from the kesi marketplace, and
  `frontend-design` and `skill-creator` from the built-in Anthropic directory.
- A full, shareable `CLAUDE.md` with the working rules.
- The `/resume-session` command, which runs `kit:resume-session`.
- A status line with the model, context, cost, time and git branch.
- The `claude-ollama` launcher.

## What is not included

- Claude auth, sessions, transcripts, history, plans, or caches.
- Work plugins, internal marketplaces, or personal hooks.
- Secrets. Put them in the live `settings.json`; publish never shares secret-like env names.

## Requirements

- Claude Code CLI.
- Ollama with at least one model.
- Python 3 and git.

## Install

```sh
git clone https://github.com/CJHwong/kesi.git
cd kesi/claude-ollama
./install.sh
```

If you have a local kesi clone:

```sh
./install.sh --kesi-path <your kesi clone>
```

The installer backs up the managed files, syncs `settings.json`, `CLAUDE.md`
and the commands into `~/.claude-ollama`, then installs the plugins in
`plugins/plugins.txt`. It never copies auth or state.

## Log in

```sh
CLAUDE_CONFIG_DIR="$HOME/.claude-ollama" claude
```

## Launch

Add `~/.local/bin` to PATH, then:

```sh
claude-ollama
claude-ollama --model qwen3:32b
```

Plugins linked into `~/.agents/plugins`, or `CLAUDE_PLUGIN_DIR`, load live
with `--plugin-dir`. The launcher skips the flag when that folder is missing.

The model defaults to `deepseek-v4.1-flash:cloud`, or `OLLAMA_MODEL`. The
launcher checks the model with `ollama show` before it starts, so cloud models
work too.

## Customize

- `CLAUDE.md`: fork it or edit the linked copy.
- `plugins/plugins.txt`: add plugins from any marketplace the profile knows.
- `plugins/marketplaces.txt`: add another marketplace.

## Update and publish

The live profile and this snapshot can differ. Each sync compares every
settings entry, `CLAUDE.md` and each command against the value both sides last
agreed on, kept in `~/.claude-ollama/.kesi-sync.json`:

- Only the snapshot changed: `install.sh` takes it.
- Only the live profile changed: `install.sh` keeps it, `publish.sh` shares it.
- Both changed differently: both scripts show the two versions and ask which to
  keep, or to keep yours local-only, or to skip.

`publish.sh` asks before it shares a new live item, and remembers a
"keep local" answer. It never shares `hooks`, `statusLine`, `claudeMdExcludes`,
the kesi marketplace entry, or secret-like env names. For `statusLine`,
install adds the snapshot's only when the profile has none. Without a terminal, a
run that needs an answer lists the questions and changes nothing.

```sh
git pull && ./install.sh   # take snapshot changes
./publish.sh               # share live changes
```

`claude plugin update kit@kesi` updates an installed plugin.

## License

MIT.
