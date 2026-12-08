# my-tools

Tools I wrote. `mosh-tailcat` and `ssh-route` live here and link into
`~/.local/bin` with `stow -d my-tools <name>`. The others have their own
repos. Each section names the setup a machine needs after the install. That
setup holds private values, so only examples are here.

How `ssh` and `mosh-tailcat` reach a host. ssh-route tries the routes in this order.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "trebuchet ms, verdana, arial, sans-serif", "fontSize": "15px", "lineColor": "#64748b", "edgeLabelBackground": "#ffffff", "clusterBkg": "#f8fafc", "clusterBorder": "#cbd5e1", "titleColor": "#0f172a"}, "flowchart": {"nodeSpacing": 36, "rankSpacing": 60, "padding": 14}}}%%
flowchart TB
  subgraph client["your machine"]
    direction TB
    ssh("ssh host")
    mosh("mosh-tailcat alias")
    route("ssh-route<br><i>ProxyCommand</i>")
    proxy("mosh-tailcat proxy")
    forwarder("tailcat forwarder<br><i>one per host, shared</i>")
  end
  hop("jump or relay host")
  subgraph host["host"]
    direction TB
    listener("listener<br><i>tailcat serve</i>")
    sshd("sshd :22")
    relay("mosh-tailcat server<br><i>UDP relay</i>")
    moshserver("mosh-server")
  end

  ssh --> route
  route -->|"1 direct, on the LAN"| sshd
  route -->|"2 tailcat"| proxy
  proxy --> forwarder
  route -->|"3 jump or relay"| hop
  hop --> sshd
  mosh -->|"login, then mosh packets"| forwarder
  forwarder ==>|tailcat| listener
  listener --> sshd
  listener --> relay
  relay --> moshserver

  classDef entry fill:#e0f2fe,stroke:#0284c7,stroke-width:2px,color:#0c4a6e
  classDef lan fill:#dcfce7,stroke:#22c55e,stroke-width:2px,color:#14532d
  classDef tail fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#78350f
  classDef hopc fill:#ede9fe,stroke:#8b5cf6,stroke-width:2px,color:#4c1d95
  classDef mosh fill:#fce7f3,stroke:#ec4899,stroke-width:2px,color:#831843
  class ssh,route entry
  class sshd lan
  class proxy,forwarder,listener tail
  class hop hopc
  class mosh,relay,moshserver mosh
  linkStyle 0 stroke:#0284c7,stroke-width:2px
  linkStyle 1 stroke:#22c55e,stroke-width:2px
  linkStyle 2,3 stroke:#f59e0b,stroke-width:2px
  linkStyle 4,5 stroke:#8b5cf6,stroke-width:2px
  linkStyle 6 stroke:#ec4899,stroke-width:2px
  linkStyle 7 stroke:#f59e0b,stroke-width:3px
  linkStyle 8 stroke:#f59e0b,stroke-width:2px
  linkStyle 9,10 stroke:#ec4899,stroke-width:2px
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

## agent-stat

[CJHwong/agent-stat](https://github.com/CJHwong/agent-stat): a menu bar panel
and tmux sidebar for agent sessions.

- `python3 install.py --apply`, then the sidebar installer
- `~/.config/agent-stat/routes.json`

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
