# Aliases. These were fish abbreviations; zsh expands nothing inline, so the
# short form is what ends up in history.

alias g='git'
alias gs='git s'
alias gnp='git --no-pager'
alias pnpx='pnpm exec'

# Keep the caller's PATH across sudo, so a tool installed under ~ still
# resolves when run as root.
sudo() {
    command sudo env PATH="$PATH" "$@"
}
