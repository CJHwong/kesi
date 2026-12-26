"""Runs each case through the guard the way Claude Code and Codex do. Nothing here executes a case."""


import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).parent.parent / "hooks" / "bash-guard.sh"

CASES = {
    "deny": [
        "/bin/rm notes.txt",
        "/bin/rm -f notes.txt",
        "cd app && /usr/bin/rm notes.txt",
        "sudo /bin/rm notes.txt",
        "ls | xargs /bin/rm",
        "find . -name x -exec /bin/rm {} +",
        "bash -c '/bin/rm notes.txt'",
        "find . -name '*.log' -delete",
        "rm -rf build",
        "rm -r build",
        "rm -fr build",
        "rm -Rf build",
        "rm -f -r build",
        "rm build -rf",
        "rm --recursive build",
        "/bin/rm -rf build",
        "sudo rm -rf build",
        "sudo -u root rm -fr build",
        "cd app && rm -fr build",
        "cd app\nrm -fr build",
        "if true; then rm -fr build; fi",
        "ls | xargs -0 rm -fr",
        "find . -name x -exec rm -fr {} \\;",
        "bash -c 'rm -fr build'",
        "bash -lc 'cd app && rm -fr build'",
        "ssh server 'rm -fr build'",
        'eval "rm -fr build"',
        'echo "$(rm -fr build)"',
        "echo `rm -fr build`",
        "bash <<'EOF'\nrm -fr build\nEOF",
        "cat <<EOF\n$(rm -fr build)\nEOF",
        "DEBUG=1 rm -fr build",
        "docker exec web bash -c 'rm -fr build'",
        "docker exec web rm -fr build",
        "./with-lock.sh orb run -m vm bash -lc 'rm -fr build'",
        "adb -s 1 shell 'rm -r /data/x'",
        "ssh server rm -fr build",
        "trap 'rm -rf $D' EXIT",
        "orb -m vm bash -c 'cd app && rm -r build'",
        "git rm -r docs",
        "git commit --no-verify -m x",
        "git commit -n -m x",
        "git commit -anm x",
        'git commit -m "fix it" -n',
        "git -C app commit -n -m x",
        "git push --no-verify",
        "git -c core.hooksPath=/dev/null commit -m x",
        "gt submit --no-verify",
        "echo it's broken && rm -rf build",
        "git push --force",
        "git push -f origin topic",
        "git push -fu origin topic",
        "git push origin +main",
        "cd app && git push --force",
    ],
    "ask": [
        "git reset --hard HEAD~3",
        "git clean -fdx",
    ],
    "pass": [
        "ls -l /bin/rm",
        "grep -n '/bin/rm x' notes.md",
        "rm notes.txt",
        "rm -f notes.txt",
        "rm -- -r",
        "ls -r",
        "docker rm -f web",
        "brew install git",
        "ssh server 'grep \"rm -rf\" notes.txt'",
        "git -c core.hooksPath=/dev/null status",
        "docker run --rm -r 1 image",
        "grep -rn 'rm -rf' scripts",
        'rg -- "--no-verify" scripts',
        'git commit -m "block rm -rf and --no-verify"',
        'git commit -m "note"',
        'git commit -am "never use -n"',
        "git commit -m \"$(cat <<'EOF'\nblock rm -rf, it's \"bad\"\n\n--no-verify too\nEOF\n)\"",
        "cat > notes.md <<'EOF'\nnever run rm -rf or git push --force\nEOF",
        "ls # rm -rf build",
        "git push -n origin topic",
        "git push -u origin topic",
        "git push --force-with-lease",
        "git reset --soft HEAD~1",
        "git clean -nfd",
        "git log --oneline -n 5",
        "find . -name '*.log'",
        "echo $((1 + 2))",
        "ls 2>&1 | head -n 3",
    ],
}


# BASH_GUARD as set when the session starts, then the verdict for each command.
SWITCH_CASES = {
    "off": {"/bin/rm notes.txt": "pass", "git reset --hard": "pass", "ls": "pass"},
    "ask": {"/bin/rm notes.txt": "ask", "git reset --hard": "ask", "git push -f": "ask", "ls": "pass"},
    "": {"/bin/rm notes.txt": "deny", "git reset --hard": "ask", "ls": "pass"},
    "typo": {"/bin/rm notes.txt": "deny", "git reset --hard": "ask"},
}
# Typed inside a command, the switch must do nothing.
CASES["deny"] += ["BASH_GUARD=off /bin/rm notes.txt", "export BASH_GUARD=off; /bin/rm notes.txt"]


