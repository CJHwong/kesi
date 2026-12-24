#!/bin/bash
# PreToolUse(Read) guard: only Claude models, plus models named in config.yaml,
# may load images and PDFs directly into context.
#
# PreToolUse hook input carries no model field. It does carry transcript_path,
# and the transcript records message.model on every assistant turn, so the last
# non-synthetic value is the model in force right now. That survives /model.
#
# Reads config.yaml (simple lists and scalars only) and denied-guidance.txt.
# Depends on jq, which Claude Code hooks already rely on.
#
# Setup, configuration and limits: see README.md next to this file.
# Contract: one hook-input JSON object on stdin, one decision object on stdout.
# "{}" allows the read. A hookSpecificOutput object with permissionDecision
# "deny" blocks it and hands the agent the reason.

set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
config="$here/config.yaml"
guidance_file="$here/denied-guidance.txt"

allow() { printf '{}\n'; exit 0; }

# A YAML list: lines of "  - value" following "key:", stopping at the next key.
yaml_list() {
  awk -v key="$1" '
    $0 ~ "^"key":"        { inside = 1; next }
    inside && /^[[:space:]]*-[[:space:]]*/ {
      sub(/^[[:space:]]*-[[:space:]]*/, ""); sub(/[[:space:]]*#.*$/, "")
      if (length($0)) print tolower($0)
      next
    }
    inside && /^[^[:space:]#]/ { inside = 0 }
  ' "$config"
}

yaml_scalar() {
  awk -v key="$1" -F':[[:space:]]*' '
    $1 == key { sub(/[[:space:]]*#.*$/, "", $2); print tolower($2); exit }
  ' "$config"
}

IFS=$'\t' read -r path transcript < <(
  jq -r '[.tool_input.file_path // "", .transcript_path // ""] | @tsv'
)

[[ -n "$path" ]] || allow
[[ -r "$config" ]] || { echo "image-guard: cannot read $config, allowing" >&2; allow; }

ext=".${path##*.}"
ext="$(tr '[:upper:]' '[:lower:]' <<<"$ext")"
grep -qxF "$ext" <(yaml_list extensions) || allow

# Last assistant model in the transcript. Bounded so a long session stays cheap.
model=""
if [[ -r "$transcript" ]]; then
  model="$(tail -n 200 "$transcript" \
    | jq -r 'select(.type == "assistant") | .message.model // empty' 2>/dev/null \
    | grep -vxF '<synthetic>' | tail -n 1)"
fi

if [[ -z "$model" ]]; then
  if [[ "$(yaml_scalar on_unknown_model)" == "deny" ]]; then
    model="unknown"
  else
    echo "image-guard: model not found in transcript, allowing $ext read" >&2
    allow
  fi
fi

model_lc="$(tr '[:upper:]' '[:lower:]' <<<"$model")"
[[ "$model_lc" == *claude* ]] && allow
grep -qxF "$model_lc" <(yaml_list allow_models) && allow

allowed="$(paste -sd', ' <(yaml_list allow_models))"
[[ -n "$allowed" ]] || allowed="(none configured)"
guidance="$(cat "$guidance_file" 2>/dev/null)"
[[ -n "$guidance" ]] || guidance="Report the file path to the user instead of loading it, or skip the image."

reason="$(cat <<XML
<image-read-blocked>
  <model>$model</model>
  <path>$path</path>
  <policy>Any Claude model may load images and PDFs directly. Other models must be listed in allow_models.</policy>
  <allowed-non-claude-models>$allowed</allowed-non-claude-models>
  <remedy>$guidance</remedy>
  <config>$config</config>
</image-read-blocked>
XML
)"

jq -n --arg reason "$reason" '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: "deny",
    permissionDecisionReason: $reason
  }
}'
