# ssh-route

An ssh ProxyCommand that tries the LAN first, then tailcat, jump and relay routes, and gives ssh the first one that answers.

```
ProxyCommand ~/.local/bin/ssh-route %h %p tailcat:desk jump:desk relay:desk
```

See `examples/ssh_config`.

## Routes

| Route | What runs | Banner limit |
|---|---|---|
| direct (always first) | `nc <address> <port>` after a local name lookup, for each address in turn | 3s for all addresses together |
| `tailcat:<alias>` | `mosh-tailcat proxy <alias>`, the alias's shared forwarder. Port 22 only. | 10s |
| `jump:<alias>` | `ssh -W <host>:<port> <alias>` | 15s |
| `relay:<alias>` | on the alias, a small Python script finds the `.local` name over mDNS and connects to it | 10s |

## How a route wins

1. The direct route starts. If its name is still unresolved after 0.25 seconds, the next route starts too. A name that resolves keeps its turn, because a LAN banner can take 0.25 seconds.
2. Any later route starts when nothing else runs.
3. A route wins when the target sends a full SSH-2.0 identification line (RFC 4253, 4.2). Lines before it are allowed. The line may arrive in pieces. Every byte read so far goes to ssh, so nothing of the key exchange is lost.
4. The banner is only a sign that the path works. ssh still checks the host key.
5. Each attempt reports one result, whatever happens: a missing program, a name that does not resolve, a crash. The whole race ends after 45 seconds.
6. The losers get SIGTERM, then SIGKILL after 1 second, and are reaped. `mosh-tailcat proxy` handles SIGTERM, so a forwarder it is starting gets killed too. A forwarder that is already shared stays.
7. After the handover, ssh-route only copies bytes. It does not fall back.

## Checks before any dial

ssh-route exits 2 without dialing when:

- the host or a route value starts with `-` or holds characters that a name cannot hold;
- the port is not 1 to 65535;
- the route type is unknown;
- a `tailcat:` route is set for a port other than 22;
- the host is already in the chain of jumps above it (`SSH_ROUTE_CHAIN`), or the chain is 4 jumps deep.

Jump and relay routes both pass the chain and an inside-a-jump mark to the ssh they start. Inside a jump, relay routes are dropped: a relay through the jump host is never faster than the caller's own.

## Addresses

A name can resolve to several addresses. The direct route tries them in order, and each gets an equal share of the time left. One that fails at once passes its time on. A link-local IPv6 address keeps its scope (`fe80::1%en0`), so `nc` can use it. The relay script tries each address it finds, at most 3 seconds each and 8 seconds in all, and keeps the first connection that sends an SSH identification line. It passes bytes over that same connection, so the connection it checked is the one ssh gets.

## The byte pump

Every descriptor is non-blocking, and each direction buffers at most 256 KB. A slow reader stops reading from the other side, so neither side can block the other, and memory stays bounded. Each direction ends on its own. When ssh closes its side, the route's input closes, and the route's last bytes still reach ssh. When the route's output ends, ssh's input closes, and ssh can still send. The relay host runs the same pump between ssh's stream and the connection that sent the banner: the script it gets carries this code. After a reset from the server, the pump waits for ssh's side to close too, which ssh does when the route's output ends.

## The mDNS resolver

On the relay host it first asks the system resolver (Avahi or nss-mdns, if present) for 1 second. Then it asks the LAN for A and AAAA records for 5 seconds. It checks every packet boundary, follows compression pointers with a limit, takes only answers whose owner is the asked name, and ignores link-local IPv6, because mDNS gives no scope for it. It runs on Python 3.6 or later, and the relay host needs nothing else: python3 decodes the script itself.

## Tests

```sh
/usr/bin/python3 -m unittest discover -s my-tools/ssh-route/tests
```
