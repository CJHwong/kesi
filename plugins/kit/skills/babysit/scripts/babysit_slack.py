#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""
Collect the Slack conversations that may wait on one user, as JSON on stdout.

The script does the deterministic work: three searches, the thread reads, the
grouping into conversations, and the check for a reaction. It makes no
judgment about what a message means. The reader of the JSON does that.

Read-only. It calls only `slacker.sh search` and `slacker.sh read-message`.
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

RECENT_DAYS = 3
DEEP_DAYS = 14
PAGE_SIZE = 100
SLACKER_TIMEOUT_SECONDS = 120
# Slack rate-limits thread reads. Four at a time stayed clean in real runs.
READ_WORKERS = 4
RATE_LIMIT_PAUSE_SECONDS = 20
# A bot conversation can hold hundreds of open messages. The reader needs the
# count and the newest few, not the full history. A recent message stays whole
# up to a size no real message reached: a judgment on clipped text is a guess.
OPEN_MESSAGES_SHOWN = 5
TEXT_LIMIT = 4000
NAMES_ME_TEXT_LIMIT = 4000
# A deep run finds hundreds of older conversations. Each one gets its newest
# open message only, so the whole report stays readable in one pass.
OLDER_TEXT_LIMIT = 400
OLDER_NAMES_ME_TEXT_LIMIT = 1500

# slacker.sh is not on PATH for every runtime. Take an explicit $SLACKER_SH,
# then a slacker-sh skill beside this one at the skills root, then PATH.
SIBLING_SLACKER_SH = Path(__file__).resolve().parents[2] / "slacker-sh" / "slacker.sh"
SLACKER_SH = os.environ.get("SLACKER_SH") or (str(SIBLING_SLACKER_SH) if SIBLING_SLACKER_SH.exists() else shutil.which("slacker.sh") or "slacker.sh")

THREAD_TS = re.compile(r"[?&]thread_ts=([\d.]+)")


class SlackerError(Exception):
    def __init__(self, step, detail, exit_code):
        super().__init__(detail)
        self.step, self.detail, self.exit_code = step, detail, exit_code


@dataclass
class Message:
    channel: str
    author: str
    time: str
    ts: float
    ts_raw: str
    permalink: str
    text: str


@dataclass
class SearchPage:
    total: int
    pages: int
    messages: list


@dataclass
class Reply:
    author: str
    time: str
    ts: float
    text: str
    bot: bool
    reacted_by: set


@dataclass
class Settled:
    status: str
    open_messages: list
    names_me: list
    my_last: Reply | None
    latest_other: Reply | None = None


@dataclass
class Plan:
    reads: dict = field(default_factory=dict)
    count_only: dict = field(default_factory=dict)
    senders: dict = field(default_factory=dict)
    latest_incoming: dict = field(default_factory=dict)


def parse_search(xml_text):
    root = ET.fromstring(xml_text)
    messages = [
        Message(
            channel=match.get("channel", ""),
            author=match.get("author", ""),
            time=match.get("time", ""),
            ts=float(match.get("ts", "0")),
            ts_raw=match.get("ts", "0"),
            permalink=html.unescape(match.get("permalink", "")),
            text=(match.text or "").strip(),
        )
        for match in root.findall("match")
    ]
    return SearchPage(total=int(root.get("total", "0")), pages=int(root.get("pages", "1")), messages=messages)


def is_direct(channel):
    return channel.startswith(("dm:", "mpdm"))


def mark_group_directs(messages, direct_channels):
    """Give a renamed group direct message the `mpdm:` prefix.

    Slack lets people rename a group direct message, and the new name looks
    like a channel. The `to:` search returns direct conversations only, so
    every channel it returns is one.
    """
    for message in messages:
        if message.channel in direct_channels and not is_direct(message.channel):
            message.channel = f"mpdm:{message.channel}"


def conversation_key(message):
    """A thread is one conversation. Unthreaded direct messages share one.

    A top-level channel message is the root of its own thread, so a reply to it
    lands on the same key.
    """
    thread = THREAD_TS.search(message.permalink)
    if thread:
        return (message.channel, thread.group(1))
    if is_direct(message.channel):
        return (message.channel, "-")
    return (message.channel, message.ts_raw)


