-- Keyboard, pointer and touchpad, ported from the Sway configuration this
-- replaces. These are the defaults. Per-machine changes (keyboard layout and
-- so on) come from the Settings app through generated/hypr-input.lua, which
-- is loaded after this file and wins. ~/.config/hypr/local.lua is loaded
-- last and wins over both.

hl.config({
    input = {
        kb_layout = "us",
        numlock_by_default = true,
        repeat_delay = 400,
        repeat_rate = 30,

        follow_mouse = 1,
        sensitivity = 0,

        touchpad = {
            natural_scroll = false,
            -- Half speed: the default sends a workspace flying.
            scroll_factor = 0.5,
            disable_while_typing = true,
            tap_to_click = true,
            -- One finger left, two right, three middle.
            tap_button_map = "lrm",
        },
    },
})

-- Three fingers sideways moves between workspaces, as on the laptop today.
hl.gesture({
    fingers = 3,
    direction = "horizontal",
    action = "workspace",
})
