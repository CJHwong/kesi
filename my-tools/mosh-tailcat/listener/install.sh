#!/bin/sh
# Install the mosh-tailcat listener on this host: a tailcat server that runs
# "mosh-tailcat server" for each connection and survives a reboot. Linux gets
# a systemd user unit, macOS a LaunchAgent.
#
# Usage: install.sh --allow nodekey:<hex> [--allow nodekey:<hex> ...] [--print]
#
#   --allow   a client key that may connect. On the client: tailcat printpub
#   --print   print the service file and change nothing
#
# Warning: if the service file changes, the listener restarts, and every
# session through it drops. Run this over a route that does not use it.
set -e

LABEL=dev.tailcat.mosh-tailcat
# The system Python, not a Homebrew or mise one that an upgrade can move.
PYTHON=/usr/bin/python3
SCRIPT="$HOME/.local/bin/mosh-tailcat"
ADDRESS_FILE="$HOME/.config/mosh-tailcat/address"

fail() { echo "install.sh: $*" >&2; exit 1; }

allow=""
print_only=no
while [ $# -gt 0 ]; do
  case "$1" in
    --allow) [ -n "$2" ] || fail "--allow needs a key"; allow="$allow $2"; shift 2 ;;
    --print) print_only=yes; shift ;;
    *) fail "unknown argument: $1" ;;
  esac
done
[ -n "$allow" ] || fail "give at least one --allow nodekey:<hex>"

TAILCAT=$(command -v tailcat) || fail "tailcat is not installed"
command -v mosh-server >/dev/null || fail "mosh-server is not installed"
[ -x "$SCRIPT" ] || fail "$SCRIPT is missing; run: stow -d my-tools -t ~ mosh-tailcat"

systemd_unit() {
  allow_args=""
  for key in $allow; do allow_args="$allow_args --allow=$key"; done
  cat <<EOF
[Unit]
Description=tailcat listener that carries mosh sessions (mosh-tailcat server)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=600
StartLimitBurst=5

[Service]
Type=simple
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
Environment=TAILCAT_ADDR_FILE=%h/.config/mosh-tailcat/address
UMask=0077
# Only the listed client keys can connect. Add a client with: tailcat printpub
ExecStart=$TAILCAT serve$allow_args --log 22,exec -- $PYTHON %h/.local/bin/mosh-tailcat server
Restart=always
RestartSec=15s
RestartSteps=5
RestartMaxDelaySec=3min
TimeoutStopSec=30

[Install]
WantedBy=default.target
EOF
}

launch_agent() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$TAILCAT</string>
    <string>serve</string>
EOF
  for key in $allow; do echo "    <string>--allow=$key</string>"; done
  cat <<EOF
    <string>--log</string>
    <string>22,exec</string>
    <string>--</string>
    <string>$PYTHON</string>
    <string>$SCRIPT</string>
    <string>server</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>TAILCAT_ADDR_FILE</key><string>$ADDRESS_FILE</string>
  </dict>
  <key>Umask</key><integer>63</integer>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/mosh-tailcat.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/mosh-tailcat.err.log</string>
</dict>
</plist>
EOF
}

case "$(uname -s)" in
  Linux) TARGET="$HOME/.config/systemd/user/mosh-tailcat.service"; render=systemd_unit ;;
  Darwin) TARGET="$HOME/Library/LaunchAgents/$LABEL.plist"; render=launch_agent ;;
  *) fail "unsupported system: $(uname -s)" ;;
esac

if [ "$print_only" = yes ]; then
  $render
  exit 0
fi

new=$(mktemp)
$render > "$new"
if [ -f "$TARGET" ] && cmp -s "$new" "$TARGET"; then
  rm "$new"
  echo "$TARGET is current; the listener is left running."
  exit 0
fi
mkdir -p "$(dirname "$TARGET")" "$(dirname "$ADDRESS_FILE")"
mv "$new" "$TARGET"
chmod 644 "$TARGET"

if [ "$render" = systemd_unit ]; then
  systemctl --user daemon-reload
  systemctl --user enable mosh-tailcat.service
  systemctl --user restart mosh-tailcat.service
  # Without lingering, the user manager stops at logout and the listener with it.
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
    echo "To keep the listener running after logout and reboot: sudo loginctl enable-linger $USER"
  fi
else
  domain="gui/$(id -u)"
  launchctl bootout "$domain/$LABEL" 2>/dev/null || true
  launchctl bootstrap "$domain" "$TARGET"
fi

# The address is a secret: report where it is, never what it is.
for _ in 1 2 3 4 5 6 7 8 9 10; do
  [ -s "$ADDRESS_FILE" ] && break
  sleep 1
done
[ -s "$ADDRESS_FILE" ] || fail "the listener did not write $ADDRESS_FILE; check its log"
echo "Listener running. Its address is in $ADDRESS_FILE."
echo "On each client, add a line to ~/.config/mosh-tailcat/hosts: <ssh-alias> <address>"
