# Homebrew's rustup is keg-only, so its proxies need a PATH entry.
[[ -d "$HOMEBREW_PREFIX/opt/rustup/bin" ]] && path=("$HOMEBREW_PREFIX/opt/rustup/bin" $path)
[[ -d ~/.cargo/bin ]] && path=(~/.cargo/bin $path)
