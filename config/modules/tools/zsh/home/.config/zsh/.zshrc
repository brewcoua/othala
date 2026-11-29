# Interactive zsh. PATH and exported environment live in ~/.zshenv; everything
# below runs only for interactive shells.
#
# Load order: this file sets shell behaviour, then sources conf.d/*.zsh in
# numeric order. Syntax highlighting has to be last, which is what 60-plugins
# is for.

# History
HISTFILE="$XDG_STATE_HOME/zsh/history"
HISTSIZE=50000
SAVEHIST=50000
[[ -d ${HISTFILE:h} ]] || mkdir -p "${HISTFILE:h}"

setopt append_history share_history inc_append_history extended_history
setopt hist_ignore_all_dups hist_save_no_dups hist_ignore_space hist_reduce_blanks
setopt hist_verify

# Behaviour
setopt auto_cd auto_pushd pushd_ignore_dups pushd_silent
setopt extended_glob glob_dots no_nomatch
setopt interactive_comments no_beep
setopt no_flow_control # frees C-s and C-q for the line editor

# Completion
[[ -d $XDG_CACHE_HOME/zsh ]] || mkdir -p "$XDG_CACHE_HOME/zsh"
[[ -d $ZDOTDIR/completions ]] && fpath=("$ZDOTDIR/completions" $fpath)
# Arch ships extra completions here; harmless when the directory is absent.
[[ -d /usr/share/zsh/site-functions ]] && fpath=(/usr/share/zsh/site-functions $fpath)
# Fedora has no zsh-completions package; the module clones it here. Absent on Arch.
[[ -d $XDG_DATA_HOME/zsh-completions/src ]] && fpath=($XDG_DATA_HOME/zsh-completions/src $fpath)

autoload -Uz compinit
compinit -d "$XDG_CACHE_HOME/zsh/zcompdump"

zstyle ':completion:*' menu select
zstyle ':completion:*' matcher-list 'm:{a-zA-Z}={A-Za-z}' 'r:|=*'
zstyle ':completion:*' list-colors ''
zstyle ':completion:*' use-cache on
zstyle ':completion:*' cache-path "$XDG_CACHE_HOME/zsh/zcompcache"
zstyle ':completion:*:descriptions' format '%B%d%b'
zstyle ':completion:*' group-name ''

# Line editor
bindkey -e
autoload -Uz up-line-or-beginning-search down-line-or-beginning-search
zle -N up-line-or-beginning-search
zle -N down-line-or-beginning-search
bindkey '^[[A' up-line-or-beginning-search
bindkey '^[[B' down-line-or-beginning-search
bindkey '^[[1;5C' forward-word
bindkey '^[[1;5D' backward-word
bindkey '^[[3~' delete-char
bindkey '^[[H' beginning-of-line
bindkey '^[[F' end-of-line

# Drop-ins. conf.d is a real directory, not a symlink, so anything machine-
# local belongs in it as e.g. 99-local.zsh. Put it there rather than editing
# this file: this file is a symlink into the othala checkout, and an append
# lands in the repository's working tree. The same goes for anything an
# installer wants to add.
for _othala_conf in "$ZDOTDIR"/conf.d/*.zsh(N); do
    source "$_othala_conf"
done
unset _othala_conf
