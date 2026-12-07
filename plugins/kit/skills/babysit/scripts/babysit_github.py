# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Collect the open pull requests that involve me and place each with its holder.

Usage: babysit_github.py [--config PATH] [--state PATH]

Read-only on GitHub. It calls only `gh api`. The placement tables live here, not
in the prompt, so two runs over the same data give the same answer. Prints one
JSON object. On failure it prints one <error step="..." exit="..."> element on
stderr and exits 1.

The state file keeps the holder of each pull request from the last run, so the
report can mark what is new and what closed since then.
"""
import argparse
import dataclasses
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

SEARCH_FIELDS = (
    "number title url isDraft createdAt reviewDecision author{__typename login} repository{nameWithOwner} "
    "labels(first:20){nodes{name}} "
    "reviewRequests(first:20){nodes{requestedReviewer{__typename ... on User{login} ... on Team{slug} ... on Bot{login}}}} "
    "reviews(last:100){nodes{author{__typename login} state submittedAt body}} "
    "reviewThreads(first:100){nodes{isResolved comments(first:1){nodes{author{__typename login}}}}} "
    "commits(last:1){nodes{commit{committedDate statusCheckRollup{state}}}}"
)
QUERY = ("query($q:String!,$endCursor:String){search(query:$q,type:ISSUE,first:100,after:$endCursor)"
         "{issueCount pageInfo{hasNextPage endCursor} nodes{... on PullRequest{" + SEARCH_FIELDS + "}}}}")
OPEN = "is:pr is:open archived:false"
STALE_AFTER = dt.timedelta(days=1)
MENTION_DAYS = 3
RED_CI = {"FAILURE", "ERROR"}


class GhError(Exception):
    def __init__(self, step, exit_code, detail):
        super().__init__(detail)
        self.step, self.exit_code, self.detail = step, exit_code, detail


@dataclasses.dataclass
class Item:
    key: str
    holder: str
    row: str
    reason: str
    delta: str | None = None
    stale: bool = False
    level: int | None = None
    since: str | None = None
    facts: dict = dataclasses.field(default_factory=dict)


def parse_time(stamp):
    return dt.datetime.fromisoformat(stamp) if stamp else None


def run_gh(step, arguments):
    done = subprocess.run(["gh", *arguments], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise GhError(step, done.returncode, done.stderr.strip())
    return done.stdout


def search(query):
    pages = json.loads(run_gh(f"search {query}", ["api", "graphql", "--paginate", "--slurp", "-f", f"query={QUERY}", "-f", f"q={query}"]))
    nodes = [node for page in pages for node in page["data"]["search"]["nodes"] if node]
    return pages[0]["data"]["search"]["issueCount"], nodes


def is_bot(author, bots):
    return author is None or author["__typename"] == "Bot" or author["login"] in bots


def facts(node, me, bots, reviewer=None):
    """Reduce one search node to the facts the placement tables read."""
    reviewer = reviewer or me
    commit = node["commits"]["nodes"][0]["commit"] if node["commits"]["nodes"] else {}
    reviews = sorted(node["reviews"]["nodes"], key=lambda review: review["submittedAt"] or "")
    human = [review for review in reviews if not is_bot(review["author"], bots) and review["author"]["login"] not in (me, reviewer)]
    open_threads = [thread for thread in node["reviewThreads"]["nodes"] if not thread["isResolved"]]
    thread_authors = [(thread["comments"]["nodes"] or [{"author": None}])[0]["author"] for thread in open_threads]
    return {
        "key": f"{node['repository']['nameWithOwner']}#{node['number']}",
        "title": node["title"], "url": node["url"], "author": (node["author"] or {}).get("login"),
        "author_is_bot": is_bot(node["author"], bots), "draft": node["isDraft"],
        "labels": [label["name"] for label in node["labels"]["nodes"]],
        "ci": (commit.get("statusCheckRollup") or {}).get("state"), "committed": commit.get("committedDate"),
        "decision": node["reviewDecision"],
        "requested": [request["requestedReviewer"].get("login") or request["requestedReviewer"].get("slug")
                      for request in node["reviewRequests"]["nodes"] if request["requestedReviewer"]],
        "human_reviews": [(review["author"]["login"], review["state"]) for review in human],
        "human_approved": any(review["state"] == "APPROVED" for review in human),
        "my_last": next((review for review in reversed(reviews) if review["author"] and review["author"]["login"] == reviewer), None),
        "threads_person": sum(1 for author in thread_authors if not is_bot(author, bots)),
        "threads_open": len(open_threads),
    }


def item(f, holder, row, reason, **extra):
    return Item(f["key"], holder, row, reason, facts=f, **extra)


def author_work(f):
    notes = []
    if f["ci"] in RED_CI:
        notes.append("CI is red")
    if f["threads_person"]:
        notes.append(f"{f['threads_person']} unresolved thread(s) from a person")
    return f"; the author still has work: {', '.join(notes)}" if notes else ""


def place_mine(f):
    if f["draft"]:
        return item(f, "parked", "draft", "draft")
    if f["decision"] == "CHANGES_REQUESTED" or f["threads_open"]:
        return item(f, "me", "changes requested or unresolved threads", f"{f['threads_open']} unresolved thread(s), reviewers: {f['requested']}")
    if f["ci"] in RED_CI:
        return item(f, "me", "CI red", "fix CI first; a red CI blocks review")
    if f["decision"] == "APPROVED":
        holds = [label for label in f["labels"] if "hold" in label]
        notes = (["CI pending"] if f["ci"] != "SUCCESS" else []) + [f"hold label {label}" for label in holds]
        return item(f, "me", "approved", "merge" + (f" ({', '.join(notes)})" if notes else ""))
    if f["human_reviews"]:
        return item(f, "my reviewers", "comments only", f"reviewed by {sorted({login for login, _ in f['human_reviews']})}, no verdict")
    if f["requested"]:
        return item(f, "my reviewers", "no review, reviewer requested", f"waiting on {f['requested']}")
    return item(f, "me", "no review, nobody requested", "request a reviewer")


def commit_after(f, review):
    committed, reviewed = parse_time(f["committed"]), parse_time(review["submittedAt"])
    return committed is not None and reviewed is not None and committed > reviewed


def is_stale(f, now):
    committed = parse_time(f["committed"])
    return committed is not None and now - committed > STALE_AFTER


def place_other(f, direct, now):
    """Pull requests by someone else, when no first-pass reviewer is configured."""
    mine = f["my_last"]
    if direct and not f["draft"]:
        return item(f, "me", "review requested", "a direct request to me is pending")
    if mine is None or f["draft"]:
        return None
    if commit_after(f, mine):
        return item(f, "me", "commit after my review", "a commit landed after my last review",
                    stale=is_stale(f, now), since=f["committed"])
    if mine["state"] == "CHANGES_REQUESTED":
        return item(f, "author", "I requested changes", "my last review requests changes" + author_work(f), since=mine["submittedAt"])
    if mine["state"] == "APPROVED":
        holder = "nobody" if f["decision"] == "APPROVED" else "other reviewers"
        return item(f, holder, "I approved", "my last review approves", since=mine["submittedAt"])
    return None


def verdict(review, heading):
    if review["state"] != "COMMENTED":
        return {"APPROVED": "APPROVE", "CHANGES_REQUESTED": "REQUEST_CHANGES"}.get(review["state"])
    match = re.search(re.escape(heading) + r"\s*\**\s*(APPROVE|COMMENT|REQUEST_CHANGES)", review["body"] or "")
    return match.group(1) if match else None


def level(labels, first_pass):
    if any(label in first_pass.get("no_level_labels", []) for label in labels):
        return None
    prefix = first_pass["level_label_prefix"]
    found = [int(label[len(prefix):]) for label in labels if label.startswith(prefix) and label[len(prefix):].isdigit()]
    return found[0] if found else None


def place_other_first_pass(f, direct, first_pass, now):
    """Pull requests by someone else, when a first-pass reviewer reviews under an account."""
    name, first = first_pass["name"], f["my_last"]
    found_level = level(f["labels"], first_pass)
    if first is None:
        if direct and not f["draft"]:
            return item(f, name, "no first pass", "a person requested me directly; no first pass yet", level=found_level)
        return None
    if commit_after(f, first):
        return item(f, name, "commit after first pass", "second look: a commit landed after the first pass" + author_work(f),
                    stale=is_stale(f, now), level=found_level, since=f["committed"])
    said = verdict(first, first_pass["verdict_heading"])
    if said in ("REQUEST_CHANGES", "COMMENT"):
        return item(f, "author", "first pass asks for work", f"first pass says {said}" + author_work(f), level=found_level, since=first["submittedAt"])
    if said != "APPROVE":
        return item(f, name, "first pass has no verdict", f"first pass state {first['state']} and no verdict heading", level=found_level)
    if found_level in first_pass.get("approve_ends_at_levels", []) or f["human_approved"]:
        return item(f, "nobody", "approved", "the approval is the intended end state", level=found_level)
    return item(f, "me", "human pass", "first pass approves and no person has approved", level=found_level, since=first["submittedAt"])


def mark_delta(items, last):
    """Mark each item new or changed against the last run. Return the keys that closed."""
    for entry in items:
        if entry.key not in last:
            entry.delta = "new"
        elif last[entry.key] != entry.holder:
            entry.delta = "changed"
    current = {entry.key for entry in items}
    return sorted(key for key in last if key not in current)


def mentions(seen, now):
    since = (now - dt.timedelta(days=MENTION_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw = run_gh("notifications", ["api", "-X", "GET", "notifications", "--paginate", "-f", f"since={since}", "--jq",
                                   '.[] | select(.subject.type=="PullRequest" and (.reason=="mention" or .reason=="team_mention")) | .subject.url'])
    found = []
    for api_url in sorted(set(raw.split())):
        pull = json.loads(run_gh("mention state", ["api", api_url]))
        key = f"{pull['base']['repo']['full_name']}#{pull['number']}"
        if pull["state"] == "open" and key not in seen:
            found.append({"key": key, "title": pull["title"], "url": pull["html_url"]})
    return found


def collect(me, config, now):
    first_pass = config.get("first_pass")
    reviewer = first_pass["account"] if first_pass else me
    bots = set(config.get("bot_accounts", []))
    counts, sets = {}, {}
    for name, query in {"mine": f"author:{me}", "reviewed": f"reviewed-by:{reviewer} -author:{me}",
                        "direct": f"user-review-requested:{me}", "team": f"review-requested:{me} -user-review-requested:{me}"}.items():
        total, nodes = search(f"{OPEN} {query}")
        counts[name] = {"issueCount": total, "rows": len(nodes)}
        sets[name] = nodes
    direct = {f"{node['repository']['nameWithOwner']}#{node['number']}" for node in sets["direct"]}
    others = {}
    for node in sets["reviewed"] + sets["direct"]:
        f = facts(node, me, bots, reviewer)
        placed = (place_other_first_pass(f, f["key"] in direct, first_pass, now) if first_pass
                  else place_other(f, f["key"] in direct, now))
        if placed:
            others[placed.key] = placed
    mine = [place_mine(facts(node, me, bots)) for node in sets["mine"]]
    for entry in mine if first_pass else []:
        entry.level = level(entry.facts["labels"], first_pass)
    team = [facts(node, me, bots) for node in sets["team"]]
    seen = set(others) | {entry.key for entry in mine} | {f["key"] for f in team}
    return {"mine": mine, "others": list(others.values()), "team": team, "counts": counts, "mentions": mentions(seen, now),
            "first_pass": first_pass["name"] if first_pass else None}


def as_json(entry):
    keep = ("title", "url", "author", "labels", "ci", "requested", "threads_open")
    return {"key": entry.key, "holder": entry.holder, "row": entry.row, "reason": entry.reason, "delta": entry.delta,
            "stale": entry.stale, "level": entry.level, "since": entry.since, **{name: entry.facts.get(name) for name in keep}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=Path.home() / ".config/babysit/config.yaml")
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/babysit/last.json")
    args = parser.parse_args()
    import yaml  # only main reads the config, so the tests need no pyyaml

    config = yaml.safe_load(args.config.read_text()) if args.config.exists() else {}
    config = config or {}
    now = dt.datetime.now(dt.UTC)
    try:
        me = run_gh("whoami", ["api", "user", "--jq", ".login"]).strip()
        found = collect(me, config, now)
    except GhError as error:
        print(f'<error step="{error.step}" exit="{error.exit_code}">{error.detail}</error>', file=sys.stderr)
        sys.exit(1)
    last = json.loads(args.state.read_text()) if args.state.exists() else {}
    tracked = [entry for entry in found["mine"] + found["others"] if entry.holder != "parked"]
    closed = mark_delta(tracked, last)
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps({entry.key: entry.holder for entry in tracked}, indent=1) + "\n")
    team_bots = sum(1 for f in found["team"] if f["author_is_bot"])
    print(json.dumps({
        "me": me, "first_pass": found["first_pass"], "first_run": not last,
        "others": [as_json(entry) for entry in found["others"]],
        "mine": [as_json(entry) for entry in found["mine"] if entry.holder != "parked"],
        "parked": [entry.key for entry in found["mine"] if entry.holder == "parked"],
        "closed_since_last_run": closed, "mentions": found["mentions"],
        "team_rotation": {"people": len(found["team"]) - team_bots, "bots": team_bots}, "counts": found["counts"],
    }, indent=1))


if __name__ == "__main__":
    main()
