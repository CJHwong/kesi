#!/usr/bin/env python3
"""Sync the Codex profile with its kesi snapshot, one item at a time.

An item is one managed key in config.toml, AGENTS.md, or one theme file. The
sync state keeps the value both sides last agreed on, so a difference shows
which side changed:

  only the live profile changed  install keeps it, publish takes it
  only the snapshot changed      install takes it, publish leaves it
  both changed, differently      a conflict: you pick the one to keep

Only keys present in the kesi snapshot or in the sync state are managed. All
other keys in the live config.toml stay local, so a profile with a large
config.toml never publishes or rewrites its private settings. Hooks, providers,
sandbox and approval settings, plugins, MCP servers, and trust stay local even
when a snapshot lists them.

Publish asks before sharing a new live file and remembers a "keep local"
answer. Without a terminal, a run that needs an answer lists the questions,
changes nothing, and exits 3.

Python 3.11 or later is required for tomllib.
"""
import argparse
import difflib
import json
import re
import sys
import tomllib
from pathlib import Path

STATE_FILE = ".kesi-sync.json"
FILE_GROUPS = {"themes": "*.tmTheme"}
NEEDS_ANSWER = 3
LOCAL_SETTINGS = {
    "approval_policy", "sandbox_mode", "sandbox_workspace_write", "notify",
    "model_providers", "model_catalog_json", "mcp_servers", "plugins", "skills",
    "projects", "hooks", "desktop", "shell_environment_policy", "auth",
    "profile", "profiles", "notice", "marketplace", "developer_instructions",
    "model_instructions_file",
}
LOCAL_TUI_KEYS = {"screen_reader_detection_done", "sidebar_width_percent", "recap_2026_seen"}


class Absent:
    """The item does not exist on that side. JSON null is a real value."""

    def __repr__(self):
        return "<absent>"


ABSENT = Absent()


def always_local(path):
    if path[0] != "settings":
        return False
    if path[1] in LOCAL_SETTINGS:
        return True
    return len(path) > 2 and path[1] == "tui" and path[2] in LOCAL_TUI_KEYS


def decide(agreed, live, kesi):
    """Return which side changed: "same", "live", "kesi" or "conflict"."""
    if live == kesi:
        return "same"
    if agreed is ABSENT:
        if live is ABSENT:
            return "kesi"
        if kesi is ABSENT:
            return "live"
        return "conflict"
    if live == agreed:
        return "kesi"
    if kesi == agreed:
        return "live"
    return "conflict"


# ------------------------------------------------------------------ toml ---


def read_toml(path):
    return tomllib.loads(path.read_text()) if path.exists() else {}


def settings_items(settings):
    items = {}

    def walk(prefix, node):
        for key, value in node.items():
            path = ("settings",) + prefix + (key,)
            if isinstance(value, dict) and value:
                walk(prefix + (key,), value)
            else:
                items[path] = value

    walk((), settings)
    return items


def toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        pairs = ", ".join(f"{key} = {toml_value(item)}" for key, item in value.items())
        return "{ " + pairs + " }"
    raise TypeError(f"unsupported TOML value: {type(value).__name__}")


def comment_index(line):
    in_basic = in_literal = escaped = False
    for index, char in enumerate(line):
        if in_basic:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_basic = False
        elif in_literal:
            if char == "'":
                in_literal = False
        elif char == '"':
            in_basic = True
        elif char == "'":
            in_literal = True
        elif char == "#":
            return index
    return None


HEADER_RE = re.compile(r"^\s*\[\[?[^\]]+\]\]?\s*(?:#.*)?$")
KEY_RE = re.compile(r"^\s*([A-Za-z0-9_-]+)\s*=")


def is_header(line):
    return bool(HEADER_RE.match(line))


def section_bounds(lines, section):
    if section == "":
        for index, line in enumerate(lines):
            if is_header(line):
                return 0, index
        return 0, len(lines)
    header = f"[{section}]"
    start = None
    for index, line in enumerate(lines):
        if line.strip() == header or line.split("#", 1)[0].strip() == header:
            start = index + 1
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start, len(lines)):
        if is_header(lines[index]):
            end = index
            break
    return start, end