def reacted_by(element):
    names = set()
    for reaction in element.findall("reactions/reaction"):
        names.update(name.strip() for name in reaction.get("by", "").split(",") if name.strip())
    return names


def rendered_text(element):
    """Join the message text with what an app put in blocks and files.

    An app such as a ticket feed writes the assignee into a context block, and
    a forwarded mail is a file with no text at all. Buttons carry no content.
    """
    lines = [(element.findtext("text") or "").strip()]
    for block in element.findall("blocks/*"):
        block_text = (block.get("text") or "").strip()
        if block_text and block_text not in lines[0]:
            lines.append(block_text)
    lines.extend(f"[file] {file.get('name', '')}" for file in element.findall("files/file"))
    return "\n".join(line for line in lines if line)


def reply_from(element):
    return Reply(
        author=element.get("author", ""),
        time=element.get("time", ""),
        ts=float(element.get("ts", "0")),
        text=rendered_text(element),
        bot=element.get("bot") == "true",
        reacted_by=reacted_by(element),
    )


def parse_thread(xml_text):
    """Return every message of the thread that `read-message` printed.

    The output opens with the linked message, and the nested <thread> element
    holds the replies. When the linked message is a reply, <thread> repeats it
    and also holds the root. When the linked message is the root, <thread>
    leaves it out. Each message carries its own reactions.
    """
    root = ET.fromstring(xml_text)
    linked = reply_from(root)
    thread = root.find("thread")
    replies = [reply_from(element) for element in thread.findall("reply")] if thread is not None else []
    repeated = [reply for reply in replies if reply.ts == linked.ts]
    for reply in repeated:
        reply.reacted_by |= linked.reacted_by
    if not repeated:
        replies.append(linked)
    return sorted(replies, key=lambda reply: reply.ts)


def settle(replies, me):
    """Decide who spoke last. A reaction from me on a message answers it."""
    mine = [reply for reply in replies if reply.author == me]
    my_last = mine[-1] if mine else None
    my_last_ts = my_last.ts if my_last else 0.0
    after_mine = [reply for reply in replies if reply.ts > my_last_ts and reply.author != me]
    open_messages = [reply for reply in after_mine if me not in reply.reacted_by]
    names_me = [reply for reply in replies if me and reply.author != me and f"@{me}" in reply.text]
    if not after_mine:
        status = "i_spoke_last"
    elif not open_messages:
        status = "answered_by_reaction"
    else:
        status = "candidate"
    others = [reply for reply in replies if reply.author != me]
    return Settled(status=status, open_messages=open_messages, names_me=names_me, my_last=my_last, latest_other=others[-1] if others else None)


def is_feed_thread(channel, replies, me):
    """A channel thread I never wrote in, where only a bot names me, is a feed.

    An agent account often starts such a thread and a bot tags me in a reply,
    so the author of the first message does not identify a feed.
    """
    if is_direct(channel) or any(reply.author == me for reply in replies):
        return False
    return not any(f"@{me}" in reply.text for reply in replies if not reply.bot)


def plan_reads(incoming, mine, count_only, recent_cutoff):
    """Choose which conversations need a thread read, and through which link."""
    plan = Plan()
    for message in incoming:
        if message.channel in count_only:
            per_author = plan.count_only.setdefault(message.channel, {})
            per_author[message.author] = per_author.get(message.author, 0) + 1
            continue
        plan.senders[message.author] = plan.senders.get(message.author, 0) + 1
        key = conversation_key(message)
        if key not in plan.latest_incoming or message.ts > plan.latest_incoming[key].ts:
            plan.latest_incoming[key] = message

    my_latest = {}
    for message in mine:
        if message.channel in count_only:
            continue
        key = conversation_key(message)
        if key not in my_latest or message.ts > my_latest[key].ts:
            my_latest[key] = message

    for key, message in plan.latest_incoming.items():
        if key not in my_latest or message.ts > my_latest[key].ts:
            plan.reads[key] = message.permalink
    for key, message in my_latest.items():
        # A reply in a channel thread I posted in often carries no mention, so
        # no search returns it. Only a thread read finds it.
        if key not in plan.reads and not is_direct(message.channel) and message.ts >= recent_cutoff:
            plan.reads[key] = message.permalink
    return plan


