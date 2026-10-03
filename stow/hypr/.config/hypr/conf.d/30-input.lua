-- Keyboard, pointer and touchpad, ported from the Sway configuration this
-- replaces. The keyboard layout is a machine fact: override kb_layout in
-- ~/.config/hypr/local.lua on a machine with a different keyboard.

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
            ["tap-to-click"] = true,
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
