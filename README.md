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
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "trebuchet ms, verdana, arial, sans-serif", "fontSize": "15px", "lineColor": "#64748b", "edgeLabelBackground": "#ffffff", "clusterBkg": "#f8fafc", "clusterBorder": "#cbd5e1", "titleColor": "#0f172a"}, "flowchart": {"curve": "basis", "nodeSpacing": 28, "rankSpacing": 90, "padding": 14}}}%%
flowchart LR
  subgraph repo["kesi repo"]
    direction TB
    configs("zsh, tmux, git, vim,<br>helix, zed, ghostty, lazygit")
    snippets("snippets/")
    tools("my-tools/<br>mosh-tailcat<br>ssh-route")
    plugins("plugins/")
    ollama("claude-ollama/")
  end
  subgraph machine["each machine"]
    direction TB
    dotfiles("dotfiles in ~")
    confd("~/.config/zsh/conf.d<br><i>.zshrc loads it</i>")
    bin("~/.local/bin")
    agents("Claude Code and Codex")
    profile("~/.claude-ollama")
    local("~/.zshrc.local, ~/.tmux.local.conf,<br>~/.gitconfig.local<br><i>machine settings, not in the repo</i>")
  end

  configs -- stow --> dotfiles
  snippets -- stow --> confd
  tools -- stow --> bin
  plugins -- marketplace --> agents
  ollama -- install.sh --> profile
  profile -.->|publish.sh| ollama
  dotfiles -.->|loads| local

  classDef cfg fill:#dbeafe,stroke:#3b82f6,stroke-width:2px,color:#1e3a8a
  classDef snip fill:#dcfce7,stroke:#22c55e,stroke-width:2px,color:#14532d
  classDef tool fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#78350f
  classDef plug fill:#ede9fe,stroke:#8b5cf6,stroke-width:2px,color:#4c1d95
  classDef oll fill:#fce7f3,stroke:#ec4899,stroke-width:2px,color:#831843
  classDef private fill:#f1f5f9,stroke:#94a3b8,stroke-width:2px,stroke-dasharray:5 4,color:#475569
  class configs,dotfiles cfg
  class snippets,confd snip
  class tools,bin tool
  class plugins,agents plug
  class ollama,profile oll
  class local private
  linkStyle 0 stroke:#3b82f6,stroke-width:2px
  linkStyle 1 stroke:#22c55e,stroke-width:2px
  linkStyle 2 stroke:#f59e0b,stroke-width:2px
  linkStyle 3 stroke:#8b5cf6,stroke-width:2px
  linkStyle 4,5 stroke:#ec4899,stroke-width:2px
  linkStyle 6 stroke:#94a3b8,stroke-width:1.5px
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