def run_slacker(step, arguments):
    try:
        done = subprocess.run([SLACKER_SH, *arguments], check=False, capture_output=True, text=True, timeout=SLACKER_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SlackerError(step, f"{type(error).__name__}: {error}", -1) from error
    if done.returncode != 0:
        raise SlackerError(step, (done.stderr or done.stdout).strip()[:2000], done.returncode)
    return done.stdout


def first_day(days, now):
    """Local midnight of the first of `days` calendar days that end today."""
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=days - 1)


def search_all(query, since):
    messages, total, page_number, pages = [], 0, 1, 1
    while page_number <= pages:
        output = run_slacker(f"search {query}", ["search", query, "--since", since, "--limit", str(PAGE_SIZE), "--page", str(page_number)])
        try:
            page = parse_search(output)
        except ET.ParseError as error:
            raise SlackerError(f"search {query}", f"unreadable XML on page {page_number}: {error}", 0) from error
        messages.extend(page.messages)
        total, pages, page_number = page.total, page.pages, page_number + 1
    return messages, total


def read_thread(permalink):
    try:
        return parse_thread(read_with_one_retry(permalink)), None
    except SlackerError as error:
        return None, f"exit {error.exit_code}: {error.detail}"
    except ET.ParseError as error:
        return None, f"unreadable XML: {error}"


def read_with_one_retry(permalink):
    """slacker.sh retries a rate limit itself. A deep run can still outlast it."""
    try:
        return run_slacker("read-message", ["read-message", permalink])
    except SlackerError as error:
        if "ratelimited" not in error.detail:
            raise
    time.sleep(RATE_LIMIT_PAUSE_SECONDS)
    return run_slacker("read-message", ["read-message", permalink])


def blank_messages(incoming, count_only, recent_cutoff):
    """Search returns no text for an app message built from blocks."""
    return [message for message in incoming if not message.text and message.ts >= recent_cutoff and message.channel not in count_only]


def fill_blank_texts(messages):
    """Read each blank message alone and take its text. Return the failures."""

    def read_one(message):
        try:
            return rendered_text(ET.fromstring(run_slacker("read-message", ["read-message", message.permalink, "--no-thread"])))
        except (SlackerError, ET.ParseError):
            return None

    with ThreadPoolExecutor(max_workers=READ_WORKERS) as pool:
        texts = list(pool.map(read_one, messages))
    for message, text in zip(messages, texts):
        message.text = text or ""
    return sum(1 for text in texts if text is None)


def replies_from_search(key, incoming, mine):
    in_conversation = [message for message in incoming + mine if conversation_key(message) == key]
    unique = {message.ts_raw: message for message in in_conversation}
    return sorted(
        (Reply(message.author, message.time, message.ts, message.text, False, set()) for message in unique.values()),
        key=lambda reply: reply.ts,
    )


def assemble(key, thread_replies, incoming, mine):
    """Join what the searches saw with what the thread read saw.

    An unthreaded direct message has no thread to read: the read returns one
    message. So the searches supply the messages and the read supplies the
    reactions.
    """
    from_search = replies_from_search(key, incoming, mine)
    if thread_replies is None:
        return from_search
    if key[1] != "-":
        return thread_replies if len(thread_replies) >= len(from_search) else from_search
    reactions = {reply.ts: reply.reacted_by for reply in thread_replies}
    for reply in from_search:
        reply.reacted_by |= reactions.get(reply.ts, set())
    return from_search


def clip(text, limit):
    return text if len(text) <= limit else text[:limit] + " [clipped]"


def reply_json(reply, limit=TEXT_LIMIT):
    return {"author": reply.author, "time": reply.time, "bot": reply.bot, "text": clip(reply.text, limit)}


def window_of(settled, recent_cutoff):
    newest = settled.open_messages[-1] if settled.open_messages else settled.my_last
    return "recent" if newest is None or newest.ts >= recent_cutoff else "older"


