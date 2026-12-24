# image-guard

A Claude Code `PreToolUse` hook. It decides, per model, whether the agent may
load images and PDFs directly into context.

Any Claude model is allowed. Any other model is denied unless you list it in
`config.yaml`. A denied agent is told why and what to do instead, so it reports
the file path rather than guessing at the contents.

This is an example. `install.sh` does not copy it or turn it on. Use it when you
run a model that cannot read images. Most current models can, so you rarely need it.

## Requirements

`bash` and `jq`. Nothing else.

## Setup

1. From the kesi folder, copy the hook into your profile:

   ```sh
   mkdir -p ~/.claude-ollama/hooks
   cp -R claude-ollama/hooks/image-guard ~/.claude-ollama/hooks/
   ```

2. Register it in `settings.json` under `hooks.PreToolUse`. The `Read` matcher
   means it only runs on file reads:

   ```json
   {
     "hooks": {
       "PreToolUse": [
         {
           "matcher": "Read",
           "hooks": [
             {
               "type": "command",
               "command": "~/.claude-ollama/hooks/image-guard/image-guard.sh",
               "statusMessage": "image-guard: check the file type"
             }
           ]
         }
       ]
     }
   }
   ```

   `~` expands. An absolute path works too. If `PreToolUse` already has entries,
   append this object to the array rather than replacing it.

3. Start a new session. Hooks load at startup.

To confirm it is wired, run any session with `--debug-file ./t.log` and look for:

```
Hook PreToolUse:Read (PreToolUse) success:
```

## Configure

Edit `config.yaml`. No code changes needed.

| Key | Meaning |
|---|---|
| `allow_models` | Non-Claude model ids permitted to load images. The example lists one. |
| `extensions` | File extensions treated as vision input. |
| `on_unknown_model` | `allow` or `deny`, used when the model cannot be read from the transcript. Defaults to `allow` so a missing transcript does not block ordinary work. |

`denied-guidance.txt` holds the text handed to a blocked agent. Keep it
actionable: the agent decides its next move from that text alone.

Claude models are matched by `claude` appearing in the model id. That covers
first-party ids (`claude-opus-5`), Bedrock
(`us.anthropic.claude-sonnet-4-5-20250929-v1:0`) and Vertex
(`claude-opus-4@20250514`). You do not list them.

Example, granting one non-Claude model the same permission:

```yaml
allow_models:
  - gpt-5.2
```

## What a blocked agent receives

```xml
<image-read-blocked>
  <model>gpt-5.2</model>
  <path>/a/x.png</path>
  <policy>Any Claude model may load images and PDFs directly. Other models must be listed in allow_models.</policy>
  <allowed-non-claude-models>(none configured)</allowed-non-claude-models>
  <remedy>Report the file path to the user and say what you needed from it, or skip the image and continue. ...</remedy>
  <config>/path/to/config.yaml</config>
</image-read-blocked>
```

The format is XML so an agent can parse it and self-mitigate. `allowed-non-claude-models`
fills in from `config.yaml`, so once something is allowlisted the agent is told
what it can delegate to.

## How it finds the model

`PreToolUse` input carries no `model` field. It does carry `transcript_path`,
and the transcript records `message.model` on every assistant turn, so the last
non-synthetic value is the model in force right now. That reflects a mid-session
`/model` switch, which capturing the model once at `SessionStart` would not.

Only the last 200 transcript lines are scanned, so cost stays flat as a session
grows. Measured at 20ms per read against a 2.6 MB transcript.

## Limits

- **Clipboard paste is not covered.** Pasting an image into the prompt never
  becomes a `Read` call, so no hook fires and no rule applies. The image reaches
  whatever model you are on.
- Covers the `Read` tool only. An MCP tool returning image blocks, or a
  `WebFetch` of an image URL, goes through a different path.
- Every `Read` pays the 20ms, including text files.
- A malformed or unreadable `config.yaml` fails open and warns on stderr, rather
  than blocking all reads.

## Testing a change

The script reads one JSON object on stdin and writes one on stdout. Exercise it
without starting a session, or run `python3 -m unittest discover -s claude-ollama/tests`:

```sh
printf '%s\n' '{"type":"assistant","message":{"model":"gpt-5.2"}}' > /tmp/t.jsonl
printf '{"tool_input":{"file_path":"/a/x.png"},"transcript_path":"/tmp/t.jsonl"}' \
  | ~/.claude-ollama/hooks/image-guard/image-guard.sh
```

`{}` means allow. A `hookSpecificOutput` object with
`"permissionDecision": "deny"` means blocked. Swap the model id to
`claude-opus-5` and it should return `{}`.
