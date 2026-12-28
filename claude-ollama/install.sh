#!/usr/bin/env bash
# Install a shareable Claude Code profile for local Ollama models.
#
# It takes snapshot changes, keeps your local changes, and asks when both
# sides changed the same item. See lib/profile_sync.py.
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
config_dir="${CLAUDE_OLLAMA_CONFIG_DIR:-$HOME/.claude-ollama}"
kesi_source=""
kesi_path=""

usage() {
  cat <<'EOF'
Usage: install.sh [options]

  --config-dir DIR   profile directory (default: ~/.claude-ollama)
  --kesi-path DIR    use a local kesi clone instead of the GitHub source
  --kesi-source REF  override the marketplace source in plugins/marketplaces.txt
  -h, --help         show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --config-dir) config_dir="${2:?}"; shift 2 ;;
    --kesi-path) kesi_path="${2:?}"; shift 2 ;;
    --kesi-source) kesi_source="${2:?}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 1 ;;
  esac
done

command -v claude >/dev/null 2>&1 || { echo "claude is required." >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 1; }

stamp="$(date +%Y%m%d-%H%M%S)"
backup="$(dirname "$config_dir")/$(basename "$config_dir").backups/$stamp"
mkdir -p "$backup" "$config_dir"

for path in settings.json CLAUDE.md commands themes plugins .kesi-sync.json; do
  if [ -e "$config_dir/$path" ] || [ -L "$config_dir/$path" ]; then
    cp -a "$config_dir/$path" "$backup/" 2>/dev/null || true
  fi
done
ls -la "$config_dir" > "$backup/manifest.txt"
echo "backup: $backup"

# Settings, CLAUDE.md and commands: take kesi changes, keep yours, ask on conflicts.
python3 "$repo_dir/lib/profile_sync.py" install --config-dir "$config_dir" --repo-dir "$repo_dir" \
  ${kesi_path:+--kesi-path "$kesi_path"}

# A profile should own its plugin directory.
if [ -L "$config_dir/plugins" ]; then
  echo "replacing the plugins symlink with a real directory" >&2
  rm "$config_dir/plugins"
fi

# The checks below feed grep a here-string, not a pipe. With pipefail, grep -q can
# exit early, stop claude with SIGPIPE, and make an installed item look missing.
add_marketplace() {
  local source="$1"
  if grep -q 'kesi' <<<"$(CLAUDE_CONFIG_DIR="$config_dir" claude plugin marketplace list 2>/dev/null)"; then
    return 0
  fi
  CLAUDE_CONFIG_DIR="$config_dir" claude plugin marketplace add "$source"
}

if [ -n "$kesi_path" ]; then
  add_marketplace "$kesi_path"
elif [ -n "$kesi_source" ]; then
  add_marketplace "$kesi_source"
else
  while IFS= read -r source; do
    case "$source" in
      ""|\#*) continue ;;
    esac
    add_marketplace "$source"
  done < "$repo_dir/plugins/marketplaces.txt"
fi

while IFS= read -r plugin; do
  case "$plugin" in
    ""|\#*) continue ;;
  esac
  if grep -q -- "$plugin" <<<"$(CLAUDE_CONFIG_DIR="$config_dir" claude plugin list 2>/dev/null)"; then
    echo "kept existing plugin $plugin" >&2
    continue
  fi
  CLAUDE_CONFIG_DIR="$config_dir" claude plugin install "$plugin"
done < "$repo_dir/plugins/plugins.txt"

if [ -d "$HOME/.local/bin" ]; then
  if [ -e "$HOME/.local/bin/claude-ollama" ]; then
    cp -a "$HOME/.local/bin/claude-ollama" "$backup/claude-ollama" 2>/dev/null || true
    echo "kept existing $HOME/.local/bin/claude-ollama" >&2
  else
    cp "$repo_dir/bin/claude-ollama" "$HOME/.local/bin/claude-ollama"
    chmod 755 "$HOME/.local/bin/claude-ollama"
    echo "installed $HOME/.local/bin/claude-ollama"
  fi
else
  echo "add $repo_dir/bin to PATH for the claude-ollama launcher" >&2
fi

echo
echo "Profile: $config_dir"
echo "Log in once: CLAUDE_CONFIG_DIR=\"$config_dir\" claude"
echo "Then launch: claude-ollama"