def conversation_json(key, permalink, settled, read_error, window):
    newest = settled.open_messages[-1] if settled.open_messages else settled.my_last
    older = window == "older"
    shown = settled.open_messages[-1:] if older else settled.open_messages[-OPEN_MESSAGES_SHOWN:]
    named = settled.names_me[-1:] if older else settled.names_me
    return {
        "channel": key[0],
        "kind": "direct" if is_direct(key[0]) else "channel",
        "permalink": permalink,
        "status": "unread" if read_error else settled.status,
        "window": window,
        "newest_ts": newest.ts if newest else 0.0,
        "open_count": len(settled.open_messages),
        "open_messages_newest": [reply_json(reply, OLDER_TEXT_LIMIT if older else TEXT_LIMIT) for reply in shown],
        "my_last_message": reply_json(settled.my_last) if settled.my_last else None,
        "messages_that_name_me": [reply_json(reply, OLDER_NAMES_ME_TEXT_LIMIT if older else NAMES_ME_TEXT_LIMIT) for reply in named] if settled.status == "candidate" else [],
        "latest_from_others": reply_json(settled.latest_other) if settled.latest_other else None,
        "read_error": read_error,
    }


def collect(user_id, handle, days, count_only):
    # Search and window share one boundary: N calendar days are today and the N-1 before it.
    now = dt.datetime.now().astimezone()
    recent_cutoff = first_day(RECENT_DAYS, now).timestamp()
    since = first_day(days, now).date().isoformat()
    queries = {"direct": f"to:@{handle}", "mention": f"<@{user_id}>", "mine": f"from:@{handle}"}
    found = {name: search_all(query, since) for name, query in queries.items()}
    mine = found["mine"][0]
    me = mine[0].author if mine else ""
    direct_channels = {message.channel for message in found["direct"][0]}
    for messages, _ in found.values():
        mark_group_directs(messages, direct_channels)
    merged = {message.permalink: message for message in found["direct"][0] + found["mention"][0] if message.author != me}
    incoming = list(merged.values())

    blank = blank_messages(incoming, count_only, recent_cutoff)
    blank_read_errors = fill_blank_texts(blank)
    plan = plan_reads(incoming, mine, count_only, recent_cutoff)
    keys = list(plan.reads)
    with ThreadPoolExecutor(max_workers=READ_WORKERS) as pool:
        results = list(pool.map(read_thread, (plan.reads[key] for key in keys)))

    conversations, older_feeds = [], {}
    for key, (thread_replies, read_error) in zip(keys, results):
        replies = assemble(key, thread_replies, incoming, mine)
        settled = settle(replies, me)
        window = window_of(settled, recent_cutoff)
        # An old feed thread is noise at this distance. A recent one stays,
        # because an agent can ask for a decision inside it.
        if window == "older" and is_feed_thread(key[0], replies, me):
            older_feeds[key[0]] = older_feeds.get(key[0], 0) + 1
            continue
        conversations.append(conversation_json(key, plan.reads[key], settled, read_error, window))
    order = {"candidate": 0, "unread": 1, "answered_by_reaction": 2, "i_spoke_last": 3}
    conversations.sort(key=lambda item: (order[item["status"]], -item["newest_ts"]))

    return {
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "me": me,
        "window_days": days,
        "recent_starts_at": dt.datetime.fromtimestamp(recent_cutoff).astimezone().isoformat(timespec="seconds"),
        "search_totals": {name: total for name, (_, total) in found.items()},
        "thread_reads": len(keys),
        "thread_read_errors": sum(1 for _, read_error in results if read_error),
        "blank_message_reads": len(blank),
        "blank_message_read_errors": blank_read_errors,
        "senders": dict(sorted(plan.senders.items(), key=lambda item: -item[1])),
        "count_only_channels": plan.count_only,
        "older_feed_threads": older_feeds,
        "conversations": conversations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user-id", required=True, help="Slack user ID, for the channel mention search")
    parser.add_argument("--handle", required=True, help="Slack handle without the @, for the to: and from: searches")
    parser.add_argument("--deep", action="store_true", help=f"look back {DEEP_DAYS} days instead of {RECENT_DAYS}")
    parser.add_argument("--count-only", action="append", default=[], metavar="CHANNEL", help="count messages in this channel and read none of its threads; repeatable")
    arguments = parser.parse_args()
    try:
        report = collect(arguments.user_id, arguments.handle, DEEP_DAYS if arguments.deep else RECENT_DAYS, set(arguments.count_only))
    except SlackerError as error:
        print(f'<error step="{html.escape(error.step, quote=True)}" exit="{error.exit_code}">{html.escape(error.detail)}</error>', file=sys.stderr)
        return 1
    json.dump(report, sys.stdout, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
