# starship. The theme engine renders the palette into the state directory
# (SPECS.md §3.5); until it has, the stowed config's fallback palette applies.

if (( $+commands[starship] )); then
    if [[ -r $XDG_STATE_HOME/othala/generated/starship.toml ]]; then
        export STARSHIP_CONFIG="$XDG_STATE_HOME/othala/generated/starship.toml"
    fi
    eval "$(starship init zsh)"
    # Redraw finished prompts in their short form, as tide did.
    (( $+functions[enable_transience] )) && enable_transience
fi
