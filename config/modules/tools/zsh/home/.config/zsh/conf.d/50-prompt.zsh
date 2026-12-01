# Starship reads its XDG config and honors a user-provided STARSHIP_CONFIG.

if (( $+commands[starship] )); then
    eval "$(starship init zsh)"
    # Redraw finished prompts in their short form, as tide did.
    (( $+functions[enable_transience] )) && enable_transience
fi
