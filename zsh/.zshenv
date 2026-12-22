# Every zsh reads this file, so it holds only what non-interactive shells need.

# One PATH entry for user-installed commands. Guarded so a second installer
# cannot add it twice.
if [[ -z ${path[(r)$HOME/.local/bin]} ]]; then
  path=("$HOME/.local/bin" $path)
fi

# Use the maintained Homebrew certificate bundle for command-line clients.
# The bundle lives under the prefix, which differs between macOS and Linux.
for brew_prefix in /opt/homebrew /home/linuxbrew/.linuxbrew; do
  [[ -f "$brew_prefix/etc/ca-certificates/cert.pem" ]] || continue
  export SSL_CERT_FILE="${SSL_CERT_FILE:-$brew_prefix/etc/ca-certificates/cert.pem}"
  export PIP_CERT="${PIP_CERT:-$brew_prefix/etc/ca-certificates/cert.pem}"
  export CURL_CA_BUNDLE="${CURL_CA_BUNDLE:-$brew_prefix/etc/ca-certificates/cert.pem}"
  break
done
unset brew_prefix

# Ask command-line tools not to send usage data. Only tools that support this
# shared convention obey it. It is here so that scripts get it too.
export DO_NOT_TRACK=1
