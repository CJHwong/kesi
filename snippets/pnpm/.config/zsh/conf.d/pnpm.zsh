# pnpm keeps its global commands in a folder that differs per platform.
if [[ "$(uname -s)" == Darwin ]]; then
  export PNPM_HOME="$HOME/Library/pnpm"
else
  export PNPM_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/pnpm"
fi
[[ -d "$PNPM_HOME" ]] && path=("$PNPM_HOME" $path)
