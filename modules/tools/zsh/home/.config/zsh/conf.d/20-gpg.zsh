# GPG agent, doubling as the ssh agent. Secrets live in pass; othala only
# points the tools at the agent.

if (( $+commands[gpg] )) && [[ -t 0 ]]; then
    GPG_TTY=$(tty)
    export GPG_TTY
    gpg-connect-agent updatestartuptty /bye >/dev/null 2>&1
fi

if (( $+commands[gpgconf] )); then
    SSH_AUTH_SOCK=$(gpgconf --list-dirs agent-ssh-socket)
    export SSH_AUTH_SOCK
fi
