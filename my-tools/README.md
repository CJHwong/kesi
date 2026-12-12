# my-tools

Tools I wrote. `mosh-tailcat` and `ssh-route` live here and link into
`~/.local/bin` with `stow -d my-tools <name>`. The others have their own
repos. Each section names the setup a machine needs after the install. That
setup holds private values, so only examples are here.

How `ssh` and `mosh-tailcat` reach a host. ssh-route tries the routes in this order.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "trebuchet ms, verdana, arial, sans-serif", "fontSize": "15px", "edgeLabelBackground": "#ffffff", "clusterBkg": "#f8fafc", "clusterBorder": "#e2e8f0"}, "flowchart": {"curve": "linear", "nodeSpacing": 30, "rankSpacing": 70, "padding": 12}}}%%
flowchart LR
  subgraph client["your machine"]
    direction TB
    mosh("mosh-tailcat")
    route("ssh-route")
  end
  tailcat("2. tailcat")
  lan("1. LAN")
  hop("3. jump host")
  subgraph host["host"]
    direction TB
    moshserver("mosh-server")
    sshd("sshd")
  end
  mosh --> tailcat
  route --> tailcat
  route --> lan
  route --> hop
  tailcat --> moshserver
  tailcat --> sshd
  lan --> sshd
  hop --> sshd

  classDef entry fill:#dbeafe,stroke:#3b82f6,stroke-width:2px,color:#1e3a8a
  classDef lan fill:#dcfce7,stroke:#22c55e,stroke-width:2px,color:#14532d
  classDef tail fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#78350f
  classDef hopc fill:#ede9fe,stroke:#8b5cf6,stroke-width:2px,color:#4c1d95
  classDef moshc fill:#fce7f3,stroke:#ec4899,stroke-width:2px,color:#831843
  class route entry
  class sshd,lan lan
  class tailcat tail
  class hop hopc
  class mosh,moshserver moshc
  linkStyle 0,4 stroke:#ec4899,stroke-width:2px
  linkStyle 1,5 stroke:#f59e0b,stroke-width:2px
  linkStyle 2,6 stroke:#22c55e,stroke-width:2px
  linkStyle 3,7 stroke:#8b5cf6,stroke-width:2px
```

## mosh-tailcat

mosh over [tailcat](https://github.com/tailscale/tailcat), with tmux colours.

- Host: `mosh-tailcat/listener/install.sh --allow <client key>`
- Client: `~/.config/mosh-tailcat/hosts`, see `mosh-tailcat/examples/hosts`
- How it works, the listener, limits and troubleshooting: `mosh-tailcat/README.md`

## ssh-route

An ssh ProxyCommand that tries the LAN, then tailcat, jump and relay routes.

- `~/.ssh/config`, see `ssh-route/examples/ssh_config`
- How routes race: `ssh-route/README.md`

## Remote Come Troll

[Remote Come Troll](https://github.com/CJHwong/remote-come-troll) shows
agent sessions in the macOS menu bar, web console and tmux sidebar.

- Open Settings → Integrations for each machine or run `rc-troll setup`.
- Edit machines in Settings or `~/.config/remote-come-troll/config.toml`.

## PipeDesk

[CJHwong/pipedesk](https://github.com/CJHwong/pipedesk): a menu bar app for
ssh tunnels.

- `~/.config/pipedesk/ssh.json`

## revu

[CJHwong/revu](https://github.com/CJHwong/revu): GitHub pull request review in
the terminal.

- `workspace_dir` in `~/.config/revu/config.yaml`

## slacker.sh

[CJHwong/slacker.sh](https://github.com/CJHwong/slacker.sh): a Slack CLI for
agents.

- A user token in the skill's `.env`

## claude-on-the-fly

[CJHwong/claude-on-the-fly](https://github.com/CJHwong/claude-on-the-fly):
Claude Code over Slack and Telegram.

- `~/.claude-on-the-fly/.env` and `config.yaml`

## agent-seatbelt

[CJHwong/agent-seatbelt](https://github.com/CJHwong/agent-seatbelt): PII hooks
and a macOS sandbox for agents.

- PII hooks: copy `hooks-pii` to `~/.claude/hooks/pii`, and add its hooks to
  the Claude Code settings
- Sandbox: links for `sb` and `~/my.sb`

## gems.sh

[CJHwong/gems.sh](https://github.com/CJHwong/gems.sh): prompt templates for a
local Ollama model. It needs macOS.

- `gems.yml` beside `gems.sh` holds the templates and the settings
- `RESULT_VIEWER_APP="homo"` sends the result to homo
- `./gems.sh -h` lists the templates and the models

## homo

[CJHwong/rs-homo](https://github.com/CJHwong/rs-homo): a native Markdown viewer
for piped and streaming input. It needs macOS.

- `brew install CJHwong/tap/homo`, or build with `cargo install --path .`
- Preferences stay in macOS UserDefaults for the app `homo`