# Run from a folder outside temp. "sub" exists there.
DELETE_CASES = {
    "deny": [
        "find . -delete",
        "find -name x -delete",
        "find sub -delete",
        "find ~/notes -delete",
        "find $HOME/notes -delete",
        "find /tmp -delete",
        "find /tmp/../Users/example -delete",
        "find /tmp -type f -delete",
        "find /tmp ~/notes -name x -delete",
        "find /tmp/$WHERE -delete",
        "find /tmp/a/../../$WHERE -delete",
        "find $WHERE/tmp/a -delete",
        "for d in /tmp/a ~/notes; do find $d -delete; done",
        "for d in $(ls); do find $d -delete; done",
        "for d in *; do /bin/rm $d; done",
        "d=~/notes; for d in /tmp/a; do ls; done; find $d -delete",
        "find . -name '*.pyc' -o -path '*/__pycache__/*' -o -name x -delete",
        "find . -not -path '*__pycache__*' -delete",
        "find . -name 'pycache*' -delete",
        "find /tmp/a ~/notes -delete",
        "find . \\( -name a -o -name b \\) -delete",
        "find $WHERE -delete",
        "D=$(pwd); find $D -delete",
        "D=/tmp/a; D=~/notes; find $D -delete",
        "D=~/notes; [ -z $X ] || D=/tmp/a; find $D -delete",
        "D='/tmp/a /Users/example'; find $D -delete",
        "D=$(mktemp -d ./work.XXXX); find $D -delete",
        "cd /tmp/no-such-folder; find . -delete",
        "cd /tmp/a && ls; find . -delete",
        "ls && cd /tmp; find x -delete",
        "[ -d a ] && cd /tmp && ls; find x -delete",
        "(cd /tmp && ls); find x -delete",
        "cd sub || cd /tmp && find x -delete",
        "if ls; then cd /tmp; fi; find x -delete",
        "if ls\nthen\ncd /tmp\nfi\nfind x -delete",
        "cd /tmp && cd - && find x -delete",
        "pushd /tmp && popd && find x -delete",
        "find . -name '*.py' -delete",
        "find . -name '*.pyc' -o -name '*.py' -delete",
        "find . ! -name '*.pyc' -delete",
        "find ~/notes -exec /bin/rm {} +",
        "ls /tmp/a | xargs /bin/rm",
        "/bin/rm /tmp/a.txt notes.txt",
        "/bin/rm -rf /tmp/a",
        "rm -rf /tmp/a",
        "ssh server 'rm -rf /tmp/a'",
        "ssh server ls; find sub -delete",
        'ssh server "echo $(find sub -delete)"',
        "orb -m vm find /Users/example/notes -delete",
        "bash -c 'find sub -delete'",
        "find /tmp/a -delete; find sub -delete",
    ],
    "pass": [
        "find /tmp/a -delete",
        "find /private/tmp/a /tmp/b -name '*.log' -delete 2>/dev/null",
        "find /tmp/a -name x -delete > /dev/null 2>&1",
        "find /tmp/a \\( -name a -o -name b \\) -delete",
        "find $TMPDIR/a -delete",
        "find /tmp -maxdepth 1 -name 'x-*' -delete",
        "find /private/tmp/ -maxdepth 1 \\( -name a -o -name b \\) -delete",
        "for S in 1 2; do find /tmp/run/slot$S -type d -empty -delete; done",
        "/bin/rm /tmp/iso/my-${WHERE}.txt",
        'for d in /tmp/a /tmp/b/*; do find "$d" -delete; done',
        "find . -path '*image/__pycache__*' -name 'child*' -delete",
        "find sub -name '*.pyc' -path '*h3*' -delete",
        "/bin/rm sub/a.pyc",
        "D=/tmp/a; find $D -delete",
        'D=$(mktemp -d); touch "$D/x"; find "$D" -delete',
        "D=$(mktemp -d /tmp/work.XXXX) && find ${D}/x -delete",
        "W=/tmp/a; D=$W/b; find $D -delete",
        "cd /tmp/a && find . -delete",
        "cd /tmp && cd a && find . -delete",
        "(cd /tmp/a && find . -delete)",
        "cd /tmp\nls\nfind x -delete",
        "find . -name '*.pyc' -delete",
        "find . -path '*/__pycache__/*' -delete",
        "find sub/__pycache__ -delete",
        "find /tmp/a -exec /bin/rm {} +",
        "/bin/rm -f /tmp/a.txt 2>/dev/null",
        "F=$(mktemp); trap '/bin/rm -f \"$F\"' EXIT",
        "ssh server 'find ~/notes -delete'",
        "ssh server /bin/rm notes.txt",
        "ssh server bash -s <<'EOF'\nfind ~/notes -delete\nEOF",
        "docker exec web bash -c 'cd /app && find . -delete'",
        "./with-lock.sh orb run -m vm bash -lc 'find $W -delete'",
        "python3 bash-guard.py <<'EOF'\nrm -rf is only text here\nEOF",
    ],
    "ask": ["ssh server 'find notes -delete; git clean -fd'"],
}
# TEMP is a folder in /tmp. It holds "real", "link" (a link to a folder outside temp),
# "linked-git" (its .git is such a link) and "worktree" (its branches live outside temp).
PUSH_CASES = {
    "pass": [
        "git push -f TEMP/real main",
        "git push TEMP/real +main",
        "git push --force -- TEMP/real main 2>&1 | tail -1",
        "git -C TEMP/real push -q -f TEMP/new.git abc:refs/heads/main",
        "D=TEMP/real; git push -f $D/x.git main",
        "D=$(mktemp -d); git init -q --bare $D; git push -f $D main",
        "git push -f /private/tmp/no-such-folder main",
        "for d in TEMP/real; do git push -f $d main; done",
        "for b in one two; do git push -f TEMP/real $b; done",
    ],
    "deny": [
        "git push -f origin main",
        "git push -f origin TEMP/real",
        "git push -f",
        "cd TEMP && git push -f real main",
        "git push -f ./tmp/real main",
        "git push -f https://example.com/tmp/real.git main",
        "git push -f file:///tmp/real main",
        "git push -f example.com:/tmp/real main",
        "git push -f /tmp main",
        "git push -f ~/notes main",
        "git push -f /tmp/../Users/example/notes main",
        "git push -f TEMP/link/../real main",
        "git push -f TEMP/link main",
        "git push -f TEMP/link/notes main",
        "git push -f TEMP/linked-git main",
        "git push -f TEMP/worktree main",
        "git push -f TEMP/* main",
        "git push -f $WHERE main",
        "git push -f TEMP/$WHERE main",
        "git push -f $TMPDIR/real main",
        "git push -f -o TEMP/real origin main",
        "git push -fo TEMP/real origin main",
        "git push -f --push-option TEMP/real origin main",
        "git push -f --repo TEMP/real",
        "ssh server 'git push -f TEMP/real main'",
        "docker exec web git push -f TEMP/real main",
        "git push -f TEMP/real main && git push -f origin main",
        "for d in TEMP/real TEMP/worktree; do git push -f $d main; done",
        "for d in TEMP/real TEMP/link; do D=$d/x; git push -f $D main; done",
        "for d in TEMP/real TEMP/link; do bash -c \"git push -f $d main\"; done",
        "for d in TEMP/real TEMP/link; do echo $(git push -f $d main); done",
    ],
}
# Codex runs the command after an "ask", and it does not load a trash alias for rm.
CODEX_CASES = {
    "deny": [
        "git push --force",
        "git clean -fd",
        "rm notes.txt",
        "rm -f notes.txt",
        "ls | xargs rm",
        "sudo rm notes.txt",
        "docker exec web rm /Users/example/notes.txt",
        "/bin/rm notes.txt",
        "rm -rf build",
        "git commit --no-verify -m x",
    ],
    "pass": [
        "rm /tmp/a.txt",
        "rm -f sub/__pycache__/a.pyc",
        "ssh server rm notes.txt",
        "docker exec web rm /app/notes.txt",
        "git rm notes.txt",
        "trash notes.txt",
        "git push --force-with-lease",
        "echo rm notes.txt",
    ],
}
CLEAN, NAMED, UNKNOWN = "pass", "ask, names notes.txt", "ask"
# In a folder that holds the repositories clean/ and dirty/ (notes.txt has a change).
RESET_CASES = {
    "cd clean && git reset --hard": CLEAN,
    "git -C clean reset -q --hard HEAD": CLEAN,
    "cd clean\ngit fetch; git reset --hard origin/main 2>&1 | tail -1": CLEAN,
    "cd clean && if true; then git reset --hard; fi": CLEAN,
    "cd dirty && git reset --hard": NAMED,
    "git -C dirty reset --hard": NAMED,
    "git -C clean reset --hard && git -C dirty reset --hard": NAMED,
    "cd clean && cd ../dirty && git reset --hard": NAMED,
    "cd clean && git reset --hard && git push --force": "deny",
    "cd clean && git reset --hard && git clean -fd": UNKNOWN,
    "cd clean && git stash pop && git reset --hard": UNKNOWN,
    "cd $WHERE && git reset --hard": UNKNOWN,
    "cd missing && git reset --hard": UNKNOWN,
    "git reset --hard": UNKNOWN,
    "(cd clean && ls); git reset --hard": UNKNOWN,
    "for d in clean dirty; do git -C $d reset --hard; done": UNKNOWN,
    "ssh server 'cd clean && git reset --hard'": UNKNOWN,
    "docker exec web git reset --hard": UNKNOWN,
    "cd clean && bash -c 'cd ../dirty && git reset --hard'": UNKNOWN,
    "cd clean && GIT_DIR=../dirty/.git git reset --hard": UNKNOWN,
    "cd clean && git --git-dir=../dirty/.git reset --hard": UNKNOWN,
    "cd clean && echo $(git -C ../dirty reset --hard)": UNKNOWN,
}


