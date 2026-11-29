# Toolbelt integration. Every block is guarded, so a machine missing one tool
# still gets a working shell.

if (( $+commands[eza] )); then
    alias ls='eza'
    alias ll='eza -l --git'
    alias la='eza -la --git'
    alias lt='eza --tree --level=2'
fi

if (( $+commands[bat] )); then
    alias cat='bat --paging=never'
fi

# fzf's integration binds zle widgets, and warns when there is no terminal to
# bind them for, as in `zsh -ic ...` from a script.
if (( $+commands[fzf] )) && [[ -t 0 ]]; then
    source <(fzf --zsh)
fi

# zoxide's interactive `zi` needs fzf, so keep this after the fzf block.
if (( $+commands[zoxide] )); then
    eval "$(zoxide init zsh)"
fi

if (( $+commands[yazi] )); then
    # yazi, cd to the directory it exits in
    y() {
        local tmp cwd
        tmp=$(mktemp -t yazi-cwd.XXXXXX) || return
        yazi "$@" --cwd-file="$tmp"
        if cwd=$(command cat -- "$tmp") && [[ -n $cwd && $cwd != $PWD ]]; then
            builtin cd -- "$cwd" || return
        fi
        command rm -f -- "$tmp"
    }
fi
