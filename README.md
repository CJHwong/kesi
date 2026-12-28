# kesi

My tools and settings. `kesi` is Taiwanese Hokkien for 家私, tools or gear.
Every file here works on any of my machines, macOS or Linux, unchanged.
Machine and work settings live elsewhere.

| Folder | Holds |
|---|---|
| `zsh/`, `tmux/`, `git/`, `vim/`, `helix/`, `zed/`, `ghostty/`, `lazygit/` | configs, linked into `~` |
| `ssh/` | agent rules for `~/.ssh`, linked into `~`. Keys and `config` stay out of this repo. |
| `snippets/` | optional zsh setup, one tool per folder |
| `my-tools/` | tools I wrote, and the setup my other tools need |
| `plugins/` | Claude Code and Codex skills, and one hook for both |
| `claude-ollama/` | my example Claude Code setup, run on Ollama models, with three mods |
| `codex/` | shared Codex settings, AGENTS.md rules, and Moss themes for `~/.codex` |

How the tools wrap and connect, from my Mac to a remote machine.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "trebuchet ms, verdana, arial, sans-serif", "fontSize": "15px", "edgeLabelBackground": "#ffffff"}, "flowchart": {"curve": "basis", "nodeSpacing": 24, "rankSpacing": 50, "padding": 14}}}%%
flowchart LR
  subgraph mac["your Mac"]
    direction TB
    subgraph ghostty["Ghostty"]
      shim("<b>zsh</b><br>ssh and mosh shims<br><i>helix, vim, lazygit,<br>mise, bun, rust ...</i>")
    end
    zed("Zed")
  end
  subgraph mine["my tools"]
    panel("Remote Come Troll<br>menu bar")
    pipedesk("PipeDesk")
    mt("mosh-tailcat<br><i>runs mosh-client</i>")
    subgraph ssh["ssh"]
      route("ssh-route<br><i>ProxyCommand</i>")
    end
  end
  subgraph net["network"]
    direction TB
    tailcat("tailcat")
    lan("LAN or jump host")
  end
  subgraph host["remote machine"]
    direction TB
    moshserver("mosh-server")
    sshd("sshd")
    subgraph tmux["tmux"]
      agents("Claude Code, Codex<br><i>kesi plugins</i>")
      sidebar("Remote Come Troll sidebar")
    end
  end

  shim -->|login| mt
  panel -->|attach| mt
  panel -->|events| ssh
  pipedesk -->|port forwards| ssh
  mt --> tailcat
  route --> tailcat
  route --> lan
  tailcat --> moshserver
  tailcat --> sshd
  lan --> sshd
  moshserver --> tmux
  sshd --> tmux

  classDef app fill:#dbeafe,stroke:#3b82f6,stroke-width:2px,color:#1e3a8a
  classDef quiet fill:#ffffff,stroke:#93c5fd,stroke-width:1.5px,color:#1e3a8a
  classDef tool fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#78350f
  classDef netc fill:#dcfce7,stroke:#22c55e,stroke-width:2px,color:#14532d
  classDef hostc fill:#fce7f3,stroke:#ec4899,stroke-width:2px,color:#831843
  class shim app
  class zed quiet
  class panel,pipedesk,mt,route,sidebar tool
  class tailcat,lan netc
  class moshserver,sshd,agents hostc
  style mac fill:#f8fafc,stroke:#cbd5e1
  style mine fill:#fffdf5,stroke:#fcd34d,stroke-width:2px,color:#78350f
  style net fill:#f8fafc,stroke:#cbd5e1
  style host fill:#f8fafc,stroke:#cbd5e1
  style ghostty fill:#eff6ff,stroke:#93c5fd,stroke-width:2px,color:#1e3a8a
  style ssh fill:#fffbeb,stroke:#fcd34d,stroke-width:1.5px,color:#78350f
  style tmux fill:#fdf2f8,stroke:#f9a8d4,stroke-width:2px,color:#831843
  linkStyle 0 stroke:#3b82f6,stroke-width:2px
  linkStyle 1,2,3,4,5,6 stroke:#f59e0b,stroke-width:2px
  linkStyle 7,8,9 stroke:#22c55e,stroke-width:2px
  linkStyle 10,11 stroke:#ec4899,stroke-width:2px
```

## Install

```sh
cd kesi                     # .stowrc: target ~, no folding
stow zsh tmux git vim helix zed ghostty lazygit ssh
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

### Copy from remote tmux over Mosh

Install the [tmux config](tmux/.tmux.conf) on the remote host. In Codex,
drag to copy text or double-click a word. For a full response, run `/copy`,
select the response and press Enter. Paste on the machine running your terminal.

If Codex reports a copy but the local clipboard stays unchanged, check that
the remote `~/.tmux.conf` points to this checkout. For a session that was
already open when you updated the config, run `tmux source-file ~/.tmux.conf`
on the remote host. Press `Ctrl+b` then `d` to detach and run
`tmux attach -t <session>` to rejoin. The new client reads the clipboard
setting when it attaches. Running jobs continue.

## Plugins

`plugins/` holds the skills, one plugin per type of task. `kit`, `agent-homes`
and `distill` stay on, because I use them every month. Turn the others on when a
task needs them. Codex uses the same marketplace:
`codex plugin marketplace add CJHwong/kesi`, then `codex plugin add <name>@kesi`.
Installs take a change after a push and a new minor version. To test a change
before that, add the clone itself as the marketplace: `claude plugin marketplace add .`.

`bash-guard` is a hook. It refuses or asks before a shell
command that destroys work or skips git hooks. See `plugins/bash-guard/README.md`.

## Ollama profile

`claude-ollama/` is a self-contained Claude Code profile for local Ollama
models. It installs into `~/.claude-ollama` and leaves `~/.claude` alone.

```sh
./claude-ollama/install.sh --kesi-path "$PWD"
```

See `claude-ollama/README.md` for the flags and the public rules.

## Codex profile

`codex/` holds shared Codex settings, the working rules as `AGENTS.md`, and
the Moss themes. It installs into `${CODEX_HOME:-~/.codex}` and keeps local
settings there.

```sh
./codex/install.sh
```

See `codex/README.md` for the sync rules and themes.

MIT. See `LICENSE`.