def make_repository(folder):
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    folder.mkdir()
    (folder / "notes.txt").write_text("saved\n")
    for arguments in (["init", "-q"], ["add", "."], [*identity, "commit", "-qm", "start"]):
        subprocess.run(["git", *arguments], cwd=folder, check=True)


def answer_of(command, switch="", cwd=None, codex=False):
    """The decision and its reason."""
    payload = {"cwd": cwd, "permission_mode": "default", "tool_name": "Bash", "tool_input": {"command": command}}
    environment = {**os.environ, "BASH_GUARD": switch}
    environment.pop("PLUGIN_ROOT", None)
    if codex:
        environment["PLUGIN_ROOT"] = str(GUARD.parent.parent)
    result = subprocess.run(
        [GUARD], input=json.dumps(payload), env=environment, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        return f"error {result.stderr.strip()[-200:]}", ""
    if not result.stdout.strip():
        return "pass", ""
    output = json.loads(result.stdout)["hookSpecificOutput"]
    return output["permissionDecision"], output["permissionDecisionReason"]


class BashGuardTest(unittest.TestCase):
    def check(self, command, expected, **options):
        with self.subTest(command=command, **options):
            self.assertEqual(answer_of(command, **options)[0], expected)

    def test_rules(self):
        for expected, commands in CASES.items():
            for command in commands:
                self.check(command, expected)

    def test_switch_for_one_session(self):
        for switch, expectations in SWITCH_CASES.items():
            for command, expected in expectations.items():
                self.check(command, expected, switch=switch)

    def test_deletes_depend_on_the_folder(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as folder:
            Path(folder, "sub").mkdir()
            for expected, commands in DELETE_CASES.items():
                for command in commands:
                    self.check(command, expected, cwd=folder)

    def test_force_push_passes_only_into_a_temp_folder(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as home, tempfile.TemporaryDirectory(dir="/tmp") as temp:
            make_repository(Path(home, "notes"))
            Path(temp, "real").mkdir()
            Path(temp, "link").symlink_to(home)
            Path(temp, "linked-git").mkdir()
            Path(temp, "linked-git", ".git").symlink_to(Path(home, "notes", ".git"))
            add_worktree = ["git", "worktree", "add", "-q", "--detach", f"{temp}/worktree"]
            subprocess.run(add_worktree, cwd=Path(home, "notes"), check=True)
            for expected, commands in PUSH_CASES.items():
                for command in commands:
                    self.check(command.replace("TEMP", temp), expected, cwd=home)
                    self.check(command.replace("TEMP", temp), expected, cwd=home, codex=True)

    def test_codex_never_gets_a_question(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as folder:
            Path(folder, "sub").mkdir()
            for expected, commands in CODEX_CASES.items():
                for command in commands:
                    self.check(command, expected, cwd=folder, codex=True)
                    self.check(command, expected, cwd=folder, codex=True, switch="ask")
                    self.check(command, "pass", cwd=folder, codex=True, switch="off")

    def test_codex_says_what_to_do_instead(self):
        self.assertIn("Ask the user to run it.", answer_of("git clean -fd", codex=True)[1])
        self.assertIn("`--force-with-lease`", answer_of("git push --force", codex=True)[1])
        for command in ("rm notes.txt", "rm -rf build", "find . -delete"):
            reason = answer_of(command, codex=True)[1]
            self.assertIn("`trash`", reason)
            self.assertNotIn("plain rm", reason)

    def test_codex_refuses_a_reset_only_when_it_loses_changes(self):
        with tempfile.TemporaryDirectory() as root:
            make_repository(Path(root, "clean"))
            make_repository(Path(root, "dirty"))
            Path(root, "dirty", "notes.txt").write_text("unsaved")
            self.check("cd clean && git reset --hard", "pass", cwd=root, codex=True)
            decision, reason = answer_of("cd dirty && git reset --hard", cwd=root, codex=True)
            self.assertEqual(decision, "deny")
            self.assertTrue(reason.endswith("1 file: notes.txt. Ask the user to run it."), reason)

    def test_reset_asks_only_when_it_loses_changes(self):
        with tempfile.TemporaryDirectory() as root:
            make_repository(Path(root, "clean"))
            make_repository(Path(root, "dirty"))
            Path(root, "clean", "untracked.txt").write_text("not touched by a reset")
            Path(root, "dirty", "notes.txt").write_text("unsaved")
            for command, expected in RESET_CASES.items():
                with self.subTest(command=command):
                    decision, reason = answer_of(command, cwd=root)
                    self.assertEqual(NAMED if "1 file: notes.txt" in reason else decision, expected)


if __name__ == "__main__":
    unittest.main()
