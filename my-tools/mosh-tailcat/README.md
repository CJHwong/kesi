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

- A stream dies when the forwarder closes it, when a write cannot finish in 5 seconds, or when mosh-client kept sending for 10 seconds and no whole frame came back. A stream that brings only a byte now and then still counts as silent. mosh sends heartbeats both ways in an idle session: in 120-second idle tests, also at 100 ms delay and 20% loss, the stream was never dropped.
- A dead stream closes once, and its late packets are dropped. One packet that was already on its way can still reach mosh-client, which drops it as old. The dialer makes a new stream at once, then waits 1, 2, 4 seconds and so on, up to 15 seconds, with a random part. It keeps dialing after any number of failures.
- A stream that ends after a newer one replaced it does not count as a failure.
- While no stream is live, packets from mosh-client are dropped, not queued. mosh sends its current state again, so an old packet would only add lag.
- A new session starts mosh-client only after the first dial has ended, at most 10 seconds later. Its first packet then finds a live stream. If that packet is dropped, mosh-client shows "Nothing received from server" and sends again only after about 3 seconds. Measured on a real host: the prompt came after 4.6 s with the banner before this change, and after 1.7 to 2.0 s with no banner after it.
- The local UDP port never changes. The new stream reaches a new relay with a new source port, and mosh-server roams to it, because mosh trusts its key, not the address. Neither mosh-client nor mosh-server restarts.

### The shared forwarder

All sessions to one tailcat address share one `tailcat forward`, whatever alias they use. Two tailcat processes with the same client key are one WireGuard peer at two endpoints, and break each other.

- The forwarder's files in `~/.cache/mosh-tailcat` are named after a hash of the address, `fw-<hash>`, not after the alias. Two aliases for one address use one forwarder.
- `fw-<hash>.port` holds `<pid> <relay port> <ssh port>`. `fw-<hash>.started` holds the start time of that pid, so a pid that a later process took is never used or killed as the forwarder.
- `<alias>.port` gets the same 3 numbers. Older versions read only that file. A new version also reads it, so during an upgrade it uses a forwarder that an older version started. An older version that still runs uses only that file, so another alias of the same address can still start a second forwarder until the older processes end. Start new sessions after an upgrade.
- `fw-<hash>.lock` keeps two processes from starting a forwarder at once. A caller also takes `<alias>.lock`, the lock of older versions, so an older process cannot change the records at the same time. A caller waits at most 40 seconds for each lock.
- Before a session uses the forwarder, it checks that the pid is a `tailcat forward` of this user for this address. Then it checks the transport: it opens the relay port and sends a header for port 0. The host's relay hangs up at once. Any answer, also that hang-up, means the path to the host works. Measured: a live path answers in 0.05 to 0.4 seconds. A dead path, or a listener that restarted, never answers, and the probe gives up after 5 seconds.
- sshd is not part of this check. A forwarder whose path works stays, also when sshd is down. `doctor` checks sshd on its own.
- A forwarder younger than 15 seconds is still starting, since its first handshake can take as long as a probe. Sessions use it without a probe and never replace it.
- If the transport of an older forwarder does not answer, the forwarder is replaced at once: after a listener restart, an old forwarder never reaches the host again. Then no session replaces it again for 30 seconds. While the host is down, all sessions together start at most one forwarder per 30 seconds, not one per session per dial. When the host is back, recovery waits at most 30 seconds.
- A start that fails kills its own child. A start also kills any unrecorded forwarder for the same address. A replacement kills the old pid only if it is still the recorded forwarder.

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

### Paste a local image into remote tmux

