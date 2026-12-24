# bash-guard

A Claude Code hook that checks each shell command before Claude runs it.
It needs `bash` and `python3`.

```sh
claude plugin marketplace add CJHwong/kesi
claude plugin install bash-guard@kesi
```

## What it does

| Command | Answer |
|---|---|
| Recursive `rm`, in any spelling | Refused |
| `find -delete`, or `rm` called by its path (`/bin/rm`) | Refused, except in temp folders, for caches such as `__pycache__`, and on another machine or in a container |
| `git commit --no-verify`, `-n`, or a changed `core.hooksPath` | Refused |
| `git reset --hard` | Asks when it would drop uncommitted changes, and names the files |
| `git push --force`, `-f` or `+branch` | Asks. `--force-with-lease` passes. |
| `git clean -f` | Asks |

It reads the words the shell would run, so `grep 'rm -rf' notes.md` passes. It also
looks inside `bash -c`, `ssh`, `docker exec`, `xargs` and `$(...)`. When it is not
sure which folder a command works in, it refuses or asks.

Plain `rm` always passes. Alias it to a trash command, such as `alias rm=trash`, and
Claude can still delete files and folders, and you can get them back.

A session without a screen (`claude -p`) cannot answer, so there a question is a refusal.

## Change it for one session

```sh
BASH_GUARD=ask claude   # a refusal becomes a question
BASH_GUARD=off claude   # no checks
```

The guard reads the value when the session starts. Claude cannot change it by typing
it inside a command.

## What it does not do

It stops accidents, not an attacker. It does not see:

- commands inside a script file
- a script piped into a shell, such as `echo "..." | ssh host`
- `sudo rm file`, `xargs rm` or `\rm file`, which skip an `rm` alias
- commits that `git reset --hard HEAD~3` takes off a branch. `git reflog` still has them.

## Speed

A command without `rm`, `git` or `find` in it takes about 4 ms. The others start
Python and take about 40 ms. `git reset --hard` also runs `git status`.

## Test

```sh
python3 -m unittest discover -s plugins/bash-guard/tests
```
