# my-tools

Tools I wrote. `mosh-tailcat` and `ssh-route` live here and link into
`~/.local/bin` with `stow -d my-tools <name>`. The others have their own
repos. Each section names the setup a machine needs after the install. That
setup holds private values, so only examples are here.

How `ssh` and `mosh-tailcat` reach a host. ssh-route tries the routes in this order.

```mermaid
flowchart TB
  subgraph client["client"]
    ssh["ssh host"] --> route["ssh-route<br>(ProxyCommand)"]
    mosh["mosh-tailcat alias"]
    proxy["mosh-tailcat proxy"]
    forwarder["tailcat forwarder<br>(one per host, shared)"]
  end
  hop["jump or relay host"]
  subgraph host["host"]
    listener["listener (tailcat serve)"]
    sshd["sshd :22"]
    relay["mosh-tailcat server<br>(UDP relay)"]
    moshserver["mosh-server"]
  end
  route -- "1. direct, on the LAN" --> sshd
  route -- "2. tailcat:alias" --> proxy --> forwarder
  route -- "3. jump: or relay:" --> hop --> sshd
  mosh -- "ssh login that starts mosh-server,<br>then mosh UDP in TCP frames" --> forwarder
  forwarder == "tailcat" ==> listener
  listener --> sshd
  listener --> relay -- UDP --> moshserver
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
