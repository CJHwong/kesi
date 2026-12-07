#!/usr/bin/env python3
"""Find agent session transcripts by id, title, or project.

Searches the Claude Code, Claude Ollama, Codex, and Pi stores. Stdlib only.

Usage:
    python3 -I find_session.py --id 0abfa4af
    python3 -I find_session.py --id 01a240f7 --runtime codex
    python3 -I find_session.py --title "Claude Code setup test"
    python3 -I find_session.py --title studio --project open-imagine
    python3 -I find_session.py --text "GB10 headroom" --project open-imagine --since 30d
"""

import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

HOME = Path.home()

STORE_GLOBS = {
    "claude": [".claude/projects/*/*.jsonl"],
    "ollama": [".claude-ollama/projects/*/*.jsonl"],
    "codex": [".codex/sessions/**/*.jsonl", ".codex/archived_sessions/**/*.jsonl"],
    "pi": [".pi/**/*.jsonl"],
}

HISTORY_FILES = (
    ("claude", ".claude/history.jsonl"),
    ("ollama", ".claude-ollama/history.jsonl"),
    ("codex", ".codex/history.jsonl"),
)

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


def runtime_of(path):
    text = str(path)
    if "/.codex/" in text:
        return "codex"
    if "/.claude-ollama/" in text:
        return "ollama"
    if "/.pi/" in text:
        return "pi"
    return "claude"


def count_lines(path):
    total = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            total += chunk.count(b"\n")
    return total


def text_of_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") in ("text", "input_text"):
                parts.append(block.get("text", ""))
        return " ".join(parts)
    return ""


def read_meta(path, max_lines=300):
    meta = {"cwd": "", "session_id": Path(path).stem, "git": "", "first": "", "last": ""}
    try:
        with open(path, errors="replace") as handle:
            for index, line in enumerate(handle):
                if index >= max_lines:
                    break
                try:
                    record = json.loads(line)
                except Exception:
                    continue
                stamp = record.get("timestamp")
                if stamp:
                    if not meta["first"]:
                        meta["first"] = stamp
                    meta["last"] = stamp
                payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
                if record.get("type") == "session_meta" or payload.get("type") == "session_meta":
                    meta["cwd"] = payload.get("cwd", "")
                    meta["session_id"] = payload.get("session_id", meta["session_id"])
                    meta["git"] = json.dumps(payload.get("git", ""), ensure_ascii=False)[:120]
                if record.get("cwd") and not meta["cwd"]:
                    meta["cwd"] = record["cwd"]
                if record.get("gitBranch") and not meta["git"]:
                    meta["git"] = record["gitBranch"]
    except OSError as error:
        meta["error"] = str(error)
    return meta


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


def first_prompt(path, max_lines=400):
    try:
        with open(path, errors="replace") as handle:
            for index, line in enumerate(handle):
                if index >= max_lines:
                    break
                try:
                    record = json.loads(line)
                except Exception:
                    continue
                if record.get("type") == "user":
                    content = (record.get("message") or {}).get("content")
                    if isinstance(content, str) and not content.startswith(SKIP_PROMPTS):
                        return " ".join(content.split())
                payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
                if payload.get("type") == "message" and payload.get("role") == "user":
                    text = text_of_content(payload.get("content"))
                    if text and not text.startswith(SKIP_PROMPTS):
                        return " ".join(text.split())
    except OSError:
        return ""
    return ""


def glob_paths(name, runtimes):
    paths = set()
    for runtime, patterns in STORE_GLOBS.items():
        if runtimes and runtime not in runtimes:
            continue
        for pattern in patterns:
            expanded = str(HOME / pattern.replace("*.jsonl", f"*{name}*.jsonl"))
            paths.update(glob.glob(expanded, recursive=True))
    return sorted(paths)


def all_paths(limit):
    paths = []
    for patterns in STORE_GLOBS.values():
        for pattern in patterns:
            paths.extend(glob.glob(str(HOME / pattern), recursive=True))
    unique = []
    seen = set()
    for path in sorted(paths, key=lambda p: os.path.getmtime(p), reverse=True):
        if path in seen:
            continue
        seen.add(path)
        unique.append(path)
        if len(unique) >= limit:
            break
    return unique


def matches_project(meta, project):
    if not project:
        return True
    return project.rstrip("/").lower() in meta.get("cwd", "").lower()


def report(path, meta, title, as_json):
    runtime = runtime_of(path)
    size = os.path.getsize(path)
    lines = count_lines(path) if size <= 20 * 1024 * 1024 else -1
    when = datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="minutes")
    row = {
        "path": path,
        "runtime": runtime,
        "project": meta.get("cwd", ""),
        "bytes": size,
        "lines": lines,
        "modified": when,
        "title": title[:140],
    }
    if as_json:
        return row
    print(f"{path}\t{runtime}\t{meta.get('cwd', '')}\t{size}\t{lines}\t{when}\t{title[:140]}")
    return row


def by_id(session_id, runtimes, project, as_json):
    name = session_id.strip().lower()
    rows = []
    for path in glob_paths(name, runtimes):
        if name not in Path(path).stem.lower():
            continue
        meta = read_meta(path)
        if not matches_project(meta, project):
            continue
        title = custom_title(path) or first_prompt(path)
        row = report(path, meta, title, as_json)
        if row:
            rows.append(row)
    return rows


