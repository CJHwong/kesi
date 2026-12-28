#!/usr/bin/env python3
"""Sync the claude-ollama profile with its kesi snapshot, one item at a time.

An item is one settings key (one entry, for a key that holds an object),
CLAUDE.md, the status line script, or one command or theme file. The state file keeps the value both sides last
agreed on, so a difference shows which side changed:

  only the live profile changed  install keeps it, publish takes it
  only the snapshot changed      install takes it, publish leaves it
  both changed, differently      a conflict: you pick the one to keep

Some settings never leave the machine: hooks, statusLine, claudeMdExcludes,
permissions, credential helpers, marketplace entries, and private env names. Publish asks before it
shares a new live item, and remembers a "keep local" answer. Install never
touches a local-only item that already exists.

Without a terminal, a run that needs an answer lists the questions, changes
nothing, and exits 3.
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

STATE_FILE = ".kesi-sync.json"
PLACEHOLDER = "__CONFIG_DIR__"
LOCAL_SETTINGS = {
    "hooks", "statusLine", "claudeMdExcludes", "permissions", "extraKnownMarketplaces",
    "skipDangerousModePermissionPrompt", "skipAutoPermissionPrompt",
    "apiKeyHelper", "awsAuthRefresh", "awsCredentialExport", "otelHeadersHelper",
    "forceLoginOrgUUID", "mcpServers", "pluginConfigs",
}
PRIVATE_ENV = re.compile(
    r"HEADER|TOKEN|SECRET|PASSWORD|PASSWD|KEY|AUTH|CREDENTIAL|COOKIE|BEARER|CERT|"
    r"ENDPOINT|HOST|URL|PROXY|DSN|^OTEL_|^AWS_PROFILE$", re.I,
)
CREDENTIAL_SETTING = re.compile(
    r"API[_-]?KEY|AUTHORIZATION|(?:ACCESS|AUTH|REFRESH)[_-]?TOKEN|CREDENTIAL|SECRET|PASSWORD", re.I,
)
NEEDS_ANSWER = 3
FILE_GROUPS = {"commands": "*.md", "themes": "*.json"}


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
    if any(CREDENTIAL_SETTING.search(name) for name in path[1:]):
        return True
    return path[1] == "env" and len(path) > 2 and bool(PRIVATE_ENV.search(path[2]))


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


# ------------------------------------------------------------------ sides ---


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def settings_items(settings):
    items = {}
    for key, value in settings.items():
        if isinstance(value, dict):
            for name, entry in value.items():
                items[("settings", key, name)] = entry
        else:
            items[("settings", key)] = value
    return items


def set_setting(settings, path, value):
    if len(path) == 2:
        settings[path[1]] = value
        return
    settings.setdefault(path[1], {})[path[2]] = value


def delete_setting(settings, path):
    if len(path) == 2:
        settings.pop(path[1], None)
        return
    group = settings.get(path[1], {})
    group.pop(path[2], None)
    if not group:
        settings.pop(path[1], None)


class Side:
    """One side of the sync: the live profile or the kesi snapshot."""

    def __init__(self, settings_file, files, directories, config_dir=None):
        self.settings_file = settings_file
        self.files = files  # item name -> path on this side
        self.directories = directories  # path group -> (directory, file pattern)
        # The live side writes its real path; the snapshot keeps a placeholder.
        self.config_dir = config_dir
        self.linked_settings = settings_file.resolve() != settings_file
        self.linked_directories = {
            name: directory.resolve() != directory for name, (directory, _) in directories.items()
        }
        self.settings = {} if self.linked_settings else read_json(settings_file)
        self.changed_settings = False

    def file_path(self, path):
        if path[1] in self.files:
            return self.files[path[1]]
        directory, _ = self.directories[path[1]]
        return directory / path[2]

    def to_shared(self, text):
        return text.replace(str(self.config_dir), PLACEHOLDER) if self.config_dir else text

    def from_shared(self, text):
        return text.replace(PLACEHOLDER, str(self.config_dir)) if self.config_dir else text

    def agreed_targets(self, agreed, local):
        targets = {}
        for path in agreed.keys() - local:
            if path[0] == "file":
                contents = agreed[path]
                targets[self.file_path(path)] = self.from_shared(contents) if path[1] == "commands" else contents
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
            if self.config_dir and path in local:
                # Presence protects the live override on install. Its contents stay private.
                items[path] = None
                continue
            contents = file.read_text()
            items[path] = self.to_shared(contents) if path[1] == "commands" else contents
        return items

    def put(self, path, value):
        if path[0] == "settings":
            self.changed_settings = True
            if value is ABSENT:
                delete_setting(self.settings, path)
            else:
                set_setting(self.settings, path, value)
            return
        target = self.file_path(path)
        if value is ABSENT:
            target.unlink(missing_ok=True)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.from_shared(value))

    def save(self):
        if self.changed_settings:
            write_json(self.settings_file, self.settings)


def live_side(config_dir):
    root = config_dir.resolve()
    files = {name: root / name for name in ("CLAUDE.md", "statusline-command.sh")}
    directories = {name: (root / name, pattern) for name, pattern in FILE_GROUPS.items()}
    return Side(root / "settings.json", files, directories, config_dir=config_dir)


def kesi_side(repo_dir):
    repo_dir = repo_dir.resolve()
    files = {"CLAUDE.md": repo_dir / "instructions" / "CLAUDE.md",
             "statusline-command.sh": repo_dir / "statusline" / "statusline-command.sh"}
    directories = {name: (repo_dir / name, pattern) for name, pattern in FILE_GROUPS.items()}
    return Side(repo_dir / "settings" / "settings.json", files, directories)


# ------------------------------------------------------------------ state ---


def load_state(config_dir):
    raw = read_json(config_dir / STATE_FILE)
    agreed = {tuple(path): value for path, value in raw.get("agreed", [])}
    local = {tuple(path) for path in raw.get("local", [])}
    return agreed, local


def save_state(config_dir, agreed, local):
    write_json(config_dir / STATE_FILE, {
        "agreed": [[list(path), value] for path, value in sorted(agreed.items())],
        "local": [list(path) for path in sorted(local)],
    })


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
            if mode == "install" and live_value is ABSENT and kesi_value is not ABSENT:
                steps.append((path, "add_local"))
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
    elif step == "add_local":
        live.put(path, kesi_value)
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
        "add_local": "added from kesi",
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


def sync(mode, config_dir, repo_dir, ask=ask_terminal, interactive=True, kesi_path=None):
    state_file = config_dir / STATE_FILE
    if state_file.is_symlink():
        print(f"{mode}: the sync state must be a regular file", file=sys.stderr)
        return 1
    live, kesi = live_side(config_dir), kesi_side(repo_dir)
    agreed, local = load_state(config_dir)
    live_targets, kesi_targets = live.agreed_targets(agreed, local), kesi.agreed_targets(agreed, local)
    live_items, kesi_items = live.items(live_targets, local), kesi.items(kesi_targets)
    if kesi_path:
        kesi_items[("settings", "extraKnownMarketplaces", "kesi")] = {
            "source": {"source": "directory", "path": str(kesi_path)}}
    # Omit both sides of private links; a missing item alone would mean deletion.
    for path in live_items.keys() | kesi_items.keys() | agreed.keys():
        if live.private_path(path, live_targets) or kesi.private_path(path, kesi_targets):
            live_items.pop(path, None)
            kesi_items.pop(path, None)
            agreed.pop(path, None)
        elif always_local(path):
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
    parser.add_argument("--kesi-path", type=Path)
    args = parser.parse_args()
    args.config_dir.mkdir(parents=True, exist_ok=True)
    sys.exit(sync(args.mode, args.config_dir.resolve(), args.repo_dir.resolve(),
                  interactive=sys.stdin.isatty(), kesi_path=args.kesi_path))


if __name__ == "__main__":
    main()
