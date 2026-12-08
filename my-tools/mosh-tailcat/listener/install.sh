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
#
# Safe to run again. An unchanged service file leaves a running listener
# alone, and starts a stopped one. A changed file is checked first. If the
# new listener does not start, the previous file comes back.
set -e

LABEL=dev.tailcat.mosh-tailcat
# The system Python, not a Homebrew or mise one that an upgrade can move.
PYTHON=/usr/bin/python3
SCRIPT="$HOME/.local/bin/mosh-tailcat"
ADDRESS_FILE="$HOME/.config/mosh-tailcat/address"
# Seconds to wait for a started listener to write its address.
START_TIMEOUT=20

fail() { echo "install.sh: $*" >&2; exit 1; }

allow=""
print_only=no
while [ $# -gt 0 ]; do
  case "$1" in
    --allow)
      [ -n "$2" ] || fail "--allow needs a key"
      # Only the form "tailcat printpub" prints. Anything else would reach
      # the service file as text.
      printf '%s\n' "$2" | grep -Eqx 'nodekey:[0-9a-f]{64}' || fail "--allow $2: want nodekey:<64 hex digits>"
      allow="$allow $2"; shift 2 ;;
    --print) print_only=yes; shift ;;
    *) fail "unknown argument: $1" ;;
  esac
done
[ -n "$allow" ] || fail "give at least one --allow nodekey:<hex>"

TAILCAT=$(command -v tailcat) || fail "tailcat is not installed"
command -v mosh-server >/dev/null || fail "mosh-server is not installed"
[ -x "$SCRIPT" ] || fail "$SCRIPT is missing; run: stow -d my-tools -t ~ mosh-tailcat"

# A word for a systemd command line. A plain word stays as it is, so an
# existing unit file does not change.
systemd_word() {
  case "$1" in
    *[[:space:]\"\\%\']*) printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/%/%%/g')" ;;
    *) printf '%s' "$1" ;;
  esac
}

xml_text() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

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
ExecStart=$(systemd_word "$TAILCAT") serve$allow_args --log 22,exec -- $PYTHON %h/.local/bin/mosh-tailcat server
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
    <string>$(xml_text "$TAILCAT")</string>
    <string>serve</string>
EOF
  for key in $allow; do echo "    <string>--allow=$key</string>"; done
  cat <<EOF
    <string>--log</string>
    <string>22,exec</string>
    <string>--</string>
    <string>$PYTHON</string>
    <string>$(xml_text "$SCRIPT")</string>
    <string>server</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>TAILCAT_ADDR_FILE</key><string>$(xml_text "$ADDRESS_FILE")</string>
  </dict>
  <key>Umask</key><integer>63</integer>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$(xml_text "$HOME/Library/Logs/mosh-tailcat.log")</string>
  <key>StandardErrorPath</key><string>$(xml_text "$HOME/Library/Logs/mosh-tailcat.err.log")</string>
</dict>
</plist>
EOF
}

case "$(uname -s)" in
  Linux)
    TARGET="$HOME/.config/systemd/user/mosh-tailcat.service"; render=systemd_unit
    LOG_HINT="journalctl --user -u mosh-tailcat" ;;
  Darwin)
    TARGET="$HOME/Library/LaunchAgents/$LABEL.plist"; render=launch_agent
    LOG_HINT="$HOME/Library/Logs/mosh-tailcat.err.log" ;;
  *) fail "unsupported system: $(uname -s)" ;;
esac

if [ "$print_only" = yes ]; then
  $render
  exit 0
fi

# Check the file before it replaces a working one.
check_service_file() {
  if [ "$render" = systemd_unit ]; then
    command -v systemd-analyze >/dev/null || return 0
    check_dir=$(mktemp -d)
    cp "$1" "$check_dir/mosh-tailcat.service"
    checked=0
    # Without a runtime folder, as over a plain sudo or su, verify fails
    # before it reads the file. Unknown keys are only warnings.
    XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-$check_dir}" \
      systemd-analyze --user verify "$check_dir/mosh-tailcat.service" || checked=1
    rm "$check_dir/mosh-tailcat.service"
    rmdir "$check_dir"
    return "$checked"
  else
    plutil -lint -s "$1"
  fi
}

