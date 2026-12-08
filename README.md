# kesi

My tools and settings. `kesi` is Taiwanese Hokkien for 家私, tools or gear.
Every file here works on any of my machines, macOS or Linux, unchanged.
Machine and work settings live elsewhere.

| Folder | Holds |
|---|---|
| `zsh/`, `tmux/`, `git/`, `vim/`, `helix/`, `zed/`, `ghostty/`, `lazygit/` | configs, linked into `~` |
| `snippets/` | optional zsh setup, one tool per folder |
| `my-tools/` | tools I wrote, and the setup my other tools need |
| `plugins/` | Claude Code and Codex skills |
| `claude-ollama/` | a shareable Claude Code profile for local Ollama models |

```mermaid
flowchart LR
  subgraph repo["kesi"]
    configs["zsh, tmux, git, vim, helix,<br>zed, ghostty, lazygit"]
    snippets["snippets/"]
    tools["my-tools/<br>mosh-tailcat, ssh-route"]
    plugins["plugins/"]
    ollama["claude-ollama/"]
  end
  subgraph machine["each machine"]
    dotfiles["dotfiles in ~"]
    confd["~/.config/zsh/conf.d"]
    local["local files, not in the repo:<br>~/.zshrc.local, ~/.tmux.local.conf,<br>~/.gitconfig.local"]
    bin["~/.local/bin"]
    agents["Claude Code and Codex"]
    profile["~/.claude-ollama"]
  end
  configs -- stow --> dotfiles
  snippets -- stow --> confd
  dotfiles -. loads .-> confd
  dotfiles -. loads .-> local
  tools -- stow --> bin
  plugins -- "marketplace<br>CJHwong/kesi" --> agents
  ollama -- install.sh --> profile
  profile -- publish.sh --> ollama
```

## Install

```sh
cd kesi                     # .stowrc: target ~, no folding
stow zsh tmux git vim helix zed ghostty lazygit
stow -d snippets mise rust pnpm      # the optional tools this machine uses
stow -d my-tools mosh-tailcat ssh-route
claude plugin marketplace add CJHwong/kesi
claude plugin install kit@kesi
claude plugin install agent-homes@kesi
claude plugin install distill@kesi
```

Stow refuses to replace a real file. Move it away first. `stow -D <name>`
removes the links.

Each config loads an optional local file, which is not in this repo:
`~/.zshrc.local`, `~/.tmux.local.conf`, `~/.gitconfig.local`.

## Plugins

`plugins/` holds the skills, one plugin per type of task. `kit`, `agent-homes`
and `distill` stay on, because I use them every month. Turn the others on when a
task needs them. Codex uses the same marketplace:
`codex plugin marketplace add CJHwong/kesi`, then `codex plugin add <name>@kesi`.
Installs take a change after a push and a new minor version. To test a change
before that, add the clone itself as the marketplace: `claude plugin marketplace add .`.

## Ollama profile

`claude-ollama/` is a self-contained Claude Code profile for local Ollama
models. It installs into `~/.claude-ollama` and leaves `~/.claude` alone.

```sh
./claude-ollama/install.sh --kesi-path "$PWD"
```

See `claude-ollama/README.md` for the flags and the public rules.

MIT. See `LICENSE`.
