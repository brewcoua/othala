# Node toolchain.

if (( $+commands[fnm] )); then
    if [[ -z $XDG_RUNTIME_DIR || ! -d $XDG_RUNTIME_DIR ]]; then
        export FNM_MULTISHELL_PATH="$XDG_STATE_HOME/fnm_multishells"
        mkdir -p "$FNM_MULTISHELL_PATH"
    fi
    eval "$(fnm env --use-on-cd --shell zsh 2>/dev/null)"
fi
