#!/usr/bin/env python3
"""PreToolUse hook for Bash: refuse or ask before a command that destroys work or skips a check.

It serves Claude Code and Codex.

It reads the words the shell would run, so text inside a commit message or a search
pattern does not count. When it cannot read a command, it falls back to a plain text
search, which refuses too much rather than too little.
"""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path, PurePosixPath

# Only Codex sets this name for a plugin hook. Codex differs in two ways: it runs the
# command after an "ask", and it does not load aliases, so plain rm deletes for real.
IN_CODEX = "PLUGIN_ROOT" in os.environ
# Many machines alias rm to a trash command, and a hook cannot see an alias.
ALIAS_ADVICE = "If rm is an alias for a trash command here, use plain rm without options. If not, use `trash`."
TRASH_ADVICE = "Use a trash command, such as `trash`." if IN_CODEX else ALIAS_ADVICE
DENY_DELETE = f"Recursive rm is blocked. {TRASH_ADVICE}"
DENY_NO_VERIFY = "Skipping git hooks is blocked. Fix the hook failure instead."
RM_NAME = "rm" if IN_CODEX else "Calling rm by its path"
DENY_RM_PATH = f"{RM_NAME} is blocked outside temp folders: it skips the trash. {TRASH_ADVICE}"
DENY_FIND = f"find -delete is blocked outside temp folders: it skips the trash. {TRASH_ADVICE}"
DENY_FORCE_PUSH = "Plain force push is blocked. Use `--force-with-lease`, which stops if someone else pushed."
ASK_RESET = "git reset --hard drops uncommitted changes."
# More names than this would push the answers off the screen.
MAX_LISTED = 20
ASK_CLEAN = "git clean deletes untracked files. Git cannot restore them."

