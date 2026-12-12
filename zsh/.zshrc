# ~/.zshrc -- one file, portable across macOS and Linux. Every tool below is
# behind a capability check, so this degrades quietly on a box that lacks one.
#
# This file is public. Optional tools come from the snippets in
# ~/.config/zsh/conf.d (see snippets/). This machine's own settings go in
# ~/.zshrc.local, which is not in this repo.
#
# Fresh machine:
#   brew install powerlevel10k zsh-autosuggestions zsh-syntax-highlighting \
#                zsh-completions fzf zoxide helix lsd
#   chmod go-w /opt/homebrew/share /opt/homebrew/share/zsh
#
# The chmod is not optional. Homebrew installs zsh-completions group-writable,
# and compinit then refuses to load and prompts on every new shell.

# Powerlevel10k instant prompt. Must stay at the top. Anything above it that
# prints to the console breaks it.
if [[ -t 1 ]] && [[ -r "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh" ]]; then
  source "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh"
fi

# Homebrew first: it sets HOMEBREW_PREFIX, which the rest of this file uses.
# Apple Silicon and Intel macOS use /opt/homebrew; Linuxbrew uses its own path.
if [[ -x /opt/homebrew/bin/brew ]]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
elif [[ -x /home/linuxbrew/.linuxbrew/bin/brew ]]; then
  eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv)"
fi

# ---------------------------------------------------------------- options ---
setopt EXTENDED_HISTORY HIST_IGNORE_SPACE HIST_IGNORE_ALL_DUPS
setopt HIST_REDUCE_BLANKS HIST_VERIFY APPEND_HISTORY SHARE_HISTORY

HISTFILE=$HOME/.zsh_history
HISTSIZE=50000
SAVEHIST=50000

# Drop duplicate entries as each list is assigned.
typeset -U path cdpath fpath manpath

# --------------------------------------------------------------- keybinds ---
bindkey -e
bindkey "\e[3~" delete-char   # fn + Delete

# ------------------------------------------------------------- completion ---
[[ -d "$HOMEBREW_PREFIX/share/zsh-completions" ]] && \
  fpath=("$HOMEBREW_PREFIX/share/zsh-completions" $fpath)

autoload -Uz compinit && compinit

zstyle ':completion:*' completer _complete _ignored _approximate
zstyle ':completion:*' verbose yes
zstyle ':completion:*' group-name ''
zstyle ':completion:*' matcher-list 'm:{a-zA-Z}={A-Za-z}'
zstyle ':completion:*:descriptions' format '%B%d%b'
zstyle ':completion:*:messages'     format '%d'
zstyle ':completion:*:warnings'     format 'No matches for: %d'
zstyle ':completion:*:corrections'  format '%B%d (errors: %e)%b'
zstyle -e ':completion:*:approximate:*' max-errors \
  'reply=( $(( ($#PREFIX+$#SUFFIX)/3 )) numeric )'

# --------------------------------------------------------------- env vars ---

# Terminal sessions need colors even when the parent disables them.
if [[ -o interactive && -t 1 && "$TERM" != dumb ]]; then
  unset NO_COLOR
fi
export LESS='-cx4MR'
[[ -d "$HOMEBREW_PREFIX/opt/openssl/lib" ]] && \
  export LIBRARY_PATH="${LIBRARY_PATH:+$LIBRARY_PATH:}$HOMEBREW_PREFIX/opt/openssl/lib"

# Remote sessions: keep the client's own TERM when this box has a terminfo entry
# for it, and restore COLORTERM, which ssh never forwards.
if [[ -n "$SSH_CONNECTION" ]]; then
  infocmp -1 "$TERM" &>/dev/null || export TERM=xterm-256color
  : ${COLORTERM:=truecolor}
  export COLORTERM
fi

# ---------------------------------------------------------------- aliases ---
alias mv='mv -vn'
# Guarded: an unguarded alias would leave rm broken on a box without trash,
# which is worse than plain rm.
command -v trash >/dev/null && alias rm='trash'
[[ -x "$HOMEBREW_PREFIX/bin/lsd" ]] && alias ls="$HOMEBREW_PREFIX/bin/lsd"

# ------------------------------------------------------------------ tools ---
command -v zoxide >/dev/null && eval "$(zoxide init zsh)"

if [[ -t 1 ]] && command -v fzf >/dev/null; then
  source <(fzf --zsh)   # Ctrl-R history, Ctrl-T files, Alt-C cd
