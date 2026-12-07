#!/usr/bin/env python3
"""Emit a compact digest of an agent session transcript.

Handles Claude Code (claude/ollama) and Codex JSONL. Stdlib only.

Usage:
    python3 -I session_digest.py <transcript.jsonl>
    python3 -I session_digest.py <transcript.jsonl> --max-prompts 40
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, deque
from pathlib import Path

SKIP_PROMPTS = (
    "This session is being continued",
    "<task-notification>",
    "# AGENTS.md instructions",
    "You are Codex",
    "<environment_context>",
    "<skills_instructions>",
    "<user_instructions>",
    "## Skills",
)

REDACTIONS = (
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{8,}"), "xox*-[REDACTED]"),
    (re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{16,}"), "sk-[REDACTED]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "gh*_[REDACTED]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AKIA[REDACTED]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED_JWT]"),
    (re.compile(r"gAAAA[A-Za-z0-9_-]{20,}"), "[encrypted inter-agent payload]"),
)

ARTIFACT_PATTERNS = (
    re.compile(r"((?:~|\.)?/[\w@-]+/[\w./@-]+\.md)\b"),
    re.compile(r"([\w.-]+/[\w./-]+\.md)\b"),
    re.compile(r"\b((?:PLAN|TODO|HANDOFF|NOTES|README)\.md)\b"),
    re.compile(r"(https://github\.com/[^\s)\]\"']+/pull/\d+)"),
    re.compile(r"\b((?!UTF-|AES-|SHA-|ISO-|RFC-)[A-Z][A-Z0-9]{1,9}-\d{2,6})\b"),
)


def redact(text):
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def flat(text, limit):
    text = redact(" ".join(str(text).split()))
    return text[:limit]


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") in ("text", "input_text", "output_text")
        )
    return ""


def timestamp_of(record):
    stamp = record.get("timestamp")
    if stamp:
        return stamp
    payload = record.get("payload")
    if isinstance(payload, dict):
        return payload.get("timestamp") or ""
    return ""


def empty_state():
    return {
        "prompts": [],
        "assistant": deque(maxlen=6),
        "assistant_count": 0,
        "tools": deque(maxlen=60),
        "tool_counts": Counter(),
        "errors": deque(maxlen=20),
        "artifacts": [],
        "compacts": [],
        "meta": {},
        "first": "",
        "last": "",
        "total": 0,
    }


def track_time(state, stamp):
    if not stamp:
        return
    if not state["first"]:
        state["first"] = stamp
    state["last"] = stamp


def add_tool(state, index, name, payload_input):
    if isinstance(payload_input, dict):
        arg = (
            payload_input.get("command")
            or payload_input.get("file_path")
            or payload_input.get("pattern")
            or payload_input.get("skill")
        )
        if not arg:
            arg = json.dumps(payload_input, ensure_ascii=False)
    else:
        arg = str(payload_input)
    state["tools"].append((index, name, flat(arg, 140)))
    state["tool_counts"][name] += 1


def parse_claude(path, state):
    with open(path, errors="replace") as handle:
        for index, line in enumerate(handle, 1):
            state["total"] = index
            try:
                record = json.loads(line)
            except Exception:
                continue
            track_time(state, timestamp_of(record))
            record_type = record.get("type")
            if record_type == "user":
                content = (record.get("message") or {}).get("content")
                if isinstance(content, str):
                    text = " ".join(content.split())
                    if record.get("isCompactSummary") or text.startswith("This session is being continued"):
                        state["compacts"].append(index)
                    elif text and not text.startswith(SKIP_PROMPTS):
                        state["prompts"].append((index, flat(text, 240)))
                        collect_artifacts(state, text)
                elif isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                            state["errors"].append(
                                (index, "tool error: " + flat(str(block.get("content", "")), 160))
                            )
                if record.get("cwd") and not state["meta"].get("cwd"):
                    state["meta"]["cwd"] = record["cwd"]
                if record.get("gitBranch") and not state["meta"].get("git"):
                    state["meta"]["git"] = record["gitBranch"]
            elif record_type == "assistant":
                message = record.get("message") or {}
                content = message.get("content")
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text" and block.get("text"):
                        text = flat(block["text"], 800)
                        state["assistant"].append((index, text))
                        state["assistant_count"] += 1
                        collect_artifacts(state, block["text"])
                        if re.search(r"\b(429|rate limit|error:|failed)\b", text, re.I):
                            state["errors"].append((index, text[:160]))
                    elif block.get("type") == "tool_use":
                        add_tool(state, index, block.get("name", "?"), block.get("input") or {})


def parse_codex(path, state):
    with open(path, errors="replace") as handle:
        for index, line in enumerate(handle, 1):
            state["total"] = index
            try:
                record = json.loads(line)
            except Exception:
                continue
            track_time(state, timestamp_of(record))
            payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
            payload_type = payload.get("type")
            if record.get("type") == "session_meta" or payload_type == "session_meta":
                state["meta"]["cwd"] = payload.get("cwd", "")
                state["meta"]["session_id"] = payload.get("session_id", "")
                state["meta"]["version"] = payload.get("cli_version", "")
                state["meta"]["git"] = json.dumps(payload.get("git", ""), ensure_ascii=False)[:120]
            elif payload_type == "message":
                role = payload.get("role", "")
                text = text_of(payload.get("content"))
                if role == "user" and text and not text.startswith(SKIP_PROMPTS):
                    state["prompts"].append((index, flat(text, 240)))
                    collect_artifacts(state, text)
                elif role == "assistant" and text:
                    clipped = flat(text, 800)
                    state["assistant"].append((index, clipped))
                    state["assistant_count"] += 1
                    collect_artifacts(state, text)
                    if re.search(r"\b(429|rate limit|error:|failed)\b", clipped, re.I):
                        state["errors"].append((index, clipped[:160]))
            elif payload_type in ("function_call", "custom_tool_call"):
                add_tool(
                    state,
                    index,
                    payload.get("name", "?"),
                    payload.get("input") or payload.get("arguments") or "",
                )
            elif payload_type in ("error", "stream_error"):
                state["errors"].append((index, flat(str(payload.get("message", payload)), 160)))


def detect_runtime(path):
    text = str(path)
    if "/.codex/" in text or Path(text).name.startswith("rollout-"):
        return "codex"
    if "/.claude-ollama/" in text:
        return "ollama"
    if "/.pi/" in text:
        return "pi"
    return "claude"


def custom_title(path):
    path = Path(path)
    candidate = path.parent / path.stem / "custom-title.json"
    if not candidate.is_file():
        return ""
    try:
        data = json.loads(candidate.read_text(errors="replace") or "{}")
    except Exception:
        return ""
    if isinstance(data, str):
        return data
    return data.get("title") or data.get("customTitle") or ""


def human_size(value):
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.0f}{unit}"
        value /= 1024
    return f"{value:.1f}TB"


def select(items, limit):
    if len(items) <= limit:
        return items, 0
    head = 15
    tail = max(limit - head, 1)
    return items[:head] + items[-tail:], len(items) - limit


def collect_artifacts(state, text):
    for pattern in ARTIFACT_PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(1).strip("`'\"()[]")
            if value and value not in state["artifacts"]:
                state["artifacts"].append(value)


def artifacts(state):
    return state["artifacts"][:30]


def main():
    parser = argparse.ArgumentParser(description="Digest an agent session transcript.")
    parser.add_argument("path", help="transcript .jsonl path")
    parser.add_argument("--max-prompts", type=int, default=60)
    parser.add_argument("--tool-tail", type=int, default=15)
    parser.add_argument("--assistant-tail", type=int, default=2)
    args = parser.parse_args()

    path = os.path.expanduser(args.path)
    if not os.path.isfile(path):
        print(f"no such file: {path}", file=sys.stderr)
        return 1

    runtime = detect_runtime(path)
    state = empty_state()
    if runtime == "codex":
        parse_codex(path, state)
    else:
        parse_claude(path, state)
        if runtime == "pi" and not state["prompts"]:
            print("warning: pi transcript shape not recognised; parsed with the Claude rules", file=sys.stderr)

    size = os.path.getsize(path)
    prompt_title = state["prompts"][0][1] if state["prompts"] else ""
    title = custom_title(path) or prompt_title
    print("# Session digest")
    print()
    print(f"- path: {path}")
    print(f"- runtime: {runtime}")
    print(f"- size: {human_size(size)} ({state['total']} lines)")
    print(f"- time: {state['first'] or '?'} to {state['last'] or '?'}")
    print(f"- project: {state['meta'].get('cwd', '')}")
    if state["meta"].get("git"):
        print(f"- git: {state['meta']['git']}")
    if title:
        print(f"- title: {title}")
    if prompt_title and prompt_title != title:
        print(f"- first prompt: {prompt_title}")
    if size > 8 * 1024 * 1024 or state["total"] > 10000:
        print("- warning: large transcript. Work from this digest and targeted line ranges.")

    prompts, omitted = select(state["prompts"], args.max_prompts)
    print(f"\n## User prompts ({len(state['prompts'])})")
    for index, text in prompts:
        print(f"- [line {index}] {text}")
    if omitted:
        print(f"- ... {omitted} prompts omitted ...")

    assistants = list(state["assistant"])[-args.assistant_tail:]
    print(f"\n## Last assistant messages ({len(assistants)} of {state['assistant_count']})")
    for index, text in assistants:
        print(f"- [line {index}] {text}")

    print(f"\n## Tool calls ({sum(state['tool_counts'].values())})")
    counts = ", ".join(f"{name} {count}" for name, count in state["tool_counts"].most_common(12))
    if counts:
        print(f"Counts: {counts}")
    for index, name, arg in list(state["tools"])[-args.tool_tail:]:
        print(f"- [line {index}] {name}: {arg}")

    print(f"\n## Errors and stops ({len(state['errors'])})")
    for index, text in list(state["errors"])[-10:]:
        print(f"- [line {index}] {text}")
    if not state["errors"]:
        print("- none found")

    found = artifacts(state)
    print("\n## Artifact candidates")
    for value in found:
        print(f"- {value}")
    if not found:
        print("- none")

    print("\n## Suggested reads")
    print(f"- tail: lines {max(1, state['total'] - 79)}-{state['total']}")
    if state["compacts"]:
        print(f"- last compaction: line {state['compacts'][-1]}; read from there")
    print("- Read the plan or handoff file first, then the tail. Do not read the whole file.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
