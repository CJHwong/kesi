# A borrowed credential must not renew here: that logs out its owner. Stop the
# tool 15 minutes before the expiry, ahead of the tool's own early renewal.
# If claude or codex is a shell function, it must put ${deadline_launcher[@]}
# before the binary, unquoted: a quoted unset array is an empty command name.
_run_until_deadline() {
  local expiry=$1 exit_code; shift
  if [[ $expiry != <1-> ]]; then
    print -u2 "$1: no expiry found, so this session has no automatic stop."
    "$@"
    return
  fi
  local deadline=$(( expiry - 15 * 60 ))
  zmodload zsh/datetime
  if (( EPOCHSECONDS >= deadline )); then
    print -u2 "$1: the credential expires at $(strftime '%m-%d %H:%M' $expiry), inside the 15-minute buffer. Not launching."
    return 1
  fi
  local -a deadline_launcher=("${XDG_BIN_HOME:-$HOME/.local/bin}/run-until-deadline" "$deadline")
  if (( $+functions[$1] )); then
    "$@"
  else
    "${deadline_launcher[@]}" "$@"
  fi
  exit_code=$?
  (( exit_code == 143 && EPOCHSECONDS >= deadline )) || return $exit_code
  print -u2 "$1: stopped at the $(strftime '%m-%d %H:%M' $deadline) deadline, before the credential renews. Resume after the owner renews it."
  return $exit_code
}