Install the [Remote Come Troll runtime](https://github.com/CJHwong/remote-come-troll/blob/main/docs/guides.md#paste-images)
on both machines. On the client, open a fresh shell and connect with
`mosh-tailcat <alias>` or `mosh-tailcat --ssh <alias>`. With the
[zsh functions](../../zsh/.zshrc), `ssh <alias>` and `mosh <alias>` use
Mosh for configured hosts. Use `ssh -t <alias>` for SSH.

Attach to tmux on the default socket. Copy a screenshot locally, focus a
Claude Code or Codex prompt and press **Ctrl+V**. Review the draft before
pressing Enter. Remote Come Troll shrinks the image locally and sends it
over a separate SSH connection after verifying the focused pane. Keep
using the terminal’s usual shortcut for text.

Reconnect existing clients to enable the shortcut. Running tmux sessions
can stay open. If the local runtime is missing or too old, logins still
work without the shortcut.

### The listener

- **macOS**: a LaunchAgent in `~/Library/LaunchAgents`. It runs while you are logged in, and starts again at login after a reboot. Its logs are in `~/Library/Logs/mosh-tailcat*.log`.
- **Linux**: a systemd user unit. Without lingering, it stops when you log out. To keep it running: `sudo loginctl enable-linger $USER`. systemd before 254 ignores `RestartSteps` and restarts every 15 seconds. Logs: `journalctl --user -u mosh-tailcat`.
- **Running install.sh again** changes nothing when the service file is the same and the listener is healthy: it runs, and it wrote its address after it started. A listener that is stopped, or that wrote no address since it started, is restarted. A new file is checked first, with `plutil -lint` or `systemd-analyze verify`. Then the listener restarts, and the script waits for a fresh address file.
- **If the new listener does not start**, or the run gets INT, TERM or HUP, the script puts back the previous file and the previous state of the listener. A signal during that undo waits until the undo ends. After a failed first install, it removes the service file and stops the listener, so nothing stays.
- **The service file is replaced in one step**: the script writes a temporary file next to it and renames it. A service file that is a link stays a link, and the file it points to gets the new content.
- **Two runs at once take turns.** A run holds `~/.config/mosh-tailcat/install.lock` and waits up to 120 seconds for another run. A lock whose run is gone is taken over.
- **A restart drops every stream through the listener.** mosh-server keeps running, and clients redial within seconds. Run install.sh over a route that does not use the listener.
- **To add or revoke a client**, run install.sh with the new list of `--allow` keys. A revoked client cannot connect after the restart.
- **If an upgrade fails** and the script cannot restore the previous file: run `install.sh --print` to see the file it wants, then fix the file or rerun the script with the last good arguments.

## Diagnostics

`mosh-tailcat doctor` writes to stderr and changes nothing. It shows:

- the version of each tool;
- the modes of the hosts file and the cache;
- for each alias: the forwarder pid and age, its ports, whether the transport answers and how fast, whether sshd answers through it, and how many replacements in a row it had. An alias that shares another alias's forwarder says so;
- the listener on this machine, if it has one;
- the last problems and counters from the log.

It exits 1 when it finds a problem: a missing tool, a hosts file or cache that other users can read, a damaged hosts file, a forwarder whose transport or sshd does not answer, or a listener that is installed here but does not run. Past problems in the log do not count.

The client log is `~/.cache/mosh-tailcat/client.log`. It records dials, dead streams and their reasons, forwarder starts and replacements, and counters every 5 minutes and at the end of a session. At 1 MB it moves to `client.log.1`. The forwarder log `fw-<hash>.forward.log` is copied to `.1` and emptied when it passes 256 KB. A session checks it each time it uses the forwarder, so a forwarder that runs for weeks does not fill the disk. A forwarder that an older version started still logs to `<alias>.forward.log`, which is checked the same way. No log line holds a tailcat address or a mosh key.

## Security

- The tailcat address is a secret, and the listener's `--allow` keys are the access control. Keep the hosts file and the address file at mode 600. The cache folder is made mode 700.
- ssh still checks the host key and authenticates you. mosh still encrypts every datagram with its session key, which only ssh carries.
- The relay sends to `127.0.0.1` only, and only to mosh's port range, 60001 to 60999. That limits what an allowed peer can reach. It does not prove that the port belongs to a mosh session: any local process can listen in that range, and an allowed peer can send it datagrams. Allow only clients you trust with the host.
- Each stream costs the host one Python process. An allowed peer could open many. Each one ends 15 seconds after it opens without a header, or 60 seconds after its last whole frame.
- An alias names files in the cache, so it must start with a letter or digit and hold only letters, digits and `. _ @ -`.
- Terminal colour answers pass to tmux only if they have the exact form `ESC ] 10/11 ; rgb:R/G/B`. Other bytes never reach tmux as typed keys.

## Limits

- **TCP carries the datagrams.** One lost packet holds back the packets behind it until TCP resends it, so packet loss turns into delay, and mosh cannot skip stale state. On a clean path this costs little. See Measurements. The tailcat library can carry UDP (`DialUDPPort`, up to 1232 bytes per datagram), but the `tailcat` command serves UDP only for its perf test and as an exit node. Its client can send UDP through `tailcat socks`. A UDP path to mosh-server needs Go code on the host, or an upstream change. A test of one is under Measurements. This package does not include it.
- `mosh-tailcat proxy` reaches the host's port 22 only.
- A forwarder started during a listener restart is replaced only when it is 15 seconds old, so that recovery takes about 24 s.
- The forwarder check proves that the tunnel reaches the host, not that the relay program runs. In a test with a real tailcat, a host that was gone, a port it did not serve, and a client key it refused each gave a timeout or a reset, so the forwarder was replaced. When the program behind the relay port failed, the probe got a clean end of stream, and `doctor` still says "transport answers". A new forwarder would not help there, so the forwarder is kept.
- The aliases `server`, `doctor` and `proxy` collide with commands.
- tmux in the session survives a network outage. A reboot of the host, or the end of mosh-server, ends the mosh session. tmux keeps its own sessions only while its server runs: in a test, a killed mosh-server left tmux running, and `mosh-tailcat <alias> -- tmux attach` found the pane still at work.
- On macOS, launchd writes the listener's log, `~/Library/Logs/mosh-tailcat.err.log`, and nothing rotates it. Each relay keeps the newest half when the file passes 1 MB, in place, because launchd keeps writing to the same open file. A line that another relay writes during that moment can be lost. On Linux, journald limits the log.

## Known gaps

These are known and not fixed. Each needs a change bigger than its risk today.

- **Installer locking and rollback.** `install.sh` locks with a directory and takes over a lock whose holder is gone. Not every combination is covered: a stopped service restored to stopped, systemd's enabled state, and a stale address file during a rollback.
- **Process identity.** A forwarder is identified by its pid and its start time from `ps`. Between that check and the kill, the pid could in theory go to another process. Linux could close this with a pidfd. macOS has no pidfd.
- **IPv6.** The relay host's resolver asks for IPv4 from the system resolver, and skips link-local IPv6 from mDNS, because mDNS gives no scope.
- **Deadlines.** Each route, probe and dial has its own timeout. They do not share one deadline, so a slow step can use time a later step needed.
- **Log retention.** Logs are trimmed when a forwarder is reused or a relay starts. A session that runs for weeks without either can grow its log.
- **Diagnostics.** `doctor` cannot tell a relay program that fails from a working one (see Limits). It also cannot tell a forwarder that is still starting from one that is broken.
- **Real-network tests.** Real NAT, DERP relays, and a listener restart under load are not measured.
- **Native UDP.** See Limits and the datagram test under Measurements. The `tailcat` command serves UDP only for its perf test and as an exit node, so UDP needs Go code or an upstream change. Reconsider it when `tailcat serve` can pass UDP to a port, or when packet loss makes the gain worth the cost: at 5% loss the p95 echo was 47 ms over UDP against 150 ms over TCP.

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

### Rerun on 2026-12-09

Same machines, container and method as above, with the version in this folder. One run of 100 keystrokes per cell.

Echo latency in ms, p50 / p95 / p99:

| Path | clean | delay 100 ms | loss 5% | delay 100 ms, loss 5% |
|---|---|---|---|---|
| mosh, direct UDP | 35 / 44 / 44 | 170 / 186 / 187 | 34 / 44 / 91 | 174 / 189 / 238 |
| mosh-tailcat | 37 / 48 / 51 | 171 / 183 / 188 | 36 / 150 / 221 | 179 / 383 / 395 |
| mosh over tailcat UDP (test program, not included) | 38 / 54 / 94 | 177 / 240 / 292 | 35 / 47 / 101 | 177 / 264 / 333 |

Recovery with this version, one run each unless stated: kill the shared forwarder 5.5 s, kill the relay 0.06 s, restart the listener 17.6 s, blackhole 10 s 3.0 s, blackhole 40 s 25.3 s. 50 relay kills in a row: all recovered, median 0.17 s, and open files and threads stayed flat. Four sessions sharing one forwarder, then kill it: the first runs gave no result in 4 of 5 runs, because the test program read one session at a time. The other sessions' terminals filled up and blocked their mosh-client. With every terminal read, the same version recovered all four in 10.7 to 12.8 s, in 5 of 5 runs. Each of those runs also started 2 forwarders: a second session probed the new forwarder before its first handshake ended, and replaced it 5 s later.

Rerun after the 15-second startup grace, every session recovered with one forwarder start and no replacement: 1 session 5.5 to 5.7 s (3 runs), 4 sessions 5.5 to 5.8 s (10 runs), 8 sessions 5.5 to 5.7 s (3 runs). In 2 runs of the fault set, every fault kept the same mosh-server with no new ssh login: kill the forwarder 5.9 and 6.1 s, kill the relay 0.3 and 0.9 s, blackhole 10 s 3.0 s, blackhole 40 s 21.6 and 27.1 s, and open files stayed at 30. A listener restart now takes 23.6 s, against 17.6 s before, because a forwarder started during the restart is replaced only once it is 15 s old.

Startup until the remote command runs: 2.7 s warm. Cold, the first start took 3.3 s, and later cold starts took 8.2 to 8.4 s. The version before this one also took 8.2 s in 3 of 3 cold starts on the same day. The extra 5 seconds is likely one more WireGuard handshake from the new forwarder. That is not measured.

The datagram test program uses the tailcat Go library v0.8.0. The client side gives mosh-client a local UDP port and sends each datagram with `DialUDPPort`. The host side takes the flow with `OnUDP` and passes it to mosh-server on `127.0.0.1`. Measured with it:

- The largest mosh datagram, while the screen filled with random text, was 449 bytes, because mosh compresses each update. A 200x60 paste of random text later sent datagrams of 1252 bytes from the client, over the 1232-byte limit: tailcat refused 7151 of them, and the session stopped echoing. Over IPv4, mosh makes datagrams up to 1252 bytes, and over IPv6 up to 1216. Running mosh over `::1` would fit, but that is not tested through tailcat.
- Two copies of the test program with one client key, to one host, broke each other: 34 and 5 of 40 echoes were lost. A UDP path needs one process per host for all its sessions.
- With 5% loss, its p95 matches direct mosh. A lost packet no longer holds back the ones behind it.
- After a 10 s or 40 s blackhole, the session answered again in 0.7 to 3.7 s, in 4 runs.
- A session idle for 150 s still echoed at once. The host closes a UDP flow after 2 minutes without traffic, and mosh's heartbeats keep it open.
- Right after a 40 s blackhole, one new client failed its dial, which gave up after 10 s. The test program dials once and does not retry.

On a home LAN with two macOS listeners, from a macOS client:

- tailcat chose a direct path to each host's LAN address, with no DERP relay.
- Startup took 1.8 to 2.2 s, once 6.0 s, with no "Nothing received" banner in 8 logins. Echo latency was 28 to 32 ms.
- A session started on another network kept working after the client joined the LAN. It needed no new stream.

Not measured, for this version and the test program: real DERP relays, real NAT, and a listener restart under the test program.

## Tests

```sh
/usr/bin/python3 -m unittest discover -s my-tools/mosh-tailcat/tests
```

The tests use fake tailcat, launchctl and systemctl programs, and loopback sockets. They need no network and touch no service.
