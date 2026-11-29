# Environment for every zsh, login or not, interactive or not.
# Interactive setup lives in $ZDOTDIR/.zshrc and $ZDOTDIR/conf.d/.

export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
export XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
export XDG_STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"

export ZDOTDIR="$XDG_CONFIG_HOME/zsh"

export EDITOR=nvim
export VISUAL=nvim
export PAGER=less
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8

# Proton Pass talks to the keyring over dbus rather than libsecret directly.
export PROTON_PASS_LINUX_KEYRING=dbus

# The gateway plan allows three concurrent requests in total. Backgrounding
# subagents stacks a second round on slots the first round still holds, and
# every request then retries with backoff until it times out.
export OPENCODE_EXPERIMENTAL_BACKGROUND_SUBAGENTS=false

# Skills come from ~/.agents/skills only. The opencode server, and the shared
# one it starts in the background, read this; so does openchamber.service.
export OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1

# PATH, in precedence order: the last directory prepended wins.
typeset -U path PATH

_othala_prepend_path() {
    [[ -d $1 ]] && path=("$1" $path)
}

_othala_prepend_path "$HOME/bin"
_othala_prepend_path "$HOME/.local/bin"
_othala_prepend_path "$HOME/.local/share/scripts"

if [[ -d $HOME/.deno ]]; then
    export DENO_INSTALL="$HOME/.deno"
    _othala_prepend_path "$DENO_INSTALL/bin"
fi

if [[ -d $HOME/.bun ]]; then
    export BUN_INSTALL="$HOME/.bun"
    _othala_prepend_path "$BUN_INSTALL/bin"
fi

if [[ -d $XDG_DATA_HOME/pnpm ]]; then
    export PNPM_HOME="$XDG_DATA_HOME/pnpm"
    _othala_prepend_path "$PNPM_HOME/bin"
fi

if [[ -d $HOME/.fly ]]; then
    export FLYCTL_INSTALL="$HOME/.fly"
    _othala_prepend_path "$FLYCTL_INSTALL/bin"
fi

# Sourced here so rustup never has a reason to edit a shell file of its own:
# install it with pacman, or run rustup-init with --no-modify-path.
if [[ -d $HOME/.cargo ]]; then
    export CARGO_INSTALL="$HOME/.cargo"
    _othala_prepend_path "$CARGO_INSTALL/bin"
    [[ -r $HOME/.cargo/env ]] && source "$HOME/.cargo/env"
fi

if [[ -r $HOME/.opam/opam-init/init.zsh ]]; then
    source "$HOME/.opam/opam-init/init.zsh" >/dev/null 2>&1
fi

if [[ -d /opt/android/cmdline-tools/bin ]]; then
    export ANDROID_HOME=/opt/android/sdk
    export ANDROID_SDK_ROOT="$ANDROID_HOME"
    _othala_prepend_path /opt/android/cmdline-tools/bin
    _othala_prepend_path "$ANDROID_HOME/platform-tools"
    _othala_prepend_path "$ANDROID_HOME/emulator"
fi

_othala_prepend_path "$XDG_DATA_HOME/mise/shims"

unfunction _othala_prepend_path
export PATH
