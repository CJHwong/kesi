#!/usr/bin/env python3
"""Refuse files that carry private data into this public repo.

Usage: check_private.py <file> ...

It flags home-folder paths, tailcat addresses and client keys, Slack channel
ids, and common token formats. It also flags each word in
~/.config/kesi/private-words, one per line: names, hosts and employers that
must not appear here. That list stays on the machine, so this script
publishes none of them. Exit 1 when anything is found.
"""
import pathlib
import re
import sys

PATTERNS = {
    "home path": re.compile(r"/(?:Users|home)/(?!example\b|linuxbrew\b|\.\.\.|<)[A-Za-z0-9_.-]+"),
    "tailcat address": re.compile(r"\btc[A-Za-z0-9_-]{40,}"),
    "tailcat client key": re.compile(r"nodekey:[0-9a-f]{16,}"),
    "Slack channel id": re.compile(r"\b[CG]0(?!EXAMPLE)[A-Z0-9]{8,}\b"),
    "token": re.compile(r"\b(?:xox[abpr]-[A-Za-z0-9-]{10,}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})"),
}
WORDS_FILE = pathlib.Path.home() / ".config/kesi/private-words"


def private_words():
    if not WORDS_FILE.exists():
        return []
    lines = WORDS_FILE.read_text().splitlines()
    return [re.compile(r"\b%s\b" % re.escape(line.strip()), re.IGNORECASE) for line in lines if line.strip()]


def findings(path, words):
    try:
        text = pathlib.Path(path).read_text()
    except (UnicodeDecodeError, FileNotFoundError):
        return
    checks = list(PATTERNS.items()) + [("private word", word) for word in words]
    for number, line in enumerate(text.splitlines(), 1):
        for name, pattern in checks:
            if pattern.search(line):
                yield number, name


def main():
    words = private_words()
    found = False
    for path in sys.argv[1:]:
        for number, name in findings(path, words):
            # Name the kind, not the match, so the report leaks nothing either.
            print("%s:%d: %s" % (path, number, name))
            found = True
    if not words:
        print("note: %s is missing, so names were not checked" % WORDS_FILE)
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
