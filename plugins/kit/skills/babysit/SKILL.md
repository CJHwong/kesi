---
name: babysit
description: "Triage GitHub pull requests, Gmail, Slack DMs and mentions, and upcoming calendar events into what waits on you."
---

# Babysit

Triage GitHub, Gmail, Slack, and Calendar to surface what waits on you, what waits on others, and what is coming up.

## Configuration

Settings live in `~/.config/babysit/config.yaml`. Every key is optional.

| Key | Meaning |
|---|---|
| `slack_user_id`, `slack_handle` | Your Slack user ID and handle. Without them, skip Slack with a note. |
| `calendar_id` | Your calendar's ID, usually your email address. Without it, skip Calendar with a note. |
| `bot_accounts` | Logins that GitHub reports as people but that are machines, such as an AI reviewer account. Their reviews do not count as a review. |
| `first_pass` | A review bot that posts a first-pass review under one account. Keys: `account`, `name`, `verdict_heading` (such as `Suggested verdict:`), `level_label_prefix` (such as `team:L`), `no_level_labels`, `approve_ends_at_levels` (levels where the bot's approval is the end state). |

Tools: `gh` for GitHub, `gws` for Gmail and Calendar, [slacker.sh](https://github.com/CJHwong/slacker.sh) for Slack, and `uv` to run the scripts. The Slack script takes `$SLACKER_SH`, then `slacker.sh` on PATH.

## Execution

A request that asks for a deep run (`babysit deep`) adds the 14-day Slack pass. That pass costs about as much as the rest of the run together, so a normal run leaves it out.

1. Read the config. Start the Slack subagent first, because it takes longest. Give it the Slack section below, the Slack user ID and handle, and the kind of run.
2. While it works, run GitHub, Gmail and Calendar yourself, one command each. They need no judgment beyond reading the output.
3. Do NOT present results until the Slack subagent has returned.

All script paths are relative to this skill's directory, so change into it first.

### GitHub

> Run the collector. It runs the four searches, applies the placement rules, and prints one JSON object:
> ```bash
> uv run scripts/babysit_github.py
> ```
> On failure it prints one `<error step="..." exit="...">` element on stderr and exits 1. Report that error as it is.
>
> | Field | Meaning |
> |---|---|
> | `others` | Pull requests by others that involve me. `holder` is `me`, `author`, `nobody`, `other reviewers`, or the first-pass bot's name. |
> | `mine` | My pull requests that are not drafts. `holder` is `me` or `my reviewers`. |
> | `row`, `reason` | The rule that placed the item, and why. Report the reason; do not place an item again yourself. |
> | `delta` | `new` when the item was not in the last run, `changed` when its holder changed. |
> | `stale` | A commit after a review is more than a day old, so the second look is overdue. |
> | `level`, `ci`, `labels`, `requested`, `threads_open` | Facts to show on the item. |
> | `parked` | My drafts. |
> | `closed_since_last_run` | Items from the last run that are no longer open or no longer involve me. |
> | `mentions` | Open pull requests outside the sets above that mention me, from the last 3 days. |
> | `team_rotation` | Counts of team-requested pull requests from people and from bots. |
> | `counts` | `issueCount` against the rows read, per search. A mismatch means a cut-off page: say so. |
> | `first_run` | No earlier run exists, so every item is `new`. Say once that the next run shows changes. |

### Gmail

> GitHub notification mail repeats what the GitHub step already reports, so leave it out of the query:
> ```bash
> gws gmail +triage --max 50 --query 'is:unread -from:notifications@github.com' --format json
> ```
>
> Split the result. Mail written by a person: sender, subject, time, and whether it likely needs a response. Machine mail (system notices, alert feeds, vendor automation): a count per sender, and any subject that asks for attention. Report `resultSizeEstimate` next to the number you read, so the reader knows how much of the inbox the view covers.

### Slack (one subagent)

> No single Slack search returns everything that waits on me. `to:@<your-handle>` matches direct messages only, a channel mention needs a search by user ID, and a reply in a thread I posted in often carries no mention at all. The collector script covers all three and reads the threads. It also fixes how messages group into conversations, so two runs over the same data give the same candidate list.
>
> 1. Run the script from this skill's directory and save the JSON to a file:
>    ```bash
>    OUT="$(mktemp -d)/slack.json"
>    uv run scripts/babysit_slack.py --user-id <slack_user_id> --handle <slack_handle> --count-only <owned-channel> > "$OUT" && echo "$OUT"
>    ```
>    The path is relative, so change into this skill's directory first. Add `--deep` on a deep run. It looks back 14 days, reads a few hundred threads and takes about 5 minutes. `--count-only` names a channel that another session owns: the script counts its messages and reads none of its threads. On failure the script prints one `<error step="..." exit="...">` element on stderr and exits 1. Report that error as it is.
>
> 2. Read the JSON. Each entry in `conversations` is one thread, or the unthreaded messages of one direct message.
>    | Field | Meaning |
>    |---|---|
>    | `status` | `candidate`: someone wrote after my last message and I did not react. `answered_by_reaction`: my reaction answers the latest messages. `i_spoke_last`: nobody wrote after me. `unread`: the thread read failed, see `read_error`. |
>    | `window` | `recent` for the last 3 calendar days, `older` for a deep run's earlier days. |
>    | `open_count`, `open_messages_newest` | How many messages are open, and the newest 5. `bot: true` is known only for a message inside a thread. A direct message from an app shows `bot: false`, so tell automation by its sender and its wording. The text of an app message includes its block text, such as a ticket's assignee line, and a `[file]` line per attached file. |
>    | `messages_that_name_me` | Every message in the thread that mentions me, in full. A message to several people often splits the work by person here. |
>    | `my_last_message`, `latest_from_others` | Context for who said what last. |
>    | `senders`, `count_only_channels` | Message counts per author. |
>    | `older_feed_threads` | Deep run only. Old channel threads I never wrote in, where only a bot names me. Counted per channel, not listed. |
>    | `thread_read_errors`, `blank_message_read_errors` | Reads that failed, usually on a rate limit. Say how many, so a short list is not taken for a clean one. |
>
> 3. Judge every `candidate`. The script makes no judgment about meaning.
>    - Automation writes machine text: alerts, calendar notices, ticket feeds, meeting notes. Count it per sender and report nothing else, unless a message asks me to act.
>    - An AI agent writes prose under its own name and can ask me for a decision, an approval, a review or an admin action. Each of those waits on me, like an ask from a person. A status report that asks nothing does not. A thread where the agent applied one item and says another is still pending still waits on me: list the pending item.
>    - A closing word, a thanks, a share with no question, or a message addressed to someone else does not wait on me. Clear it and say why.
>    - A message from a person that holds no question still appears in the list. Mark it "no reply needed?" so I decide, and so the list stays the same from run to run.
>    - When `messages_that_name_me` splits work by person, report only my part, with its deadline.
>
>    For an `older` candidate, the ask may have been closed in person, on GitHub or in another channel. Report it as a candidate.
>
> 4. Return three lists, each item with who, what they ask of me, any deadline, channel or DM, time and permalink:
>    - Waits on me, from the `recent` window.
>    - Older and still open, from the `older` window. Deep run only.
>    - Waits on the other person: conversations where my last message asks something and no answer came. An `answered_by_reaction` conversation is closed, so list it under cleared.
>
>    Then list what you cleared with the reason, and give the automation counts per sender and the `count_only_channels` counts.

### Calendar

> The agenda helper reads every calendar the account can see, which includes coworkers' calendars. Bound it to mine:
> ```bash
> gws calendar +agenda --days 3 --calendar <calendar_id> --format json
> ```
>
> Keep: event name, start and end time, and whether it needs prep.

## Presentation

Render the result in the conversation. Open with one line that counts what needs me, and how many of those are new since the last run. Then use these sections in this order, and leave out any that is empty:

1. **Needs your review**: pull requests by others that I hold.
2. **Your pull requests**: the ones I hold.
3. **Messages**: Slack conversations and mail from people that wait on me. On a deep run, list the older Slack candidates under a line that says "Older, still open". On a normal run, close the section with one line that says a deep run looks back 14 days.
4. **Waiting on others**: grouped by who holds it (the author, my reviewers, a person in Slack, or the first-pass bot).
5. **Coming up**: calendar events of today and the next two days.

Write one bullet per item as a plain sentence: who, what, how long ago. Start the bullet with **New** when `delta` is `new` or `changed`. Link the title to its source. Put the CI state on a pull request. When a skill installed in this runtime fits the next step for an item, name it on its own line under the bullet. Choose it from what the item says. Most items need none.

Close with single lines for what needs no action: anything odd (such as a stale second look), what closed since the last run, parked drafts, the team rotation counts, automation counts, and machine mail counts.

## Rules

- Read-only. Do NOT take any action.
- Do NOT fabricate statuses. When the data cannot settle who holds an item, say so on the item.
- If a channel's tool is unavailable, skip it with a note.
