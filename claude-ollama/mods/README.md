# Mods

Small additions to the Claude Code interface. Claude Code only: Codex has no mods.

| Mod | Command | What it does |
|---|---|---|
| `quick-messages` | `/quick` | Saved short messages above the prompt, sent with one key. |
| `status-card` | `/card` | A side panel: the goal, what is done, open or waiting for you, and what was sent, deleted or left behind. |
| `maomao` | `/maomao` | A cat beside the prompt. It reacts to tests, does tricks and reviews your work, unasked. |

## Install

From the kesi marketplace:

```sh
claude plugin marketplace add CJHwong/kesi
claude plugin install maomao@kesi
```

The Ollama profile in `claude-ollama/` installs all three.

To work on a mod, load its folder in one session:

```sh
claude --plugin-dir claude-ollama/mods/maomao
```

To load the folders in every session, name their folders in `~/.claude/settings.json`,
separated by colons:

```json
{ "env": { "CLAUDE_CODE_PLUGIN_DIRS": "~/kesi/claude-ollama/mods/quick-messages:~/kesi/claude-ollama/mods/maomao" } }
```

## status-card

The card changes only when you ask. Open it with `/card`, then click `refresh`, or
click the card and press `r`. Each refresh sends the new messages of the session to
Claude Haiku, and uses tokens. Nothing goes anywhere else.

The lower half needs no refresh and no tokens. The mod reads it from the commands:

- **Sent and deleted**: pushes, merges, messages, deploys and deletions, the newest five.
  Press `a` for all. It leaves out scratch files.
- **Left behind**: worktrees, branches, scratch folders and new folders outside the
  project. An entry goes away when the thing does.

It is a log, not a guard. It misses what a script does inside, and it cannot know if
something can be undone.

## maomao

| Command | Result |
|---|---|
| `/maomao` | Pet the cat. |
| `/maomao poop` | Do one trick. `all` plays every trick. |
| `/maomao coat black` | Change the coat. Without a name, wear the next one. |
| `/maomao left`, `right` | Choose the side of the prompt. |
| `/maomao quiet`, `talk` | Stop or start the reviews in the spinner. |
| `/maomao hide`, `show` | Send the cat away, or call it back. |

The cat needs a font with sextant blocks (Unicode 13). In a narrow terminal it
becomes a small text cat.

`maomao/art/` draws the cat and writes `maomao/hooks/art.ts`:

```sh
claude-ollama/mods/maomao/art/build.py --preview poses.png
```
