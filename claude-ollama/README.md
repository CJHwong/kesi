# claude-ollama

A small, shareable Claude Code profile for local Ollama models. It installs
into `~/.claude-ollama`, separate from your default `~/.claude`, with its own startup instructions and plugin settings.

## What is included

- A minimal `settings.json` with `kit` and `distill` from the kesi marketplace, and
  `frontend-design` and `skill-creator` from the built-in Anthropic directory.
- Three [mods](mods/README.md): `quick-messages`, `status-card` and `maomao`, the cat.
  Remove one with `claude plugin uninstall maomao@kesi` in this profile.
- A full, shareable `CLAUDE.md` with the working rules.
- A status line with the model, context, cost, time and git branch.
- The `claude-ollama` launcher.
- Two custom Claude Code color themes in `themes/`: Moss Light and Moss Dark,
  from the [Remote Come Troll](https://github.com/CJHwong/remote-come-troll) palette.
  The setting selects `custom:moss-dark`. Run `/theme` to pick another one.
- An example hook, [image-guard](hooks/image-guard/README.md), for models that cannot read
  images. It is off: `install.sh` does not install it.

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

The installer backs up the managed files, syncs `settings.json`, `CLAUDE.md`,
the commands and the themes into `~/.claude-ollama`, then installs the plugins in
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

- `instructions/CLAUDE.md` holds the public rules. Install copies them to the profile's `CLAUDE.md`. Publish syncs its complete text, so keep it shareable.
- For private preferences, place the relevant Markdown files under `~/.agents/me/`. The profile reads matching files on demand. Installation also works with that folder absent.
- Keep personal writing samples, team and project information, machine-specific workflows, and real correction examples in those private files. A file opened for a task becomes part of that model session. Keep credentials in a credential store.
- `plugins/plugins.txt`: add plugins from any marketplace the profile knows.
- `plugins/marketplaces.txt`: add another marketplace.

## Update and publish

The live profile and this snapshot can differ. Each sync compares every
settings entry, `CLAUDE.md`, each command and each theme file against the value both sides last
agreed on, kept in `~/.claude-ollama/.kesi-sync.json`:

- Only the snapshot changed: `install.sh` takes it.
- Only the live profile changed: `install.sh` keeps it, `publish.sh` shares it.
- Both changed differently: both scripts show the two versions and ask which to
  keep, or to keep yours local-only, or to skip.

`publish.sh` asks before it shares a new live item, and remembers a
"keep local" answer. Machine-specific permissions, approval preferences, hooks, status line settings, credential helpers, marketplace overrides, and private connection settings stay local. Install can seed a missing setting from the public defaults. Sync skips links to private files in both directions. Without a terminal, a run that needs an answer lists the questions and changes nothing.

```sh
git pull && ./install.sh   # take snapshot changes
./publish.sh               # share live changes
```

`claude plugin update kit@kesi` updates an installed plugin.

The synthetic [judgment evals](evals/evals.json) cover agreement, disagreement, incomplete evidence, and design review. Each case specifies the input and the observable pass criteria.

Review the repository diff before committing, including changes to commands and scripts. The privacy checker in the parent repository flags known patterns and locally configured private words. Review prose for context that a pattern cannot identify.

## License

MIT.