def by_title(title, runtimes, project, limit, as_json):
    wanted = title.lower().strip()
    rows = []
    for path in all_paths(limit):
        if runtimes and runtime_of(path) not in runtimes:
            continue
        meta = read_meta(path, max_lines=80)
        if not matches_project(meta, project):
            continue
        found = custom_title(path)
        if not found:
            found = first_prompt(path, max_lines=120)
        if wanted not in found.lower():
            continue
        row = report(path, meta, found, as_json)
        if row:
            rows.append(row)
        if len(rows) >= 5:
            break
    return rows


def parse_since(value):
    if not value:
        return 0
    value = value.strip()
    if value.endswith("d") and value[:-1].isdigit():
        return time.time() - int(value[:-1]) * 86400
    try:
        return datetime.strptime(value, "%Y-%m-%d").timestamp()
    except ValueError:
        return 0


def history_hits(terms, since, project, runtimes, limit=20):
    wanted = [term.lower() for term in terms if term]
    best = {}
    for runtime, relative in HISTORY_FILES:
        if runtimes and runtime not in runtimes:
            continue
        path = HOME / relative
        if not path.is_file():
            continue
        with open(path, errors="replace") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                except Exception:
                    continue
                if runtime == "codex":
                    text = record.get("text", "")
                    session_id = record.get("session_id", "")
                    stamp = record.get("ts", 0)
                    project_value = ""
                else:
                    text = record.get("display", "")
                    session_id = record.get("sessionId", "")
                    stamp = (record.get("timestamp") or 0) / 1000
                    project_value = record.get("project", "")
                if not text or not session_id:
                    continue
                if since and stamp and stamp < since:
                    continue
                if project and project_value and project.lower() not in project_value.lower():
                    continue
                lowered = text.lower()
                if not all(term in lowered for term in wanted):
                    continue
                score = sum(lowered.count(term) for term in wanted)
                current = best.get(session_id)
                if current is None or score > current["score"] or stamp > current["ts"]:
                    best[session_id] = {
                        "session_id": session_id,
                        "runtime": runtime,
                        "project": project_value,
                        "ts": stamp,
                        "score": score,
                        "snippet": " ".join(text.split())[:180],
                    }
    rows = sorted(best.values(), key=lambda row: (row["score"], row["ts"]), reverse=True)
    return rows[:limit]


def by_text(terms, since, project, runtimes, as_json):
    rows = []
    for hit in history_hits(terms, since, project, runtimes):
        path = None
        meta = None
        for candidate in glob_paths(hit["session_id"], runtimes):
            if hit["session_id"] not in Path(candidate).stem.lower():
                continue
            candidate_meta = read_meta(candidate)
            if not matches_project(candidate_meta, project):
                continue
            path = candidate
            meta = candidate_meta
            break
        if path:
            row = report(path, meta, hit["snippet"], as_json)
        else:
            row = {
                "path": f"history:{hit['session_id']}",
                "runtime": hit["runtime"],
                "project": hit["project"],
                "bytes": 0,
                "lines": 0,
                "modified": (
                    datetime.fromtimestamp(hit["ts"]).isoformat(timespec="minutes")
                    if hit["ts"]
                    else ""
                ),
                "title": hit["snippet"],
            }
            if not as_json:
                print(
                    f"{row['path']}\t{row['runtime']}\t{row['project']}"
                    f"\t0\t0\t{row['modified']}\t{row['title']}"
                )
        row["score"] = hit["score"]
        row["match"] = hit["snippet"]
        rows.append(row)
    return rows


def by_recent(project, since, runtimes, limit, as_json):
    rows = []
    for path in all_paths(limit):
        if runtimes and runtime_of(path) not in runtimes:
            continue
        if since and os.path.getmtime(path) < since:
            continue
        meta = read_meta(path, max_lines=80)
        if not matches_project(meta, project):
            continue
        title = custom_title(path) or first_prompt(path, max_lines=120)
        rows.append(report(path, meta, title, as_json))
        if len(rows) >= 10:
            break
    return rows


def main():
    parser = argparse.ArgumentParser(description="Find agent session transcripts.")
    parser.add_argument("--id", help="session id or partial id")
    parser.add_argument("--text", help="keywords from the user prompts")
    parser.add_argument("--title", help="title or text from the first prompt")
    parser.add_argument("--project", help="project path fragment")
    parser.add_argument("--since", help="only sessions since YYYY-MM-DD or Nd")
    parser.add_argument("--runtime", action="append", choices=sorted(STORE_GLOBS),
                        help="limit to a runtime; repeatable")
    parser.add_argument("--limit", type=int, default=3000,
                        help="files to scan for a title search (default 3000)")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()

    if not any((args.id, args.text, args.title, args.project, args.since)):
        parser.error("pass --id, --text, --title, --project, or --since")

    since = parse_since(args.since)
    rows = []
    if args.id:
        rows = by_id(args.id, args.runtime, args.project, args.json)
    if not rows and args.text:
        rows = by_text(args.text.split(), since, args.project, args.runtime, args.json)
    if not rows and args.title:
        rows = by_title(args.title, args.runtime, args.project, args.limit, args.json)
    if not rows and (args.project or args.since):
        rows = by_recent(args.project, since, args.runtime, args.limit, args.json)

    if args.json:
        print(json.dumps(rows, indent=2))
    if not rows:
        print("no session found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