def key_pattern(key):
    return re.compile(rf"^\s*{re.escape(key)}\s*=")


def replace_line(line, key, value):
    index = comment_index(line)
    tail = line[index:].rstrip("\r\n") if index is not None else ""
    result = f"{key} = {toml_value(value)}"
    if tail:
        result += " " + tail
    return result + "\n"


def edit_toml(text, path, value):
    section = ".".join(path[1:-1])
    key = path[-1]
    lines = text.splitlines(keepends=True)
    bounds = section_bounds(lines, section)
    if value is ABSENT:
        if bounds is None:
            return text
        start, end = bounds
        pattern = key_pattern(key)
        kept = [line for index, line in enumerate(lines)
                if not (start <= index < end and pattern.match(line))]
        return "".join(kept)
    if bounds is None:
        prefix = text
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        if prefix and not prefix.endswith("\n\n"):
            prefix += "\n"
        header = f"[{section}]\n" if section else ""
        return prefix + header + f"{key} = {toml_value(value)}\n"
    start, end = bounds
    pattern = key_pattern(key)
    for index in range(start, end):
        if pattern.match(lines[index]):
            lines[index] = replace_line(lines[index], key, value)
            return "".join(lines)
    position = end
    while position > start and lines[position - 1].strip() == "":
        position -= 1
    lines.insert(position, f"{key} = {toml_value(value)}\n")
    return "".join(lines)


# ------------------------------------------------------------------ sides ---


class Side:
    """One side of the sync: the live profile or the kesi snapshot."""

    def __init__(self, settings_file, files, directories):
        self.settings_file = settings_file
        self.files = files  # item name -> path on this side
        self.directories = directories  # path group -> (directory, file pattern)
        self.linked_settings = settings_file.resolve() != settings_file
        self.linked_directories = {
            name: directory.resolve() != directory for name, (directory, _) in directories.items()
        }
        self.settings = {} if self.linked_settings else read_toml(settings_file)
        self.pending_settings = {}

    def file_path(self, path):
        if path[1] in self.files:
            return self.files[path[1]]
        directory, _ = self.directories[path[1]]
        return directory / path[2]

    def agreed_targets(self, agreed, local):
        targets = {}
        for path in agreed.keys() - local:
            if path[0] == "file":
                targets[self.file_path(path)] = agreed[path]
        return targets

    def private_path(self, path, targets):
        if path[0] == "settings":
            return self.linked_settings
        file = self.file_path(path)
        if self.linked_directories.get(path[1], False):
            return True
        target = file.resolve()
        if target == file:
            return False
        # An alias may expose only the version approved for the target itself.
        return target not in targets or not target.is_file() or target.read_text() != targets[target]

    def items(self, targets=None, local=()):
        targets = targets or {}
        items = settings_items(self.settings)
        files = {("file", name): file for name, file in self.files.items()}
        for name, (directory, pattern) in self.directories.items():
            if self.linked_directories[name]:
                continue
            files.update({("file", name, file.name): file for file in sorted(directory.glob(pattern))})
        for path, file in files.items():
            if self.private_path(path, targets) or not file.is_file():
                continue
            if path in local:
                # Presence protects the live override on install. Its contents stay private.
                items[path] = None
                continue
            items[path] = file.read_text()
        return items

    def put(self, path, value):
        if path[0] == "settings":
            self.pending_settings[path] = value
            if value is ABSENT:
                node = self.settings
                for part in path[1:-1]:
                    node = node.get(part, {}) if isinstance(node, dict) else {}
                if isinstance(node, dict):
                    node.pop(path[-1], None)
            else:
                node = self.settings
                for part in path[1:-1]:
                    node = node.setdefault(part, {})
                node[path[-1]] = value
            return
        target = self.file_path(path)
        if value is ABSENT:
            target.unlink(missing_ok=True)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value)

    def save(self):
        if not self.pending_settings:
            return
        text = self.settings_file.read_text() if self.settings_file.exists() else ""
        for path, value in sorted(self.pending_settings.items()):
            text = edit_toml(text, path, value)
        tomllib.loads(text)  # Refuse to write invalid TOML.
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings_file.write_text(text)