service_running() {
  if [ "$render" = systemd_unit ]; then
    systemctl --user is-active --quiet mosh-tailcat.service
  else
    launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null | grep -q 'state = running'
  fi
}

# Load the service file and start the listener, or restart it.
start_service() {
  if [ "$render" = systemd_unit ]; then
    # set -e does not apply inside a function called from a condition.
    systemctl --user daemon-reload &&
      systemctl --user enable --quiet mosh-tailcat.service &&
      systemctl --user restart mosh-tailcat.service
    return
  fi
  domain="gui/$(id -u)"
  launchctl bootout "$domain/$LABEL" 2>/dev/null || true
  # bootout returns before launchd lets go of the label, and bootstrap
  # fails until it does.
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    launchctl bootstrap "$domain" "$TARGET" 2>/dev/null && return
    sleep 1
  done
  launchctl bootstrap "$domain" "$TARGET"
}

# True once the listener runs and wrote its address after the stamp. An
# address file from an earlier start proves nothing.
wait_until_ready() {
  waited=0
  while [ "$waited" -lt "$START_TIMEOUT" ]; do
    if [ "$ADDRESS_FILE" -nt "$stamp" ] && service_running; then
      return 0
    fi
    sleep 1
    waited=$((waited + 1))
  done
  return 1
}

start_and_wait() {
  touch "$stamp"
  # File times can have whole-second steps; a new address must be newer.
  sleep 1
  start_service || return 1
  wait_until_ready
}

mkdir -p "$(dirname "$TARGET")" "$(dirname "$ADDRESS_FILE")"
stamp=$(mktemp)
new=$(mktemp)
# The copy of the old service file stays out of LaunchAgents: a second file
# with the same label there would load at the next login.
previous=$(mktemp)
trap 'rm -f "$stamp" "$new" "$previous"' EXIT
trap 'exit 130' INT TERM
$render > "$new"

if ! "$TAILCAT" genkey --list 2>/dev/null | grep -qx 'default'; then
  echo "Warning: there is no saved server key, so the address changes at each start."
  echo "To keep one address: tailcat genkey --key=default"
fi

if [ -f "$TARGET" ] && cmp -s "$new" "$TARGET"; then
  if service_running && [ -s "$ADDRESS_FILE" ]; then
    echo "$TARGET is current; the listener is left running."
    exit 0
  fi
  echo "$TARGET is current, but the listener is not running. Starting it."
  start_and_wait || fail "the listener did not start; see $LOG_HINT"
  echo "Listener running. Its address is in $ADDRESS_FILE."
  exit 0
fi

check_service_file "$new" || fail "the new service file does not pass the check; nothing changed"
had_previous=no
if [ -f "$TARGET" ]; then
  had_previous=yes
  cp "$TARGET" "$previous"
fi
cp "$new" "$TARGET"
chmod 644 "$TARGET"

if ! start_and_wait; then
  if [ "$had_previous" = no ]; then
    fail "the listener did not start; see $LOG_HINT"
  fi
  echo "install.sh: the new listener did not start; putting back the previous service file." >&2
  cp "$previous" "$TARGET"
  start_and_wait || fail "the previous listener does not start either; see $LOG_HINT"
  fail "the previous listener runs again; see $LOG_HINT for why the new one failed"
fi

if [ "$render" = systemd_unit ]; then
  # Without lingering, the user manager stops at logout and the listener with it.
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
    echo "To keep the listener running after logout and reboot: sudo loginctl enable-linger $USER"
  fi
fi

# The address is a secret: report where it is, never what it is.
echo "Listener running. Its address is in $ADDRESS_FILE."
echo "On each client, add a line to ~/.config/mosh-tailcat/hosts: <ssh-alias> <address>"
