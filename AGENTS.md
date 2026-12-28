# AGENTS.md

Rules for Claude Code, Codex, and any other agent that works in this repository.
`README.md` says what kesi holds. This file says what to watch for when you change it.

## This repository is public

- Every commit runs `scripts/check_private.py` through the `prek` hook. Never bypass it.
- The hook refuses home-folder paths, tailcat addresses and keys, Slack channel IDs,
  tokens, and the words in `~/.config/kesi/private-words`. It cannot catch every
  private name, so check each new line yourself.
- Write `~` or `$HOME`, never an absolute home path.
- Machine settings, work settings, and work skills stay in local files outside this repo.
  Each config here loads a local file for them: `~/.zshrc.local`,
  `~/.tmux.local.conf`, `~/.gitconfig.local`.
- Do not commit or push until the owner reviews the change.

### Public check before every commit and push

The hook only catches patterns. Before each commit, and again before each push,
read the staged diff (`git diff --cached`) and the commits to push
(`git log -p origin/main..HEAD`). Check every added line against this list:

1. **People.** No real names of coworkers, neighbours, family or friends. Fixtures
   and examples use made-up names.
2. **Work.** No employer, customer, internal tool, internal repo, ticket key or
   internal URL.
3. **Places and machines.** No host names, addresses or details that locate the
   owner, a home or a building.
4. **Real data.** No real transcripts, messages, emails, salaries, prices or account
   data in skills, evals, fixtures or records. Replace them with made-up values.
5. **Third-party content.** Copied text or code needs a license that allows it, with
   its notice and source. If the copy is unchanged, link to the original instead.
6. **Risky defaults.** A shared config must not turn off safety checks, such as
   `bypassPermissions` or a skipped warning prompt.

If a line fails, fix it before the commit. If the bad content is already in a commit,
fix it in that commit too. Ask the owner before you rewrite pushed history. If the
check needs a judgment you cannot make, stop and ask.

Report the result of this check with each commit and each push: what you checked, and
what you changed.

## Config packages are live

`zsh/`, `tmux/`, `git/`, `vim/`, `helix/`, `zed/`, `ghostty/`, `lazygit/`, `ssh/`, `snippets/*` and
`my-tools/*` are GNU Stow packages. Each file is linked into `~`, so an edit here
changes the running machine at once.

- `.stowrc` sets the target to `~` and turns off folding. Stow links files, never
  folders, so a tool that writes into `~/.config` cannot write into this repo.
- Never replace a link in `~` with a plain file. A script that rewrites a file in
  `~` must resolve the link and write the real file. A temp file renamed over the
  link breaks it.
- Every file must work on macOS and Linux unchanged. Put each tool behind a
  capability check, such as `command -v` or a directory test.
- An optional tool gets its own folder in `snippets/`, loaded from
  `~/.config/zsh/conf.d`. Do not add it to `zsh/.zshrc`.
- A new package needs a row in the README table and a place in the install lines.

## Plugins and skills

One layout serves both runtimes:

```
plugins/<plugin>/.claude-plugin/plugin.json
plugins/<plugin>/.codex-plugin/plugin.json
plugins/<plugin>/skills/<skill>/SKILL.md
```

- Group skills by type. Use decides the rest. A plugin is on when one of its
  skills was used in the last 30 days. A plugin that is on should not carry a
  skill idle for 90 days: move that skill to an off plugin of a close type. If
  no such plugin exists, leave it. Do not make a plugin for one idle skill.
  `scripts/skill_usage.py` reports both checks.
- Register a new plugin in `.claude-plugin/marketplace.json` and in
  `.agents/plugins/marketplace.json`.
- When a skill changes, raise the minor version (0.1.0 becomes 0.2.0) in both
  `plugin.json` files and in `.claude-plugin/marketplace.json`. An installed plugin is a copy in a cache
  folder named after its version, so without a new version the change does not
  reach installed copies.
- A skill names its own files as `<this-skill-directory>/...`. Never write the
  skill's installed path into a user file, such as a shell function. That path
  holds the version and breaks on the next update. Copy the file to a fixed
  place, such as `~/.local/bin`, and point at the copy.
- A skill must run under Claude Code and Codex. Do not depend on one runtime's
  tool names or settings.
- A linked skill inside a plugin is dropped when Claude Code copies the plugin
  into its cache. Keep the files real.
- Evals must not name local paths. Ship small inputs in `evals/files/` and refer
  to them relative to the skill folder. Private inputs stay outside the repo,
  behind a placeholder that `evals.json` explains.

## Mods

`claude-ollama/mods/<name>/` holds one Claude Code mod each, as part of the example
Claude Code setup. `claude-ollama/mods/README.md` lists them.

- Codex cannot run a mod, so a mod gets no `.codex-plugin` folder and no entry in
  `.agents/plugins/marketplace.json`. It does go in `.claude-plugin/marketplace.json`.
- When a mod changes, raise its version there and in its `plugin.json`, as for a skill.
- Claude Code writes `.claude-plugin/types/` into each mod folder. Git ignores it. Never
  add it: the files belong to Claude Code, and one lists the tools of your session.
- Saved choices are stored under the mod's name, so a new name loses them.
- `art.ts` in `maomao/hooks/` is generated. Change `maomao/art/`, then run `build.py`.

## Tests

Run the tests for the part you changed before you report it done:

```sh
python3 -m unittest discover -s claude-ollama/tests
python3 -m unittest discover -s codex/tests
python3 -m unittest discover -s plugins/media/skills/transcribe-recording/tests
python3 -m unittest discover -s plugins/agent-homes/skills/manage-claude-profile/scripts -p 'test_*.py'
python3 -m unittest discover -s plugins/agent-homes/skills/sync-codex-sessions/scripts -p 'test_*.py'
python3 -m unittest discover -s plugins/kit/skills/babysit/scripts -p 'test_*.py'
python3 -m unittest discover -s plugins/bash-guard/tests
/usr/bin/python3 -m unittest discover -s my-tools/mosh-tailcat/tests
/usr/bin/python3 -m unittest discover -s my-tools/ssh-route/tests
claude plugin test claude-ollama/mods/quick-messages
claude plugin test claude-ollama/mods/status-card
claude plugin test claude-ollama/mods/maomao
claude-ollama/mods/maomao/art/build.py --check
```

A passing test is not proof. Run the changed tool or skill for real once, and
say what that run showed.

## claude-ollama

- `claude-ollama/settings/settings.json` is the published snapshot. Change it
  with `claude-ollama/publish.sh`, which records what both sides agreed on.
  Install and publish compare against that record.
- Hooks, the status line command, `claudeMdExcludes`, the local marketplace
  entry, and secret-like environment variables never leave the machine. Do not
  add them to the snapshot.
