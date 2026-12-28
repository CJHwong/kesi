#!/usr/bin/env bash
# Install the shared Codex configuration from kesi into CODEX_HOME.
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
config_dir="${CODEX_HOME:-$HOME/.codex}"

case "${1:-}" in
  --config-dir)
    config_dir="${2:?--config-dir needs a directory}"
    shift 2
    ;;
  -h|--help)
    echo "Usage: install.sh [--config-dir DIR]"
    exit 0
    ;;
  "")
    ;;
  *)
    echo "unknown option: $1" >&2
    exit 1
    ;;
esac

command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 1; }

stamp="$(date +%Y%m%d-%H%M%S)"
backup="$(dirname "$config_dir")/$(basename "$config_dir").backups/$stamp"
mkdir -p "$backup" "$config_dir"

for path in config.toml AGENTS.md themes .kesi-sync.json; do
  if [ -e "$config_dir/$path" ] || [ -L "$config_dir/$path" ]; then
    cp -a "$config_dir/$path" "$backup/" 2>/dev/null || true
  fi
done
ls -la "$config_dir" > "$backup/manifest.txt"
echo "backup: $backup"

python3 "$repo_dir/lib/profile_sync.py" install --config-dir "$config_dir" --repo-dir "$repo_dir"

echo
echo "Codex home: $config_dir"
