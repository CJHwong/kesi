#!/bin/bash
# The rules live in bash-guard.py. This filter keeps the common case fast.
# Most commands name none of these words, so they never start Python.
# rm must be a whole word: every payload holds "permission_mode". In JSON a new line or
# a tab before rm is the two characters \n or \t.
# To change it for one session: BASH_GUARD=off claude, or BASH_GUARD=ask claude (a refusal
# becomes a question, but not in Codex, which has no questions). A value typed
# inside a command does not reach this script.
[ "${BASH_GUARD-}" = off ] && exit 0
IFS= read -r -d '' payload
case $payload in
  *[!a-zA-Z]rm[!a-zA-Z]* | *\\[nt]rm[!a-zA-Z]* | *git* | *find* | *--no-ver*) ;;
  *) exit 0 ;;
esac
exec python3 -I "$(dirname "$0")/bash-guard.py" <<<"$payload"