fi

if command -v hx >/dev/null; then
  export EDITOR="$(command -v hx)"
  export VISUAL="$EDITOR"
  export GIT_EDITOR="$EDITOR"
  export SUDO_EDITOR="$EDITOR"
fi

# The optional tools this machine turned on: stow -d snippets <name>.
for snippet in ~/.config/zsh/conf.d/*.zsh(N); do
  source "$snippet"
done
unset snippet
# My own commands win over a snippet's command of the same name.
path=("$HOME/.local/bin" $path)

# ---------------------------------------------------------------- prompt ---
if [[ -o interactive && -o monitor ]] && [[ -r "$HOMEBREW_PREFIX/share/powerlevel10k/powerlevel10k.zsh-theme" ]]; then
  source "$HOMEBREW_PREFIX/share/powerlevel10k/powerlevel10k.zsh-theme"
  [[ -f ~/.p10k.zsh ]] && source ~/.p10k.zsh
fi

# ---------------------------------------------------------------- machine ---
[[ -f ~/.zshrc.local ]] && source ~/.zshrc.local

# ------------------------------------------------------------- mosh-tailcat ---
# A bare interactive "ssh <host>" or "mosh <host>" to a host listed in
# ~/.config/mosh-tailcat/hosts opens mosh over tailcat. SSH sessions with a
# forced TTY or a tmux command use the SSH wrapper below. Scripts and git
# keep the normal SSH command. mosh-tailcat exits 69 when it
# cannot set up a session; only then do these fall back to the real command.
# No leading underscore in these names: Claude Code's shell snapshot drops such
# functions, which left agent shells with an ssh that called a missing helper.
mosh_tailcat_host() {
  (( $+commands[mosh-tailcat] )) || return 1
  [[ $# -eq 1 && -t 0 && -t 1 && -r ~/.config/mosh-tailcat/hosts ]] || return 1
  awk -v host="$1" '$1 == host { found = 1 } END { exit !found }' ~/.config/mosh-tailcat/hosts
}
mosh_tailcat_or() {
  local fallback=$1; shift
  if mosh_tailcat_host "$@"; then
    mosh-tailcat "$1"
    local code=$?
    (( code != 69 )) && return $code
    print -u2 "mosh-tailcat: no session to $1, falling back to $fallback"
    if [[ $fallback == ssh ]]; then
      mosh-tailcat --ssh "$1"
      return $?
    fi
  fi
  command $fallback "$@"
}
# A forced TTY explicitly selects SSH for a configured alias. Keep the
# image shortcut on shell and tmux logins. Leave other SSH commands alone.
ssh() {
  if [[ $# -ge 2 && ($1 == -t || $1 == -tt) && ($# == 2 || $3 == tmux) ]] && mosh_tailcat_host "$2"; then
    mosh-tailcat --ssh "${@:2}"
  elif [[ $# -ge 2 && $2 == tmux ]] && mosh_tailcat_host "$1"; then
    mosh-tailcat --ssh "$@"
  else
    mosh_tailcat_or ssh "$@"
  fi
}
mosh() { mosh_tailcat_or mosh "$@" }

# mosh drops the colour queries that tmux sends, so tmux in a mosh session
# cannot dim panes or tell programs the background. mosh-tailcat passes the
# local terminal's answers in MOSH_TAILCAT_COLOURS; this hands them to tmux.
# It acts only on the host side of a mosh-tailcat session.
tmux() {
  if [[ -n $MOSH_TAILCAT_COLOURS && -z $TMUX && -t 0 && -x ~/.local/bin/mosh-tailcat ]]; then
    ~/.local/bin/mosh-tailcat colours -- tmux "$@"
  else
    command tmux "$@"
  fi
}

# ---------------------------------------------------------------- plugins ---
# Syntax highlighting must come last, after every alias, function and compinit.
[[ -r "$HOMEBREW_PREFIX/share/zsh-autosuggestions/zsh-autosuggestions.zsh" ]] && {
  source "$HOMEBREW_PREFIX/share/zsh-autosuggestions/zsh-autosuggestions.zsh"
  ZSH_AUTOSUGGEST_USE_ASYNC=true
  ZSH_AUTOSUGGEST_STRATEGY=history
  ZSH_AUTOSUGGEST_BUFFER_MAX_SIZE=20
}
[[ -r "$HOMEBREW_PREFIX/share/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh" ]] && \
  source "$HOMEBREW_PREFIX/share/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh"