SHELLS = {"bash", "sh", "zsh", "dash"}
# Programs that run their arguments as shell text.
RUNS_ARGUMENTS = {"eval", "trap", "ssh", "adb"}
OTHER_MACHINES = {"ssh", "adb"}
CONTAINERS = {"docker", "podman", "kubectl", "orb", "orbctl"}
# On a Mac, containers can see the host's own files under these paths.
MAC_FILES = ("/Users/", "/mnt/mac")
TEMP_FOLDERS = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")
CACHE_NAMES = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".DS_Store"}
SHELL_KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until", "{", "!"}
# Programs that only print or search their arguments.
READERS = {"echo", "printf", "grep", "egrep", "rg", "ag", "ls", "file", "stat", "cat", "which", "type", "man"}
KNOWN = SHELLS | RUNS_ARGUMENTS | {"rm", "git", "find"}
# git subcommands that run hooks. A changed hooks path on any other one skips nothing.
HOOKED = {"commit", "merge", "rebase", "cherry-pick", "revert", "am", "pull", "push"}
# git options, before the subcommand, whose value is the next word.
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
COMMIT_VALUE_OPTIONS = {"-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date"}
COMMIT_VALUE_LETTERS = "mFCctuS"
# git push options that take no value, so the word after them can be the target.
PUSH_FLAGS = re.compile(r"-[fquv]+|--|--(force|quiet|verbose|set-upstream|all|tags|mirror)")

VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
MAKES_TEMP = re.compile(r"\s*mktemp(\s+-[dqu]+|\s+-t\s+[\w.-]+|\s+/tmp/[\w.-]+)*\s*")
ASSIGNMENT = re.compile(r"^\w+\+?=")
HEREDOC = re.compile(
    r"^(?P<before>[^\n]*?)<<-?[ \t]*(?P<quote>['\"\\]?)(?P<name>\w+)['\"]?(?P<after>[^\n]*)\n"
    r"(?P<body>.*?)^[ \t]*(?P=name)\b",
    re.MULTILINE | re.DOTALL,
)
RUNS_A_SHELL = re.compile(r"(?:^|[\s;&|(/])(?:bash|sh|zsh|dash|ssh)(?![\w.-])")


class Scene:
    """Where a command runs, as far as the text tells. An unknown folder or value is None."""

    def __init__(self, folder=None, variables=(), machine="mac"):
        self.folder = folder
        self.variables = dict(variables)
        self.machine = machine
        # A loop variable keeps only its first value, so a check on the disk misses the others.
        self.has_loop = False

    def copy(self, machine=None):
        # What runs on another machine stays there, also inside a container.
        kept = self.machine if self.machine == "other" else machine or self.machine
        scene = Scene(self.folder, self.variables, kept)
        scene.has_loop = self.has_loop
        return scene

    def expand(self, word):
        """The word with its variables filled in, or None."""
        values = {"TMPDIR": "/tmp/TMPDIR", "HOME": str(Path.home()), **self.variables}
        names = [braced or bare for braced, bare in VARIABLE.findall(word)]
        if any(values.get(name) is None for name in names):
            return None
        expanded = VARIABLE.sub(lambda match: values[match[1] or match[2]], word)
        return None if "$" in expanded or "SUBSTITUTION" in expanded else expanded

    def resolve(self, word):
        """The full path the word names, or None."""
        expanded = self.expand(word)
        if not expanded:
            return None
        path = os.path.expanduser(expanded)
        if not path.startswith("/"):
            if self.folder is None:
                return None
            path = f"{self.folder}/{path}"
        return os.path.normpath(path)

    def remember_loop(self, name, values):
        """Keep the variable of `for NAME in ...` when every value is a temp path."""
        self.has_loop = self.has_loop or len(values) > 1
        paths = [self.resolve(value) or "" for value in values]
        is_temp = paths and name not in self.variables and all(path.startswith(TEMP_FOLDERS) for path in paths)
        self.variables[name] = paths[0] if is_temp else None

    def remember(self, words):
        """Keep NAME=value. A name that gets two different values is unknown."""
        if words[0] == "for" and words[2:3] == ["in"]:
            self.remember_loop(words[1], words[3:])
            return
        if words[0] in {"export", "local", "readonly"}:
            words = words[1:]
        if not all(ASSIGNMENT.match(word) for word in words):
            return
        for word in words:
            name, value = word.split("=", 1)
            value = None if re.search(r"\s", value) or name.endswith("+") else self.expand(value)
            name = name.rstrip("+")
            is_same = self.variables.get(name, value) == value
            self.variables[name] = value if is_same else None

    def is_harmless(self, word):
        """Whether deleting the word loses nothing of value on this machine."""
        if self.machine == "other":
            return True
        if self.machine == "container":
            return not (self.expand(word) or "").startswith(MAC_FILES)
        # Below a named temp folder, an unknown value cannot lead out: /tmp/run/slot$S.
        if re.match(r"(/private)?/tmp/[\w.-]", word):
            word = VARIABLE.sub("VALUE", word)
        path = self.resolve(word)
        return path is not None and (path.startswith(TEMP_FOLDERS) or is_cache(path))


def is_cache(path):
    """Whether a path, or a find pattern such as */__pycache__/*, names only cache files."""
    parts = [part.strip("*") for part in path.split("/")]
    return parts[-1].endswith(".pyc") or bool(set(parts) & CACHE_NAMES)


def find_substitution_end(text, start):
    """The index of the parenthesis that closes the one before start."""
    depth, position = 1, start
    while position < len(text):
        character = text[position]
        if character == "\\":
            position += 1
        elif character == "'":
            position = text.find("'", position + 1)
            if position == -1:
                break
        depth += {"(": 1, ")": -1}.get(text[position : position + 1], 0) if character != "\\" else 0
        if depth == 0:
            return position
        position += 1
    raise ValueError("unclosed command substitution")


def lift_substitutions(text):
    """Take $(...) and `...` out of the text, and drop comments. Returns (text, scripts)."""
    kept, scripts, position, in_double = [], [], 0, False
    while position < len(text):
        character = text[position]
        end = position + 1
        if character == "\\":
            end = position + 2
        elif character == "'" and not in_double:
            end = text.index("'", position + 1) + 1
        elif character == '"':
            in_double = not in_double
        elif text.startswith("$(", position):
            end = find_substitution_end(text, position + 2) + 1
            scripts.append(text[position + 2 : end - 1])
        elif character == "`":
            end = text.index("`", position + 1) + 1
            scripts.append(text[position + 1 : end - 1])
        elif character == "#" and not in_double and (position == 0 or text[position - 1] in " \t\n;"):
            newline = text.find("\n", position)
            position = len(text) if newline == -1 else newline
            continue
        is_script = character == "`" or text.startswith("$(", position)
        if is_script:
            kept.append("/tmp/MKTEMP" if MAKES_TEMP.fullmatch(scripts[-1]) else "SUBSTITUTION")
        else:
            kept.append(text[position:end])
        position = end
    return "".join(kept), scripts


def lift_heredocs(text):
    """Take heredoc bodies out of the text. Returns (text, [(script, machine that runs it)])."""
    scripts = []

    def replace(match):
        if RUNS_A_SHELL.search(match["before"]):
            last_command = re.split(r"[;&|(]+", match["before"])[-1]
            scripts.append((match["body"], machine_of(last_command.split())))
        elif not match["quote"]:
            scripts.extend((script, "mac") for script in lift_substitutions(match["body"].replace("'", ""))[1])
        return f"{match['before']} {match['after']}\n"

    return HEREDOC.sub(replace, text), scripts


def machine_of(words):
    """Which machine runs a command that follows these words."""
    programs = {program_of(word) for word in words}
    if programs & OTHER_MACHINES:
        return "other"
    return "container" if programs & CONTAINERS else "mac"


def split_commands(text):
    """The simple commands in the text, each as a list of words without quotes."""
    return [words for _, words in split_steps(text)]


def split_steps(text):
    """Each simple command with the separator before it, such as && or a new line."""
    # The escaped parentheses of find are words. The lexer would take them for a subshell.
    text = text.replace("\\\n", " ").replace("\\(", "-open").replace("\\)", "-close")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    steps = [["", []]]
    for word in lexer:
        if not word or not set(word) <= set(";&|()\n"):
            steps[-1][1].append(word)
        elif steps[-1][1]:
            steps.append([word, []])
        else:
            steps[-1][0] += word
    return [step for step in steps if step[1]]


def program_of(word):
    return PurePosixPath(word).name


def drop_keywords(words):
    while words and words[0] in SHELL_KEYWORDS:
        words = words[1:]
    return words


def strip_prefix(words):
    """Drop assignments, keywords and wrappers (sudo, xargs, docker exec), so the real program comes first."""
    while words and (ASSIGNMENT.match(words[0]) or words[0] in SHELL_KEYWORDS):
        words = words[1:]
    if not words or program_of(words[0]) in READERS:
        return words
    for index, word in enumerate(words):
        if program_of(word) in KNOWN:
            return words[index:]
    return words


def has_letter(arguments, letters):
    """Whether a short option such as -rf holds one of the letters."""
    return any(re.match(r"^-[a-zA-Z]+$", word) and set(word) & set(letters) for word in arguments)


def check_rm(arguments):
    if "--" in arguments:
        arguments = arguments[: arguments.index("--")]
    is_recursive = has_letter(arguments, "rR") or any(re.match(r"^--r", word) for word in arguments)
    return ("deny", DENY_DELETE) if is_recursive else None


def drop_redirections(words):
    """The words without `2> file` and the like."""
    kept, is_target = [], False
    for word in words:
        if word and set(word) <= set("<>&|"):
            kept = kept[:-1] if kept and kept[-1].isdigit() else kept
            is_target = True
        elif is_target:
            is_target = False
        else:
            kept.append(word)
    return kept


def check_rm_path(arguments, scene):
    targets = [word for word in drop_redirections(arguments) if not word.startswith("-")]
    is_harmless = targets and all(scene.is_harmless(word) for word in targets)
    return None if is_harmless or scene.machine == "other" else ("deny", DENY_RM_PATH)


def check_find(arguments, scene):
    arguments = drop_redirections(arguments)
    while arguments and re.match(r"^-[LHPEXdsx]+$", arguments[0]):
        arguments = arguments[1:]
    size = next((index for index, word in enumerate(arguments) if word[:1] in {"-", "!"}), len(arguments))
    folders, expression = arguments[:size] or ["."], arguments[size:]
    for index, word in enumerate(expression):
        if word not in {"-exec", "-execdir", "-ok"}:
            continue
        # The command gets what find found, so it is as safe as the folders searched.
        command = [part for each in expression[index + 1 :] for part in (folders if each == "{}" else [each])]
        verdict = check_command([part for part in command if part != "+"], scene)
        if verdict:
            return verdict
    names = [value for option, value in zip(expression, expression[1:]) if option in {"-name", "-path"}]
    # Without -o or a negation every condition must hold, so one cache pattern is enough.
    has_other_branch = set(expression) & {"-o", "-or", "!", "-not", ","}
    is_cache_only = not has_other_branch and any(is_cache(name) for name in names)
    if "-delete" not in expression or is_cache_only:
        return None
    if names:
        # A name filter makes the temp folder itself fine to search.
        folders = [folder for folder in folders if f"{scene.resolve(folder)}/" not in TEMP_FOLDERS]
    return None if all(scene.is_harmless(folder) for folder in folders) else ("deny", DENY_FIND)


def commit_skips_hooks(arguments):
    is_value = False
    for word in arguments:
        if is_value:
            is_value = False
            continue
        if word == "--":
            return False
        if word.startswith("--no-veri"):
            return True
        is_value = word in COMMIT_VALUE_OPTIONS
        if word.startswith("--") or not word.startswith("-"):
            continue
        flags = re.split(f"[{COMMIT_VALUE_LETTERS}]", word[1:])[0]
        if "n" in flags:
            return True
        # -am "text": the last letter takes the next word as its value.
        is_value = is_value or word[-1] in "mFCct" and len(flags) == len(word) - 2
    return False


def push_target(options):
    """The repository a push names, or None when an option before it may take a value."""
    for word in options:
        if not word.startswith("-"):
            return word
        if not PUSH_FLAGS.fullmatch(word):
            return None
    return None


def is_temp_repository(word, scene):
    """Whether the word is a full path in /tmp on this machine, to a repository that lives there."""
    path = scene.expand(word) or ""
    # The real $TMPDIR is not known here, so a link in it would go unseen.
    is_unsure = re.search(r"[*?\[{]|\.\.|/TMPDIR", path)
    is_unsure = is_unsure or scene.has_loop and "$" in word
    if scene.machine != "mac" or is_unsure or not re.match(r"(/private)?/tmp/.", path):
        return False
    # The places where git looks for the repository. A .git file means a worktree: its
    # branches live in another repository.
    places = [path, f"{path}/.git", f"{path}.git", f"{path}.git/.git"]
    return all(os.path.realpath(place).startswith(TEMP_FOLDERS) and not os.path.isfile(place) for place in places)


def check_push(options, scene):
    options = drop_redirections(options)
    is_forced = "--force" in options or has_letter(options, "f") or any(word.startswith("+") for word in options)
    if not is_forced or is_temp_repository(push_target(options) or "", scene):
        return None
    return "deny", DENY_FORCE_PUSH


def check_git(arguments, scene):
    has_other_hooks = False
    while arguments and arguments[0].startswith("-"):
        takes_value = arguments[0] in GIT_VALUE_OPTIONS
        if takes_value and arguments[1:2] and arguments[1].lower().startswith("core.hookspath="):
            has_other_hooks = True
        arguments = arguments[2 if takes_value else 1 :]
    if not arguments:
        return None
    subcommand, options = arguments[0], arguments[1:]
    if has_other_hooks and subcommand in HOOKED:
        return "deny", DENY_NO_VERIFY
    if subcommand == "commit":
        return ("deny", DENY_NO_VERIFY) if commit_skips_hooks(options) else None
    if any(word.startswith("--no-veri") for word in options):
        return "deny", DENY_NO_VERIFY
    if subcommand == "rm":
        return check_rm(options)
    if subcommand == "push":
        return check_push(options, scene)
    if subcommand == "reset" and "--hard" in options:
        return "ask", ASK_RESET
    if subcommand == "clean":
        is_dry_run = has_letter(options, "n") or "--dry-run" in options
        is_forced = has_letter(options, "f") or "--force" in options
        return ("ask", ASK_CLEAN) if is_forced and not is_dry_run else None
    return None


def check_shell(arguments, scene):
    for index, word in enumerate(arguments[:-1]):
        if re.match(r"^-[a-z]*c$", word):
            return check_script(arguments[index + 1], scene.copy())
    return None


def check_command(words, scene=None):
    scene = scene or Scene()
    whole, words = words, strip_prefix(words)
    machine = machine_of(whole[: len(whole) - len(words)])
    if machine != "mac":
        scene = scene.copy(machine)
    if not words:
        return None
    program, arguments = program_of(words[0]), words[1:]
    if program in SHELLS:
        return check_shell(arguments, scene)
    if program in RUNS_ARGUMENTS:
        # A host or a serial number can come first, so each argument is read on its own too.
        inner = scene.copy(machine_of([program]))
        texts = arguments[:1] if program == "trap" else [" ".join(arguments), *arguments]
        return strongest(check_script(text, inner.copy()) for text in texts)
    if program == "rm":
        skips_trash = IN_CODEX or "/" in words[0]
        return check_rm(arguments) or (check_rm_path(arguments, scene) if skips_trash else None)
    if program == "find":
        return check_find(arguments, scene)
    if program == "git":
        return check_git(arguments, scene)
    if program not in READERS and "--no-verify" in arguments:
        return "deny", DENY_NO_VERIFY
    return None


def strongest(verdicts):
    """A refusal wins over a question. The reset question comes last, because main may drop it."""
    found = [verdict for verdict in verdicts if verdict]
    return min(found, key=lambda verdict: (verdict[0] != "deny", verdict[1] == ASK_RESET), default=None)


def check_plain_text(text):
    if "--no-verify" in text:
        return "deny", DENY_NO_VERIFY
    if re.search(r"\brm\s+(-\w+\s+)*(-\w*[rR]|--recursive)", text):
        return "deny", DENY_DELETE
    return None


def check_steps(steps, scene):
    """Check each command in order, and follow cd and NAME=value on the way.

    After `cd X && ...` the folder is sure up to the next separator. After that it is sure
    only for a plain cd to a folder that exists, because a failed cd changes nothing.
    """
    is_plain = not any(
        set(separator) & set("()") or words[0] in SHELL_KEYWORDS | {"for", "case", "function"}
        for separator, words in steps
    )
    start = settled = scene.folder
    verdicts = []
    for separator, words in steps:
        words = drop_keywords(words)
        if separator.strip("\n") != "&&":
            scene.folder = settled
        if words[:1] == ["cd"] and len(words) == 2 and words[1][:1] != "-" and "||" not in separator:
            scene.folder = scene.resolve(words[1])
            is_sure = is_plain and not set(separator) & set("&|") and os.path.isdir(scene.folder or "")
            settled = scene.folder if is_sure else None
        elif set(words) & {"cd", "pushd", "popd"}:
            scene.folder = settled = None
        elif words:
            scene.remember(words)
            verdicts.append(check_command(words, scene))
    # A nested script may run before or after a cd, so the folder is sure only without one.
    scene.folder = start if settled == start else None
    return verdicts


def check_script(text, scene=None):
    scene = scene or Scene()
    try:
        without_heredocs, heredoc_scripts = lift_heredocs(text)
        plain, scripts = lift_substitutions(without_heredocs)
        steps = split_steps(plain)
    except ValueError:
        return check_plain_text(text)
    verdicts = check_steps(steps, scene)
    verdicts += [check_script(script, scene.copy()) for script in scripts]
    verdicts += [check_script(script, scene.copy(machine)) for script, machine in heredoc_scripts]
    return strongest(verdicts)


def reset_folder(words, folder):
    """The folder a plain `git [-C DIR] reset --hard` works in, or None when it is not plain."""
    words = drop_keywords(words)
    if words[:1] != ["git"]:
        return None
    words = words[1:]
    while words[:1] == ["-C"] and len(words) > 1:
        folder, words = join_folder(folder, words[1]), words[2:]
    return folder if words[:1] == ["reset"] else None


def join_folder(folder, target):
    """The folder after `cd target`, or None when only the shell knows it."""
    if folder is None or target == "-" or re.search(r"[$*?\[{]|SUBSTITUTION", target):
        return None
    return folder / Path(target).expanduser()


def reset_folders(script, start):
    """Every folder where the script runs git reset --hard, or None when one is unknown."""
    text, heredoc_scripts = lift_heredocs(script)
    plain, scripts = lift_substitutions(text)
    commands = split_commands(plain)
    # A loop or a subshell can change folder in ways this does not follow, and a stash
    # put back by the same command is not in the files yet.
    if any(set(words) & {"do", "stash", "pushd", "popd"} for words in commands) or re.search(r"\(\s*cd\b", plain):
        return None
    nested = scripts + [script for script, _ in heredoc_scripts]
    if any(check_script(script) == ("ask", ASK_RESET) for script in nested):
        return None
    folder, found = Path(start), []
    for words in commands:
        if words[0] == "cd":
            folder = join_folder(folder, words[1]) if len(words) == 2 else None
        elif check_command(words) == ("ask", ASK_RESET):
            found.append(reset_folder(words, folder))
    return None if None in found else found


def changed_files(folder):
    """Tracked files with uncommitted changes, or None when git cannot say."""
    command = ["git", "-c", "core.fsmonitor=false", "status", "--porcelain", "-z", "--no-renames", "-uno"]
    environment = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        result = subprocess.run(
            command, cwd=folder, env=environment, capture_output=True, text=True, timeout=5, check=True
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return [entry[3:] for entry in result.stdout.split("\0") if entry]


def refine_reset(script, start):
    """Ask about a reset only when it loses something, and name the files."""
    try:
        folders = reset_folders(script, start)
    except ValueError:
        folders = None
    if not folders:
        return "ask", ASK_RESET
    changes = [changed_files(folder) for folder in dict.fromkeys(folders)]
    if None in changes:
        return "ask", ASK_RESET
    names = ["".join(c if c.isprintable() else "?" for c in name) for files in changes for name in files]
    if not names:
        return None
    count = f"{len(names)} file" + ("s" if len(names) > 1 else "")
    listed = ", ".join(names[:MAX_LISTED]) + (", and others" if len(names) > MAX_LISTED else "")
    return "ask", f"git reset --hard drops uncommitted changes in {count}: {listed}"


def main():
    payload = json.load(sys.stdin)
    command = payload["tool_input"]["command"]
    verdict = check_script(command, Scene(payload.get("cwd")))
    if verdict == ("ask", ASK_RESET) and payload.get("cwd"):
        verdict = refine_reset(command, payload["cwd"])
    if verdict:
        decision, reason = verdict
        if IN_CODEX and decision == "ask":
            decision, reason = "deny", f"{reason.rstrip('.')}. Ask the user to run it."
        elif os.environ.get("BASH_GUARD") == "ask" and not IN_CODEX:
            decision = "ask"
        output = {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}
        print(json.dumps({"hookSpecificOutput": output}))


if __name__ == "__main__":
    main()
