-- Window rules, ported from the Sway configuration this replaces.
-- Appearance rules (opacity, rounding) belong to the theme, not here.

-- Applications that maximise themselves on start are a nuisance under a
-- tiling compositor.
hl.window_rule({
    name = "suppress-maximize",
    match = { class = ".*" },
    suppress_event = "maximize",
})

-- Dragging from an XWayland window spawns an unmapped helper window that
-- steals focus. Upstream's fix, kept verbatim.
hl.window_rule({
    name = "fix-xwayland-drags",
    match = {
        class = "^$",
        title = "^$",
        xwayland = true,
        float = true,
        fullscreen = false,
        pin = false,
    },
    no_focus = true,
})

-- Dialogs that are the wrong shape tiled
hl.window_rule({
    name = "float-pavucontrol",
    match = { class = "^(org\\.pulseaudio\\.pavucontrol|pavucontrol(-qt)?)$" },
    float = true,
    center = true,
})

hl.window_rule({
    name = "float-polkit-agent",
    match = { class = "^(hyprpolkitagent|org\\.freedesktop\\.impl\\.portal\\.desktop\\..*|polkit-gnome-authentication-agent-1)$" },
    float = true,
    center = true,
})

hl.window_rule({
    name = "float-portal-picker",
    match = { class = "^xdg-desktop-portal-(gtk|hyprland)$" },
    float = true,
    center = true,
})

-- The screen-sharing indicator is a strip, not a window
hl.window_rule({
    name = "float-sharing-indicator",
    match = { title = ".*Sharing Indicator.*" },
    float = true,
    no_initial_focus = true,
})

-- Pictures and video are shown as they are, never through the theme's
-- window opacity: astral's image viewer and mpv.
hl.window_rule({
    name = "opaque-images",
    match = { class = "^(org\\.quickshell)$", title = ".* — Images$" },
    opaque = true,
})

-- The shell's Settings window is a dialog, not a tile.
hl.window_rule({
    name = "float-settings",
    match = { class = "^(org\\.quickshell)$", title = "^Settings$" },
    float = true,
    center = true,
    size = "1100 720",
})

hl.window_rule({
    name = "opaque-mpv",
    match = { class = "^mpv$" },
    opaque = true,
})

-- A fullscreen video should not let the screen lock
hl.window_rule({
    name = "inhibit-idle-fullscreen-browser",
    match = { class = "^(librewolf|firefox|zen|helium|chromium|brave-browser)$" },
    idle_inhibit = "fullscreen",
})
