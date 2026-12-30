#!/usr/bin/env bash
input=$(cat)

# One jq for all the scalars: a tick fires several times a second, so each
# avoided subprocess is worth more than the tidier one-field-per-call form.
IFS=$'\t' read -r model model_id effort thinking transcript session_id rate_limits_state < <(echo "$input" | jq -r '[
  (.model.display_name // "?"),
  (.model.id // ""),
  (.effort.level // ""),
  ((.thinking.enabled // false) | tostring),
  (.transcript_path // ""),
  (.session_id // ""),
  (if .rate_limits == null then "absent" else "present" end)
] | @tsv')

project=$(basename "$(echo "$input" | jq -r '.workspace.project_dir // .cwd')")
branch=$(git --git-dir="$(echo "$input" | jq -r '.workspace.project_dir // .cwd')/.git" --no-optional-locks symbolic-ref --short HEAD 2>/dev/null)
cache_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/_statusline"
mkdir -p "$cache_dir"

# A first-party Anthropic model: the cost Claude Code reports is real billing.
# Anything else is being served by a third party (ollama, a gateway, a proxy)
# while the CLI still prices it off Anthropic's table — see `price_from_registry`.
case "$model_id" in
  ""|*[Cc]laude*|*anthropic*|*ANTHROPIC*) first_party=true ;;
  *) first_party=false ;;
esac

# Rate limits: account-wide, cached globally. Prefer incoming; fall back to
# cached only while its resets_at is still in the future.
rate_cache="$cache_dir/_rate_limits.json"
rate_current=$(echo "$input" | jq '{
  h5: .rate_limits.five_hour.used_percentage,
  h5_reset: .rate_limits.five_hour.resets_at,
  d7: .rate_limits.seven_day.used_percentage,
  d7_reset: .rate_limits.seven_day.resets_at
}')
now_epoch=$(date +%s)
if [ -f "$rate_cache" ]; then
  rate_merged=$(jq -n --argjson a "$rate_current" --slurpfile b "$rate_cache" --argjson now "$now_epoch" '
    ($b[0]) as $c |
    (if (($c.h5_reset // 0) > $now) then $c else $c + {h5: null, h5_reset: null} end) as $c |
    (if (($c.d7_reset // 0) > $now) then $c else $c + {d7: null, d7_reset: null} end) as $c |
    {
      h5: ($a.h5 // $c.h5),
      h5_reset: ($a.h5_reset // $c.h5_reset),
      d7: ($a.d7 // $c.d7),
      d7_reset: ($a.d7_reset // $c.d7_reset)
    }')
else
  rate_merged="$rate_current"
fi
printf '%s' "$rate_merged" > "$rate_cache.tmp" && mv "$rate_cache.tmp" "$rate_cache"

# Append each distinct reading with its time. The cache keeps only the latest
# value, which cannot show how fast a limit window is being consumed.
rate_log="$cache_dir/_rate_limits.log"
rate_reading=$(echo "$rate_current" | jq -c 'select(.h5 != null or .d7 != null)')
if [ -n "$rate_reading" ]; then
  last_logged=$(tail -n 1 "$rate_log" 2>/dev/null)
  if [ "$rate_reading" != "${last_logged%,\"ts\":*}}" ]; then
    printf '%s\n' "${rate_reading%\}},\"ts\":$now_epoch}" >> "$rate_log"
  fi
fi

h5=$(echo "$rate_merged" | jq -r '.h5 // "–" | if type == "number" then round | tostring else . end')
d7=$(echo "$rate_merged" | jq -r '.d7 // "–" | if type == "number" then round | tostring else . end')
h5_reset=$(echo "$rate_merged" | jq -r '.h5_reset // empty')
d7_reset=$(echo "$rate_merged" | jq -r '.d7_reset // empty')

# A third-party endpoint reports no rate_limits at all, so the whole section
# would render as two dashes forever. Hide it there rather than show furniture.
# First-party sessions keep the cache fallback, which covers the odd tick that
# arrives without the field — hiding on *that* would make the section flicker.
show_rate=true
if [ "$first_party" = false ] && [ "$rate_limits_state" = absent ]; then
  show_rate=false
fi

# Cumulative session fields (cost/duration/lines) are merged with a per-session
# cache via max so they survive a transient 0 at resume. Context-window state
# (ctx/in_tok/out_tok/exceeds_200k) is NOT cumulative — it drops after /compact —
# so those are taken from the live payload, never the stale cached peak.
cache_file=""
current=$(echo "$input" | jq '{
  cost: (.cost.total_cost_usd // 0),
  dur: (.cost.total_duration_ms // 0),
  api_dur: (.cost.total_api_duration_ms // 0),
  lines_add: (.cost.total_lines_added // 0),
  lines_del: (.cost.total_lines_removed // 0),
  in_tok: (.context_window.total_input_tokens // 0),
  out_tok: (.context_window.total_output_tokens // 0),
  ctx: (.context_window.used_percentage // 0),
  exceeds_200k: (.exceeds_200k_tokens // false)
}')

if [ -n "$session_id" ]; then
  cache_file="$cache_dir/${session_id}.json"
fi

# Read through jq rather than cat so a truncated or corrupt cache file is caught
# here instead of failing every later --argjson and shredding the whole line.
cached="{}"
if [ -n "$cache_file" ] && [ -f "$cache_file" ]; then
  cached=$(jq -c . "$cache_file" 2>/dev/null) || cached="{}"
  [ -z "$cached" ] && cached="{}"
fi

# ---------------------------------------------------------------------------
# Third-party model pricing, from OpenRouter's public model registry.
#
# Claude Code estimates costs from Anthropic rates. For a third-party model,
# use its published rates and sum token usage from its transcript.
# The context window can shrink after compaction.
# ---------------------------------------------------------------------------
PRICING_URL="https://openrouter.ai/api/v1/models"
pricing_dir="$cache_dir/pricing"
pricing_file="$pricing_dir/openrouter.json"
# Seconds. 0 refreshes on every tick, negative never expires.
pricing_ttl="${STATUSLINE_PRICING_TTL_SECONDS:-604800}"

# Age of a path in seconds. Fails when it doesn't exist. BSD stat, then GNU.
path_age() {
  local mtime
  mtime=$(stat -f %m "$1" 2>/dev/null || stat -c %Y "$1" 2>/dev/null)
  [ -n "$mtime" ] || return 1
  echo $(( $(date +%s) - mtime ))
}

# Refresh the registry in a detached child. A statusline tick fires several
# times a second and must never block on the network, so the tick always reads
# whatever is already on disk — a stale table beats a frozen prompt. The lock is
# a directory because mkdir is atomic; one left behind by a killed fetch is
# cleared after 5 minutes.
refresh_registry_if_stale() {
  local age lock_age lock="$pricing_dir/.refresh.lock"
  if age=$(path_age "$pricing_file"); then
    [ "$pricing_ttl" -lt 0 ] && return
    [ "$age" -le "$pricing_ttl" ] && return
  fi
  mkdir -p "$pricing_dir" 2>/dev/null || return
  if lock_age=$(path_age "$lock"); then
    [ "$lock_age" -gt 300 ] && rmdir "$lock" 2>/dev/null
  fi
  mkdir "$lock" 2>/dev/null || return
  nohup bash -c '
    tmp="$1.tmp.$$"
    if curl -fsS --max-time 20 -A statusline-command.sh "$2" -o "$tmp" 2>/dev/null &&
       jq -e "(.data | type) == \"array\" and (.data | length) > 0" "$tmp" >/dev/null 2>&1; then
      mv "$tmp" "$1"
    fi
    rm -f "$tmp"
    rmdir "$3" 2>/dev/null
  ' _ "$pricing_file" "$PRICING_URL" "$lock" >/dev/null 2>&1 &
}

# Fold the session's cumulative token buckets out of the transcript, resuming
# from a byte offset so a multi-megabyte JSONL is parsed once, not every tick.
#
# One API response is written to several lines (one per content block), so the
# lines must be deduped or the totals run ~2x high. The key is `requestId` when
# present and `message.id` otherwise: a third-party endpoint emits no requestId
# at all, and grouping 90 calls under a single null would have priced one of them.
#
# Only whole lines are consumed. Claude Code appends while this reads, so the
# tail can end mid-line; that fragment is left for the next tick.
accumulate_tokens() {
  local transcript="$1" prior="$2"
  local offset size chunk total partial complete fresh

  offset=$(echo "$prior" | jq -r '.tok_offset // 0')
  size=$(wc -c < "$transcript" 2>/dev/null | tr -d ' ')
  case "$size" in ''|*[!0-9]*) echo "$prior"; return ;; esac

  # Shrunk means a different file wears this session's name. Start over.
  if [ "$size" -lt "$offset" ]; then
    prior=$(echo "$prior" | jq '. + {tok_offset: 0, tok_in: 0, tok_out: 0, tok_cread: 0, tok_cwrite: 0, tok_seen: []}')
    offset=0
  fi
  if [ "$size" -le "$offset" ]; then echo "$prior"; return; fi

  chunk=$(mktemp "${TMPDIR:-/tmp}/statusline.XXXXXX") || { echo "$prior"; return; }
  tail -c "+$((offset + 1))" "$transcript" > "$chunk" 2>/dev/null
  total=$(wc -c < "$chunk" | tr -d ' ')
  if [ -n "$(tail -c 1 "$chunk")" ]; then
    # No trailing newline: the last line is still being written.
    partial=$(tail -n 1 "$chunk" | wc -c | tr -d ' ')
    complete=$(( total - partial ))
  else
    complete=$total
  fi
  if [ "$complete" -le 0 ]; then rm -f "$chunk"; echo "$prior"; return; fi

  fresh=$(head -c "$complete" "$chunk" | jq -s \
    --argjson prior "$prior" --argjson offset "$((offset + complete))" '
      ($prior.tok_seen // []) as $seen
      | [ .[]
          | select(type == "object")
          | select(.message.usage != null)
          | {id: (.requestId // .message.id // ""), u: .message.usage} ]
        | map(select(. as $row | $row.id != "" and ($seen | index($row.id)) == null))
        | group_by(.id) | map(.[0]) as $new
      | {
          tok_offset: $offset,
          tok_in:     (($prior.tok_in     // 0) + ([$new[].u.input_tokens                // 0] | add // 0)),
          tok_out:    (($prior.tok_out    // 0) + ([$new[].u.output_tokens               // 0] | add // 0)),
          tok_cread:  (($prior.tok_cread  // 0) + ([$new[].u.cache_read_input_tokens     // 0] | add // 0)),
          tok_cwrite: (($prior.tok_cwrite // 0) + ([$new[].u.cache_creation_input_tokens // 0] | add // 0)),
          tok_seen:   (($seen + [$new[].id]) | .[-256:])
        }' 2>/dev/null)
  rm -f "$chunk"

  if [ -n "$fresh" ]; then
    echo "$prior" | jq --argjson fresh "$fresh" '. + $fresh'
  else
    echo "$prior"
  fi
}

# USD for the four token buckets at this model's published rates, or nothing at
# all when the model isn't in the registry — a silent miss beats a confident
# figure derived from the wrong vendor's table.
#
# Registry keys are `vendor/model`; the vendor prefix is stripped so a bare name
# from the payload matches. `:cloud` and a trailing snapshot date are folded off
# in specificity order, which is what resolves e.g. `deepseek-v4-flash:cloud`.
#
# Cache rates fall back to the *prompt* rate, never to zero: most entries publish
# no write rate, and for those a cache write really is billed as ordinary input.
# A published 0 is honoured as free.
price_from_registry() {
  local id="$1" tin="$2" tout="$3" tcread="$4" tcwrite="$5"
  [ -s "$pricing_file" ] || return 1
  jq -rn --slurpfile registry "$pricing_file" --arg id "$id" \
    --argjson tok "{\"in\":$tin,\"out\":$tout,\"cread\":$tcread,\"cwrite\":$tcwrite}" '
    def rate: if . == null then null else (try tonumber catch null) end;
    def candidates:
      ([.] + (if test(":cloud$") then [sub(":cloud$"; "")] else [] end))
      | [ .[] | ., sub("-(\\d{4}-\\d{2}-\\d{2}|\\d{8})$"; "") ]
      | reduce .[] as $name ([]; if index($name) then . else . + [$name] end);

    [ ($registry[0].data // [])[]
      | select(type == "object") | select(.pricing != null)
      | {name: ((.id // "") | sub("^[^/]+/"; "")), price: .pricing} ] as $index
    | first(
        ($id | candidates)[] as $name
        | [ $index[] | select(.name == $name) ] as $matches
        | ( [ $matches[] | select((((.price.prompt | rate) // 0) > 0) or (((.price.completion | rate) // 0) > 0)) ]
            + $matches )[0]
        | select(. != null)
      ) as $hit
    | ($hit.price) as $p
    | (($p.prompt | rate) // 0) as $prompt
    | (($p.completion | rate) // 0) as $completion
    | (($p.input_cache_read | rate) // $prompt) as $cread
    | (($p.input_cache_write | rate) // $prompt) as $cwrite
    | select([$prompt, $completion, $cread, $cwrite] | map(. < 0) | any | not)
    | ($tok.in * $prompt + $tok.out * $completion + $tok.cread * $cread + $tok.cwrite * $cwrite)
    | select(. == . and . > 0)' 2>/dev/null
}

estimated_cost=""
if [ "$first_party" = false ] && [ -n "$transcript" ] && [ -f "$transcript" ]; then
  refresh_registry_if_stale
  cached=$(accumulate_tokens "$transcript" "$cached")
  estimated_cost=$(price_from_registry "$model_id" \
    "$(echo "$cached" | jq -r '.tok_in // 0')" \
    "$(echo "$cached" | jq -r '.tok_out // 0')" \
    "$(echo "$cached" | jq -r '.tok_cread // 0')" \
    "$(echo "$cached" | jq -r '.tok_cwrite // 0')")
fi

merged=$(jq -n --argjson a "$current" --argjson c "$cached" '
  $c + {
    cost: ([$a.cost, ($c.cost // 0)] | max),
    dur: ([$a.dur, ($c.dur // 0)] | max),
    api_dur: ([$a.api_dur, ($c.api_dur // 0)] | max),
    lines_add: ([$a.lines_add, ($c.lines_add // 0)] | max),
    lines_del: ([$a.lines_del, ($c.lines_del // 0)] | max),
    in_tok: $a.in_tok,
    out_tok: $a.out_tok,
    ctx: $a.ctx,
    exceeds_200k: $a.exceeds_200k
  }')

if [ -n "$cache_file" ]; then
  printf '%s' "$merged" > "$cache_file.tmp" && mv "$cache_file.tmp" "$cache_file"
fi

# ---------------------------------------------------------------------------
# Lifetime cost of a first-party session, priced from the transcripts.
#
# total_cost_usd restarts from zero in every process: `claude --resume` starts
# a new count. The max-merge above then pins the display at the largest single
# run, so it neither moves nor shows the lifetime figure. The transcripts are
# the only record that spans every run, subagents included
# (<session>/subagents/**/*.jsonl plus the compact model-call sidecar
# calls.jsonl.record).
#
# A session transcript can reach gigabytes, so the fold runs detached and keeps
# one byte offset per file: each byte is parsed once, and a tick only reads the
# result.
#
# Usage details the fold must handle:
#   - One API response repeats its usage on several lines. Early lines are
#     partial (smaller output count, no iterations), so keep the largest
#     snapshot per requestId, not the first.
#   - Forked subagent transcripts repeat the same requestId. Count each
#     request once across all files, and still accept a larger snapshot when a
#     later copy carries the final usage.
#   - `usage.iterations` can carry `advisor_message` entries billed under a
#     different model; fold those tokens under that model.
#   - Compaction calls live in calls.jsonl.record as sent/came attachment
#     pairs; price the came usage under the model of the preceding sent record.
#
# The mutable per-request ledger (offsets, records, buckets) lives in a pickle
# sidecar. The small JSON the statusline reads carries only the derived values,
# so a tick stays fast even for a session with 190K requests.
#
# Prices are USD per million tokens: input, output, cache read, 5m cache write,
# 1h cache write. Fast mode bills 2x. Haiku 5.5 bills 5x when the prompt
# exceeds 100K tokens; its cache rates are the standard 0.1x / 1.25x / 2x of
# input. A model missing here is reported as unpriced, never guessed.
# ---------------------------------------------------------------------------
LIFETIME_PY=$(cat <<'PY'
import fcntl, json, os, pickle, sys
from pathlib import Path

PRICES = {
    "claude-fable-5-2":  (8.00, 40.00, 0.20, 10.00, 16.00),
    "claude-mythos-5-2": (8.00, 40.00, 0.20, 10.00, 16.00),
    "claude-opus-5-6":   (4.00, 20.00, 0.20, 5.00, 8.00),
    "claude-opus-5-5":   (4.00, 20.00, 0.20, 5.00, 8.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50, 4.00),
    "claude-haiku-5-5":  (0.10, 0.50, 0.01, 0.125, 0.20),
}
FAST_MULTIPLIER = 2.0
LONG_PROMPT = {"claude-haiku-5-5": (100_000, 5.0)}
BUCKETS = ("in", "out", "cread", "w5m", "w1h")
STATE_VERSION = 2

# Resolved, because each file's offset is keyed by its path: a relative and an
# absolute spelling of one file would otherwise fold it twice.
transcript, out_path = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
records_path = out_path.with_name(out_path.name + ".records")


def load_ledger():
    try:
        with open(records_path, "rb") as handle:
            ledger = pickle.load(handle)
    except (OSError, EOFError, pickle.UnpicklingError):
        return None
    if not isinstance(ledger, dict) or ledger.get("v") != STATE_VERSION:
        return None
    return ledger


def save_ledger(ledger):
    tmp = records_path.with_name(f"{records_path.name}.tmp.{os.getpid()}")
    with open(tmp, "wb") as handle:
        pickle.dump(ledger, handle, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, records_path)


def session_files():
    sub_dir = transcript.with_suffix("")
    if not sub_dir.is_dir():
        return [transcript]
    extra = sorted(
        path for path in sub_dir.rglob("*")
        if path.is_file() and (path.name.endswith(".jsonl") or path.name.endswith(".jsonl.record"))
    )
    return [transcript] + extra


def usage_tokens(usage):
    split = usage.get("cache_creation") or {}
    w1h = split.get("ephemeral_1h_input_tokens", 0) or 0
    w5m = (usage.get("cache_creation_input_tokens", 0) or 0) - w1h
    return (
        usage.get("input_tokens", 0) or 0,
        usage.get("output_tokens", 0) or 0,
        usage.get("cache_read_input_tokens", 0) or 0,
        max(w5m, 0),
        w1h,
    )


def bucket_key(model, speed, tokens):
    prompt = tokens[0] + tokens[2] + tokens[3] + tokens[4]
    threshold = LONG_PROMPT.get(model, (None,))[0]
    tier = "long" if threshold and prompt > threshold else "base"
    return f"{model}|{speed}|{tier}"


def adjust_bucket(buckets, model, speed, tokens, sign):
    key = bucket_key(model, speed, tokens)
    bucket = buckets.get(key)
    if bucket is None:
        if sign < 0:
            return
        bucket = buckets[key] = dict.fromkeys(BUCKETS, 0)
    for name, value in zip(BUCKETS, tokens):
        bucket[name] += sign * value
    if not any(bucket.values()):
        del buckets[key]


def contribution_size(tokens, advisors):
    return sum(tokens) + sum(sum(advisor[2]) for advisor in advisors)


def record_usage(ledger, request_id, model, speed, tokens, advisors=()):
    records = ledger["records"]
    buckets = ledger["buckets"]
    model = sys.intern(str(model))
    speed = sys.intern(str(speed))
    advisors = tuple((sys.intern(str(m)), sys.intern(str(s)), t) for m, s, t in advisors)
    size = contribution_size(tokens, advisors)
    previous = records.get(request_id)
    if previous is not None:
        if size <= contribution_size(previous[2], previous[3]):
            return False
        adjust_bucket(buckets, previous[0], previous[1], previous[2], -1)
        for advisor in previous[3]:
            adjust_bucket(buckets, advisor[0], advisor[1], advisor[2], -1)
    if size == 0:
        records.pop(request_id, None)
        return previous is not None
    adjust_bucket(buckets, model, speed, tokens, 1)
    for advisor in advisors:
        adjust_bucket(buckets, advisor[0], advisor[1], advisor[2], 1)
    records[request_id] = (model, speed, tokens, advisors)
    return True


def fold_model_call(record, file_state, ledger):
    attachment = record.get("attachment")
    if not isinstance(attachment, dict) or attachment.get("type") != "model_call":
        return False
    if "sent" in attachment:
        model = (attachment.get("sent") or {}).get("model")
        if isinstance(model, str) and model:
            file_state["last_sent"] = model
        return False
    came = attachment.get("came")
    if not isinstance(came, dict):
        return False
    usage = came.get("usage")
    if not isinstance(usage, dict):
        return False
    request_id = came.get("requestId") or record.get("uuid")
    if not request_id:
        return False
    model = file_state.get("last_sent") or "?"
    speed = usage.get("speed") or "standard"
    return record_usage(ledger, "model_call:" + str(request_id), model, speed, usage_tokens(usage))


def fold_assistant(record, ledger):
    if record.get("type") != "assistant":
        return False
    message = record.get("message")
    if not isinstance(message, dict):
        return False
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return False
    request_id = record.get("requestId") or message.get("id")
    if not request_id:
        return False
    advisors = []
    iterations = usage.get("iterations")
    if isinstance(iterations, list):
        for item in iterations:
            if isinstance(item, dict) and item.get("type") == "advisor_message":
                advisors.append((
                    item.get("model") or "?",
                    item.get("speed") or "standard",
                    usage_tokens(item),
                ))
    return record_usage(
        ledger,
        str(request_id),
        message.get("model") or "?",
        usage.get("speed") or "standard",
        usage_tokens(usage),
        tuple(advisors),
    )


def fold_line(raw, file_state, ledger):
    if b'"model_call"' in raw:
        try:
            record = json.loads(raw)
        except ValueError:
            return False
        return fold_model_call(record, file_state, ledger)
    if b'"usage"' not in raw:
        return False
    try:
        record = json.loads(raw)
    except ValueError:
        return False
    return fold_assistant(record, ledger)


def fold_file(path, file_state, ledger):
    consumed = False
    size = path.stat().st_size
    if size < file_state.get("offset", 0):
        print(f"statusline: {path} shrank, re-reading it", file=sys.stderr)
        file_state.update(offset=0, last_sent=None)
    file_state.setdefault("offset", 0)
    with open(path, "rb") as handle:
        handle.seek(file_state["offset"])
        for raw in handle:
            if not raw.endswith(b"\n"):
                break  # Claude Code is still writing this line.
            file_state["offset"] += len(raw)
            consumed = True
            fold_line(raw, file_state, ledger)
    return consumed


def price(buckets):
    total, unpriced = 0.0, {}
    for key, tokens in buckets.items():
        model, speed, tier = key.split("|")
        rates = PRICES.get(model)
        if rates is None:
            unpriced[model] = unpriced.get(model, 0) + sum(tokens.values())
            continue
        factor = FAST_MULTIPLIER if speed == "fast" else 1.0
        if tier == "long":
            factor *= LONG_PROMPT[model][1]
        per_mtok = sum(tokens[name] * rate for name, rate in zip(BUCKETS, rates))
        total += per_mtok * factor / 1_000_000
    return total, unpriced


def main():
    lock = open(f"{out_path}.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return  # Another fold of this session is running.
    ledger = load_ledger()
    is_new = ledger is None
    if is_new:
        ledger = {"v": STATE_VERSION, "files": {}, "records": {}, "buckets": {}}
    consumed = False
    for path in session_files():
        file_state = ledger["files"].setdefault(str(path), {"offset": 0})
        try:
            if fold_file(path, file_state, ledger):
                consumed = True
        except OSError as error:
            print(f"statusline: skip {path}: {error}", file=sys.stderr)
    cost, unpriced = price(ledger["buckets"])
    if consumed or is_new:
        save_ledger(ledger)
    state = {
        "v": STATE_VERSION,
        "cost": cost,
        "unpriced": unpriced,
        "buckets": ledger["buckets"],
    }
    tmp = out_path.with_name(f"{out_path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, out_path)


main()
PY
)

lifetime_file=""
if [ "$first_party" = true ] && [ -n "$session_id" ] && [ -n "$transcript" ] \
   && [ -f "$transcript" ] && command -v python3 >/dev/null 2>&1; then
  lifetime_file="$cache_dir/${session_id}.lifetime.json"
fi

# Start a detached fold at most every 15 seconds. The flock inside the fold
# keeps a slow first pass over a huge transcript from running twice.
refresh_lifetime_cost() {
  local stamp="$lifetime_file.spawned" age
  if age=$(path_age "$stamp") && [ "$age" -lt 15 ]; then return; fi
  touch "$stamp" 2>/dev/null || return
  nohup python3 -c "$LIFETIME_PY" "$transcript" "$lifetime_file" \
    >/dev/null 2>>"$cache_dir/lifetime-errors.log" &
}

lifetime_cost=""
lifetime_unpriced=false
if [ -n "$lifetime_file" ]; then
  refresh_lifetime_cost
  if [ -s "$lifetime_file" ]; then
    IFS=$'\t' read -r lifetime_cost lifetime_unpriced < <(jq -r \
      '[(.cost // empty | . * 100 | round | . / 100), ((.unpriced // {}) | length > 0)] | @tsv' \
      "$lifetime_file" 2>/dev/null)
  fi
fi

cost=$(echo "$merged" | jq -r '.cost | . * 100 | round | . / 100')
ctx=$(echo "$merged" | jq -r '.ctx | round')
exceeds_200k=$(echo "$merged" | jq -r '.exceeds_200k')
lines_add=$(echo "$merged" | jq -r '.lines_add')
lines_del=$(echo "$merged" | jq -r '.lines_del')
dur=$(echo "$merged" | jq -r '.dur')
api_dur=$(echo "$merged" | jq -r '.api_dur')
in_tok=$(echo "$merged" | jq -r '.in_tok')
out_tok=$(echo "$merged" | jq -r '.out_tok')

fmt_duration() {
  local ms="$1" total_mins days hrs mins
  total_mins=$(( ms / 60000 ))
  days=$(( total_mins / 1440 ))
  hrs=$(( (total_mins % 1440) / 60 ))
  mins=$(( total_mins % 60 ))
  if [ "$days" -gt 0 ]; then echo "${days}d${hrs}h${mins}m"
  elif [ "$hrs" -gt 0 ]; then echo "${hrs}h${mins}m"
  else echo "${mins}m"; fi
}

fmt_tokens() {
  local val="$1"
  if [ "$val" -ge 1000000 ]; then
    printf "%.1fM" "$(echo "$val" | awk '{printf "%.1f", $1/1000000}')"
  elif [ "$val" -ge 1000 ]; then
    printf "%.1fk" "$(echo "$val" | awk '{printf "%.1f", $1/1000}')"
  else
    printf "%s" "$val"
  fi
}

elapsed=$(fmt_duration "$dur")
api_elapsed=$(fmt_duration "$api_dur")

# Colors
G='\033[32m' Y='\033[33m' R='\033[31m' BR='\033[1;31m'  # pct thresholds
X='\033[0m'                              # reset
CYAN='\033[36m'                          # model
MAG='\033[35m'                           # repo/branch
BLUE='\033[34m'                          # uptime
YEL='\033[33m'                           # cost
D='\033[90m'                             # labels/separators

fmt_reset_countdown() {
  local epoch="$1"
  if [ -z "$epoch" ]; then printf "${D}–${X}"; return; fi
  local now diff h m
  now=$(date +%s)
  diff=$(( epoch - now ))
  if [ "$diff" -le 0 ]; then printf "${G}now${X}"; return; fi
  h=$(( diff / 3600 ))
  m=$(( (diff % 3600) / 60 ))
  if [ "$h" -gt 0 ]; then printf "${D}%dh%dm${X}" "$h" "$m"
  else printf "${D}%dm${X}" "$m"; fi
}

fmt_reset_date() {
  local epoch="$1"
  if [ -z "$epoch" ]; then printf "${D}–${X}"; return; fi
  if [ "$epoch" -le "$(date +%s)" ] 2>/dev/null; then printf "${G}now${X}"; return; fi
  printf "${D}%s${X}" "$(date -r "$epoch" '+%a %H:%M')"
}

color_pct() {
  local val="$1"
  [ "$val" = "–" ] && printf "${D}–%%${X}" && return
  if [ "$val" -ge 80 ]; then printf "${R}%s%%${X}" "$val"
  elif [ "$val" -ge 50 ]; then printf "${Y}%s%%${X}" "$val"
  else printf "${G}%s%%${X}" "$val"; fi
}

color_ctx() {
  local val="$1" over="$2"
  [ "$over" = "true" ] && printf "${BR}%s%%${X}" "$val" && return
  color_pct "$val"
}

wt_name=$(echo "$input" | jq -r '.worktree.name // empty')
wt_branch=$(echo "$input" | jq -r '.worktree.branch // empty')

if [ -n "$wt_name" ]; then
  # In worktree mode, resolve actual repo name from git's commondir
  proj_dir=$(echo "$input" | jq -r '.workspace.project_dir // .cwd')
  orig=$(basename "$(dirname "$(git -C "$proj_dir" rev-parse --git-common-dir 2>/dev/null)")")
  repo="${orig:-$project}[wt:${wt_name}]"
else
  repo="${project}"
  [ -n "$branch" ] && repo="${project}:${branch}"
fi

model_display="${CYAN}${model}${X}"
if [ "$thinking" = "true" ] && [ -n "$effort" ]; then
  model_display="${CYAN}${model}${X} ${Y}${effort}${X}"
fi

# A window the account does not report is absence, not zero. Claude Ultra
# removed the 5-hour limit, so a first-party payload can carry seven_day alone;
# drawing "5h:–%→–" there is furniture that describes nothing. The cache
# fallback above already covers a one-tick omission, so a window is dropped
# only when it is genuinely gone.
rate_part=""
if [ "$show_rate" = true ]; then
  if [ "$h5" != "–" ]; then
    rate_part+=$(printf "5h:%b${D}→${X}%b ${D}│${X} " \
      "$(color_pct "$h5")" "$(fmt_reset_countdown "$h5_reset")")
  fi
  if [ "$d7" != "–" ]; then
    rate_part+=$(printf "7d:%b${D}→${X}%b ${D}│${X} " \
      "$(color_pct "$d7")" "$(fmt_reset_date "$d7_reset")")
  fi
fi

# A `~` marks a cost derived from the registry rather than reported by the CLI.
# A third-party model missing from the registry shows nothing rather than the
# CLI's Anthropic-priced figure, which would be wrong by orders of magnitude.
# A first-party session shows its lifetime cost once the first fold finishes;
# `+?` marks tokens from a model the price table does not cover.
if [ "$first_party" = true ] && [ -n "$lifetime_cost" ]; then
  unpriced_mark=""
  [ "$lifetime_unpriced" = true ] && unpriced_mark="+?"
  cost_part="${YEL}\$${lifetime_cost}${unpriced_mark}${X}"
elif [ "$first_party" = true ]; then
  cost_part="${YEL}\$${cost}${X}"
elif [ -n "$estimated_cost" ]; then
  cost_part="${YEL}~\$$(echo "$estimated_cost" | awk '{printf ($1 >= 1 ? "%.2f" : "%.3f"), $1}')${X}"
else
  cost_part="${D}\$?${X}"
fi

printf "%b ${D}│${X} %bctx:%b ${D}↑${X}%s ${D}↓${X}%s ${D}│${X} %b ${D}│${X} ${BLUE}up:%s api:%s${X} ${D}│${X} ${G}+%s${X}${D}/${X}${R}-%s${X} ${D}│${X} ${MAG}%s${X}" \
  "$model_display" \
  "$rate_part" \
  "$(color_ctx "$ctx" "$exceeds_200k")" "$(fmt_tokens "$in_tok")" "$(fmt_tokens "$out_tok")" \
  "$cost_part" \
  "$elapsed" "$api_elapsed" \
  "$lines_add" "$lines_del" \
  "$repo"
