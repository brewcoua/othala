# Plugins are Arch packages, not a plugin manager: pacman -S
# zsh-autosuggestions zsh-syntax-highlighting zsh-completions.
#
# zsh-syntax-highlighting must be sourced after everything else that binds
# widgets, which is why this file sorts last.

_othala_source_plugin() {
    local name=$1 candidate
    for candidate in \
        "/usr/share/zsh/plugins/$name/$name.zsh" \
        "/usr/share/zsh/plugins/$name/$name.plugin.zsh" \
        "/usr/share/$name/$name.zsh"; do
        if [[ -r $candidate ]]; then
            source "$candidate"
            return 0
        fi
    done
    return 1
}

_othala_source_plugin zsh-autosuggestions
_othala_source_plugin zsh-syntax-highlighting

unfunction _othala_source_plugin