def live_side(config_dir):
    root = config_dir.resolve()
    files = {"AGENTS.md": root / "AGENTS.md"}
    directories = {name: (root / name, pattern) for name, pattern in FILE_GROUPS.items()}
    return Side(root / "config.toml", files, directories)


def kesi_side(repo_dir):
    repo_dir = repo_dir.resolve()
    files = {"AGENTS.md": repo_dir / "instructions" / "AGENTS.md"}
    directories = {name: (repo_dir / name, pattern) for name, pattern in FILE_GROUPS.items()}
    return Side(repo_dir / "settings" / "config.toml", files, directories)


# ------------------------------------------------------------------ state ---


def load_state(config_dir):
    path = config_dir / STATE_FILE
    raw = json.loads(path.read_text()) if path.exists() else {}
    agreed = {tuple(item[0]): item[1] for item in raw.get("agreed", [])}
    local = {tuple(item) for item in raw.get("local", [])}
    return agreed, local


def save_state(config_dir, agreed, local):
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / STATE_FILE).write_text(json.dumps({
        "agreed": [[list(path), value] for path, value in sorted(agreed.items())],
        "local": [list(path) for path in sorted(local)],
    }, indent=2) + "\n")


def label(path):
    if path[0] == "file":
        return "/".join(path[1:])
    return ".".join(path[1:])


# --------------------------------------------------------------- planning ---


def plan(mode, live, kesi, agreed, local):
    """Return (path, step) pairs. A step is what the run does with the item."""
    steps = []
    for path in sorted(set(live) | set(kesi)):
        live_value, kesi_value = live.get(path, ABSENT), kesi.get(path, ABSENT)
        if path in local or always_local(path):
            continue
        steps.append((path, step_for(mode, decide(agreed.get(path, ABSENT), live_value, kesi_value),
                                     agreed.get(path, ABSENT), kesi_value)))
    return steps


def step_for(mode, change, agreed, kesi_value):
    if change in ("same", "conflict"):
        return change
    if mode == "install":
        return "take_kesi" if change == "kesi" else "note_live"
    if change == "kesi":
        return "note_kesi"
    if agreed is ABSENT and kesi_value is ABSENT:
        return "ask_new"
    return "take_live"


# ----------------------------------------------------------------- asking ---


def show(value):
    return "(absent)" if value is ABSENT else json.dumps(value, ensure_ascii=False)


def describe(path, live_value, kesi_value):
    if path[0] == "settings":
        return [f"  live: {show(live_value)}", f"  kesi: {show(kesi_value)}"]
    before = [] if kesi_value is ABSENT else kesi_value.splitlines(keepends=True)
    after = [] if live_value is ABSENT else live_value.splitlines(keepends=True)
    diff = difflib.unified_diff(before, after, "kesi", "live")
    return ["  " + line.rstrip("\n") for line in diff]


CONFLICT_CHOICES = {"m": "keep mine", "k": "take kesi", "l": "keep local, never publish", "s": "skip for now"}
NEW_CHOICES = {"p": "publish", "l": "keep local, never publish", "s": "skip for now"}


def ask_terminal(question, choices):
    menu = ", ".join(f"{key} = {text}" for key, text in choices.items())
    while True:
        answer = input(f"{question} ({menu}): ").strip().lower()
        if answer in choices:
            return answer


# --------------------------------------------------------------- applying ---


def resolve(path, step, live_value, kesi_value, ask):
    """Return the answer for a step that needs one, else None."""
    if step not in ("conflict", "ask_new"):
        return None
    print(f"\n{label(path)}: " + ("both sides changed" if step == "conflict" else "new on this machine"))
    print("\n".join(describe(path, live_value, kesi_value)))
    if step == "conflict":
        return ask(f"Keep which for {label(path)}", CONFLICT_CHOICES)
    return ask(f"Publish {label(path)}", NEW_CHOICES)


