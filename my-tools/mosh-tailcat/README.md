# mosh-tailcat

mosh over [tailcat](https://github.com/tailscale/tailcat). You need no account, no root and no server of your own. tailcat finds a path through NAT and encrypts it with WireGuard. mosh-tailcat carries the mosh session over that path and keeps it alive when the network changes.

## How it works

```
 client                                              host
 mosh-client ──UDP──> link ──TCP──> tailcat forward ═══ tailcat serve ──> mosh-tailcat server ──UDP──> mosh-server
 (127.0.0.1)          (one per       (one per host,      (the listener)    (one per stream)
                       session)       shared)
 ssh ──ProxyCommand nc──────────────> tailcat forward ═══ tailcat serve ──> sshd (port 22)
```

1. `mosh-tailcat <alias>` logs in with ssh through the shared forwarder and starts `mosh-server`.
2. It gives `mosh-client` a local UDP port. The link sends each datagram as one frame on a TCP stream: a 2-byte big-endian length, then the payload. The first frame holds the mosh-server port.
3. On the host, `tailcat serve` starts one `mosh-tailcat server` per stream. It sends each frame to mosh-server as a datagram, and each datagram back as a frame.

### Recovery

A stream is dialing, live or dead. The link never blocks on a dead one.

- A stream dies when the forwarder closes it, when a write cannot finish in 5 seconds, or when mosh-client kept sending for 10 seconds and nothing came back. mosh sends heartbeats both ways in an idle session: in 120-second idle tests, also at 100 ms delay and 20% loss, the stream was never dropped.
- A dead stream closes once, and its late packets are dropped. The dialer makes a new stream at once, then waits 1, 2, 4 seconds and so on, up to 15 seconds, with a random part.
- While no stream is live, packets from mosh-client are dropped, not queued. mosh sends its current state again, so an old packet would only add lag.
- The local UDP port never changes. The new stream reaches a new relay with a new source port, and mosh-server roams to it, because mosh trusts its key, not the address. Neither mosh-client nor mosh-server restarts.

### The shared forwarder

All sessions to one host share one `tailcat forward`. Two tailcat processes with the same client key are one WireGuard peer at two endpoints, and break each other.

- `~/.cache/mosh-tailcat/<alias>.port` holds `<pid> <relay port> <ssh port>`. Older versions read the same file, so its format stays.
- `<alias>.lock` keeps two processes from starting a forwarder at once. A caller waits at most 40 seconds.
- Before a session uses the forwarder, it checks that the pid is a `tailcat forward` of this user for this address, and that sshd's banner comes through it.
- If the banner does not come, the forwarder is replaced at once: after a listener restart, an old forwarder never reaches the host again. Then no session replaces it again for 30 seconds. While the host is down, all sessions together start at most one forwarder per 30 seconds, not one per session per dial. When the host is back, recovery waits at most 30 seconds.
- The probe goes to sshd. If only sshd is down, the forwarder looks broken and is replaced every 30 seconds, and each replacement drops the live mosh streams for a moment. mosh-server survives that.
- A start that fails kills its own child. A start also kills any unrecorded forwarder for the same address.

## Install

The client and the host both need Python 3.9 or later, mosh 1.4, OpenSSH and tailcat. It works on macOS and Linux.

Client:

1. `stow -d my-tools mosh-tailcat`
2. Make `~/.config/mosh-tailcat/hosts` with mode 600: one `<ssh-alias> <tailcat-address>` per line. See `examples/hosts`.
3. Give each alias a `Host` entry in `~/.ssh/config`, so the ssh login knows the user and the key.

Host:

1. `stow -d my-tools mosh-tailcat`
2. Save a server key once, so the address stays the same across restarts: `tailcat genkey --key=default`
3. `listener/install.sh --allow <key>` for each client. On the client, `tailcat printpub` prints the key.
4. The address is in `~/.config/mosh-tailcat/address`. Copy it to the client's hosts file.

### The listener

- **macOS**: a LaunchAgent in `~/Library/LaunchAgents`. It runs while you are logged in, and starts again at login after a reboot. Its logs are in `~/Library/Logs/mosh-tailcat*.log`.
- **Linux**: a systemd user unit. Without lingering, it stops when you log out. To keep it running: `sudo loginctl enable-linger $USER`. systemd before 254 ignores `RestartSteps` and restarts every 15 seconds. Logs: `journalctl --user -u mosh-tailcat`.
- **Running install.sh again** changes nothing when the service file is the same and the listener runs. If the listener is stopped, the script starts it. A new file is checked first, with `plutil -lint` or `systemd-analyze verify`. Then the listener restarts, and the script waits for a fresh address file. If the listener does not start, the script restores the previous file and starts that.
- **A restart drops every stream through the listener.** mosh-server keeps running, and clients redial within seconds. Run install.sh over a route that does not use the listener.
- **To add or revoke a client**, run install.sh with the new list of `--allow` keys. A revoked client cannot connect after the restart.
- **If an upgrade fails** and the script cannot restore the previous file: run `install.sh --print` to see the file it wants, then fix the file or rerun the script with the last good arguments.

## Diagnostics

`mosh-tailcat doctor` writes to stderr and changes nothing. It shows:

- the version of each tool;
- the modes of the hosts file and the cache;
- for each alias: the forwarder pid and age, its ports, whether sshd answers through it, and how many replacements in a row it had;
- the listener on this machine, if it has one;
- the last problems and counters from the log.

It exits 1 when the hosts file is damaged or two aliases share an address.

The client log is `~/.cache/mosh-tailcat/client.log`. It records dials, dead streams and their reasons, forwarder starts and replacements, and counters every 5 minutes and at the end of a session. At 1 MB it moves to `client.log.1`. The forwarder log `<alias>.forward.log` moves aside at 256 KB when a forwarder starts. No log line holds a tailcat address or a mosh key.

## Security

- The tailcat address is a secret, and the listener's `--allow` keys are the access control. Keep the hosts file and the address file at mode 600. The cache folder is made mode 700.
- ssh still checks the host key and authenticates you. mosh still encrypts every datagram with its session key, which only ssh carries.
- The relay sends to `127.0.0.1` only, and only to mosh's port range, 60001 to 60999. That limits what an allowed peer can reach. It does not prove that the port belongs to a mosh session: any local process can listen in that range, and an allowed peer can send it datagrams. Allow only clients you trust with the host.
- Each stream costs the host one Python process. An allowed peer could open many. Each one ends 15 seconds after it opens without a header, or 60 seconds after its last whole frame.
- An alias names files in the cache, so it must start with a letter or digit and hold only letters, digits and `. _ @ -`.
- Terminal colour answers pass to tmux only if they have the exact form `ESC ] 10/11 ; rgb:R/G/B`. Other bytes never reach tmux as typed keys.

## Limits

- **TCP carries the datagrams.** One lost packet holds back the packets behind it until TCP resends it, so packet loss turns into delay, and mosh cannot skip stale state. On a clean path this costs little. See Measurements. The tailcat library can carry UDP (`DialUDPPort`, up to 1232 bytes per datagram), but the `tailcat` command has no client for it. A UDP path would need a small Go helper, which this package does not include.
- `mosh-tailcat proxy` reaches the host's port 22 only.
- The aliases `server`, `doctor` and `proxy` collide with commands.
- Two aliases for one address get two forwarders, which break each other. `doctor` reports it.
- tmux in the session survives a network outage. A reboot of the host, or the end of mosh-server, ends the mosh session. tmux keeps its own sessions only while its server runs: in a test, a killed mosh-server left tmux running, and `mosh-tailcat <alias> -- tmux attach` found the pane still at work.
- The client log and the forwarder log rotate at a fixed size. The listener's log does not: on macOS, `~/Library/Logs/mosh-tailcat.err.log` gets one line per relay and per tailcat connection and grows until you remove it. On Linux, journald limits it.

## Troubleshooting

| Symptom | Check |
|---|---|
| Exit 69 at start | The message names the cause. Run `mosh-tailcat doctor`. |
| "does not reach the host ... kept for Ns" | The host or its listener is down. The forwarder is kept on purpose. Wait, or check the host. |
| "Last contact" in mosh that does not clear | `client.log` shows each dial and why the last stream died. |
| Listener does not start | macOS: `~/Library/Logs/mosh-tailcat.err.log`. Linux: `journalctl --user -u mosh-tailcat`. |

## Measurements

Measured on 2026-12-08. The client ran on an Apple Silicon Mac, and the host ran in a Debian 12 container on the same Mac, with tailcat 0.8.0 and mosh 1.4.0 on both. `tc netem` on the container shaped only the traffic from the host to the client. Echo latency is the time from a keystroke to its echo on screen, with mosh's local echo off, over 100 keystrokes. Real DERP relays, NAT, network switching and a macOS listener were not measured.

Echo latency in ms, p50 / p95 / p99:

| Path | clean | delay 100 ms | loss 5% | delay 100 ms, loss 5% |
|---|---|---|---|---|
| ssh, direct | 13 / 28 / 30 | 120 / 136 / 140 | 14 / 29 / 228 | 122 / 147 / 441 |
| ssh over tailcat | 17 / 30 / 34 | 122 / 141 / 148 | 23 / 35 / 209 | 122 / 142 / 331 |
| mosh, direct UDP | 33 / 43 / 46 | 178 / 189 / 190 | 35 / 45 / 96 | 175 / 192 / 231 |
| mosh-tailcat, before | 37 / 47 / 53 | 173 / 256 / 359 | 39 / 225 / 254 | 180 / 321 / 392 |
| mosh-tailcat, now | 36 / 42 / 46 | 179 / 198 / 205 | 43 / 237 / 246 | 190 / 327 / 409 |

- On a clean path, mosh-tailcat matches direct mosh within a few ms.
- With loss, p95 goes from 45 ms (direct mosh) to about 230 ms. That is the cost of TCP inside the tunnel: a lost packet holds back the ones behind it. The changes here do not remove it. Only a datagram path would.

Recovery: the time from the end of a fault until a keystroke echoes. In every case the session kept the same mosh-server and made no new ssh login.

| Fault | before | now |
|---|---|---|
| Kill the shared forwarder | 6.2 s | 5.8 s |
| Kill the relay on the host | 0.7 s | 0.04 s |
| Restart the listener | never (limit 120 s) | 18 s |
| Network blackhole, 10 s | never (limit 120 s) | 0.3 to 3.9 s in 4 runs |
| Network blackhole, 40 s | never (limit 180 s) | 6 to 42 s in 4 runs |
| Kill the relay 50 times in a row | median 1.07 s | median 0.18 s |

- "Before" never recovers from the last three faults: the old stream stops answering but does not close, and nothing replaced it.
- After a blackhole, part of the time goes to tailcat finding its path again, which varies from run to run.
- Over 50 relay kills, the client's open files, threads and memory stayed flat for both versions.
- Four sessions sharing one forwarder all recovered within 6 s of its death, and one forwarder ran afterwards.
- Mixed versions work. A new client with an old listener recovered like new with new (restart 18 s, blackhole 10 s in 3 s). An old client with a new listener behaves like the old client: the recovery comes from the client.

Startup until the remote command runs: 2.7 s warm and 3.3 s with a new forwarder, before and now. Direct mosh takes 1.6 s. ssh over tailcat takes 0.8 s warm and 2.2 s cold.

## Tests

```sh
/usr/bin/python3 -m unittest discover -s my-tools/mosh-tailcat/tests
```

The tests use fake tailcat, launchctl and systemctl programs, and loopback sockets. They need no network and touch no service.
