# Aliases. These were fish abbreviations; zsh expands nothing inline, so the
# short form is what ends up in history.

alias g='git'
alias gs='git s'
alias gnp='git --no-pager'
alias pnpx='pnpm exec'

# The name the snapper wrappers this is adapted from all use. Everything after
# it is the wrapped command: snp pacman -Syu, snp make install.
alias snp='othala snapshot'

# `othala cd` has to move this shell, which the binary cannot do for the
# process that started it, so it is answered here from `othala root`.
# Everything else goes straight through. oth is a symlink to the same binary
# and gets the same treatment.
othala() {
    if [[ $1 == cd ]]; then
        local root
        root="$(command othala root)" || return
        builtin cd -- "$root"
        return
    fi
    command othala "$@"
}
oth() {
    othala "$@"
}

# Let `sudo tool` find a tool installed under ~, which sudo's secure_path
# leaves out, without handing root this shell's PATH.
#
# The old form, `sudo env PATH="$PATH" "$@"`, did both wrong. sudo's own
# options landed after `env`, so `sudo -u alice cmd` became `env -u alice cmd`
# and ran cmd as root. And root searched ~/.local/bin first, so anything
# running as this user could drop a `pacman` there and be run as root by the
# next `sudo pacman`.
#
# So only the command's own name is resolved from this PATH, and only when no
# system directory has it: a copy under ~ can never shadow /usr/bin/pacman.
# The directories are Arch's default secure_path. Root keeps its own PATH for
# whatever the command runs in turn. With options, sudo gets the arguments
# untouched, so `sudo -u alice ~/.local/bin/tool` needs the path spelled out.
sudo() {
    local dir
    if [[ $# -gt 0 && $1 != -* && $1 != */* ]] && (( $+commands[$1] )); then
        for dir in /usr/local/sbin /usr/local/bin /usr/bin; do
            [[ -x $dir/$1 ]] && { command sudo "$@"; return }
        done
        command sudo -- "$commands[$1]" "${@:2}"
        return
    fi
    command sudo "$@"
}