def apply_step(path, step, answer, sides, values, records):
    """Write one item. Record what both sides now agree on."""
    live, kesi = sides
    live_value, kesi_value = values
    agreed, local = records
    if step == "same":
        agreed[path] = live_value
    elif step == "take_kesi" or answer == "k":
        live.put(path, kesi_value)
        agreed[path] = kesi_value
    elif step == "take_live" or answer in ("m", "p"):
        kesi.put(path, live_value)
        agreed[path] = live_value
    elif answer == "l":
        local.add(path)
        agreed.pop(path, None)
    if path in agreed and agreed[path] is ABSENT:
        del agreed[path]


def report(path, step, answer):
    messages = {
        "take_kesi": "updated from kesi",
        "take_live": "published",
        "note_live": "kept your local change; publish shares it",
        "note_kesi": "kesi has a newer version; install takes it",
    }
    answers = {"m": "kept yours", "p": "published", "k": "took kesi", "l": "marked local-only",
               "s": "skipped, asks again next time"}
    text = answers.get(answer) or messages.get(step)
    if text:
        print(f"{label(path)}: {text}")


def sync(mode, config_dir, repo_dir, ask=ask_terminal, interactive=True):
    state_file = config_dir / STATE_FILE
    if state_file.is_symlink():
        print(f"{mode}: the sync state must be a regular file", file=sys.stderr)
        return 1
    live, kesi = live_side(config_dir), kesi_side(repo_dir)
    agreed, local = load_state(config_dir)
    live_targets, kesi_targets = live.agreed_targets(agreed, local), kesi.agreed_targets(agreed, local)
    live_items, kesi_items = live.items(live_targets, local), kesi.items(kesi_targets, local)
    # Only snapshot keys and previously agreed keys are managed settings.
    managed = {path for path in set(kesi_items) | set(agreed) if path[0] == "settings"}
    live_items = {path: value for path, value in live_items.items()
                  if path[0] != "settings" or path in managed}
    kesi_items = {path: value for path, value in kesi_items.items()
                  if path[0] != "settings" or path in managed}
    # Omit both sides of private links; a missing item alone would mean deletion.
    for path in live_items.keys() | kesi_items.keys() | agreed.keys():
        if live.private_path(path, live_targets) or kesi.private_path(path, kesi_targets):
            live_items.pop(path, None)
            kesi_items.pop(path, None)
            agreed.pop(path, None)
        elif always_local(path):
            live_items.pop(path, None)
            kesi_items.pop(path, None)
            agreed.pop(path, None)
    steps = plan(mode, live_items, kesi_items, agreed, local)
    questions = [path for path, step in steps if step in ("conflict", "ask_new")]
    if questions and not interactive:
        print(f"{mode}: {len(questions)} item(s) need an answer. Nothing changed. Rerun in a terminal:",
              file=sys.stderr)
        for path in questions:
            print(f"  {label(path)}", file=sys.stderr)
        return NEEDS_ANSWER
    # Ask everything first, so a closed terminal leaves both sides untouched.
    answers = {}
    try:
        for path, step in steps:
            answers[path] = resolve(path, step, live_items.get(path, ABSENT), kesi_items.get(path, ABSENT), ask)
    except EOFError:
        print(f"\n{mode}: the input closed before every answer. Nothing changed.", file=sys.stderr)
        return NEEDS_ANSWER
    for path, step in steps:
        values = (live_items.get(path, ABSENT), kesi_items.get(path, ABSENT))
        apply_step(path, step, answers[path], (live, kesi), values, (agreed, local))
        report(path, step, answers[path])
    live.save()
    kesi.save()
    save_state(config_dir, agreed, local)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("install", "publish"))
    parser.add_argument("--config-dir", type=Path, required=True)
    parser.add_argument("--repo-dir", type=Path, required=True)
    args = parser.parse_args()
    args.config_dir.mkdir(parents=True, exist_ok=True)
    sys.exit(sync(args.mode, args.config_dir.resolve(), args.repo_dir.resolve(),
                  interactive=sys.stdin.isatty()))


if __name__ == "__main__":
    main()
