#!/usr/bin/env bash
# Publish live claude-ollama profile changes into this snapshot.
#
# It shares your local changes, leaves snapshot changes for install.sh, and
# asks when both sides changed the same item. It asks before it shares a new
# item. See lib/profile_sync.py for the settings and linked files kept local.
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
config_dir="${CLAUDE_OLLAMA_CONFIG_DIR:-$HOME/.claude-ollama}"

case "${1:-}" in
  --config-dir) config_dir="${2:?}" ;;
  -h|--help) echo "Usage: publish.sh [--config-dir DIR]"; exit 0 ;;
  "") ;;
  *) echo "unknown option: $1" >&2; exit 1 ;;
esac

[ -f "$config_dir/settings.json" ] || { echo "no settings.json in $config_dir" >&2; exit 1; }
python3 "$repo_dir/lib/profile_sync.py" publish --config-dir "$config_dir" --repo-dir "$repo_dir"
