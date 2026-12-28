#!/usr/bin/env bash
# Publish live Codex configuration changes into this snapshot.
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
config_dir="${CODEX_HOME:-$HOME/.codex}"

case "${1:-}" in
  --config-dir)
    config_dir="${2:?--config-dir needs a directory}"
    shift 2
    ;;
  -h|--help)
    echo "Usage: publish.sh [--config-dir DIR]"
    exit 0
    ;;
  "")
    ;;
  *)
    echo "unknown option: $1" >&2
    exit 1
    ;;
esac

[ -f "$config_dir/config.toml" ] || { echo "no config.toml in $config_dir" >&2; exit 1; }
python3 "$repo_dir/lib/profile_sync.py" publish --config-dir "$config_dir" --repo-dir "$repo_dir"
