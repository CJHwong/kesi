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
  Press `a` for all, with every name. It leaves out scratch files and refused commands.
  `To Trash` means that `rm` is an alias for a trash command in your shell. The mod asks
  your shell once.
- **Left behind**: worktrees, branches, scratch folders and new folders outside the
  project that the session made. An entry goes away when the thing does.
- **Left behind earlier**: the same, from other sessions in this project. Press `f` to
  forget what you keep on purpose. The list is a file on your machine.

It is a log, not a guard. It misses what a script does inside, and it cannot know if
something can be undone.

## maomao

| Command | Result |
|---|---|
| `/maomao` | Pet the cat. On the left side of the prompt, a click does the same. |
| `/maomao poop` | Do one trick. `all` plays every trick. |
| `/maomao events` | Play every scene of the table below, each after its name. |
| `/maomao mouse` | Show what a background task looks like. |
| `/maomao coat black` | Change the coat. Without a name, wear the next one. |
| `/maomao left`, `right` | Choose the side of the prompt. |
| `/maomao quiet`, `talk` | Stop or start the reviews in the spinner. |
| `/maomao hide`, `show` | Send the cat away, or call it back. |

She follows the session:

| When | She |
|---|---|
| A session starts | walks in and greets you |
| You type | pricks up her ears |
| You send thanks, or blame | purrs, or turns her back |
| You say hello, good night, sorry, or that she is cute | greets you, yawns, forgives you, or agrees |
| Claude thinks, reads, edits, searches, tests, installs, removes or uses the web | does the same, in her way |
| Claude's reply ends with a question | holds up a paw until you answer: `your turn` |
| A background command runs | waits at a mouse hole and says how many run |
| It finishes, or fails | brings a mouse, or a hairball |
| Agents are out | sits with one to three kittens and says how many are out |
| A commit, push or merge | stamps it, launches a rocket, wears a crown |
| A command fails | jumps, once a minute at most |
| You stop a turn | freezes |
| A turn of two minutes or more ends | shows her trophy |
| A message goes to or comes from another session | carries a letter |
| The conversation was compacted or cleared | squeezes out of a jar |
| The context is 70% full | lies on her back with a full belly |
| A usage limit is 90% used | looks at an empty bowl |
| You look at another window or pane | holds still, and shows only news such as `your turn` |
| Nothing happens | naps and dreams, has coffee in the morning, watches the moon at night |
| Christmas, New Year, Lunar New Year, Halloween | dresses for it |

She reads all of this on your machine. She looks at the first words of a short message
for thanks, blame and the like, in English and Taiwan Chinese (`maomao/hooks/words.ts`), and
keeps nothing. While you type, she sees that you type, not what.
She holds still only where the terminal reports its focus. In tmux, that needs
`set -g focus-events on`. A task you stop is no news. She only knows the tasks that started after the mod was
loaded.

The cat needs a font with sextant blocks (Unicode 13). In a narrow terminal it
becomes a small text cat.

`maomao/art/` draws the cat and writes `maomao/hooks/art.ts`:

```sh
claude-ollama/mods/maomao/art/build.py --preview poses.png
```
