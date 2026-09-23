-- Layout and motion. Everything here is behaviour: the geometry that a look
-- owns (gaps, border width, rounding, opacity, blur) is set by the generated
-- fragment instead, and must not appear in this file.

hl.config({
    general = {
        layout = "dwindle",
        resize_on_border = true,
        allow_tearing = false,
    },

    dwindle = {
        preserve_split = true,
    },

    misc = {
        -- Conserve power by rendering only when something changes.
        vfr = true,
    },

    animations = {
        enabled = true,
    },
})

hl.curve("othalaOut", { type = "bezier", points = { { 0.23, 1 }, { 0.32, 1 } } })
hl.curve("othalaLinear", { type = "bezier", points = { { 0, 0 }, { 1, 1 } } })

hl.animation({ leaf = "global", enabled = true, speed = 7, bezier = "othalaOut" })
hl.animation({ leaf = "windows", enabled = true, speed = 5, bezier = "othalaOut" })
hl.animation({ leaf = "fade", enabled = true, speed = 4, bezier = "othalaLinear" })
hl.animation({ leaf = "workspaces", enabled = true, speed = 5, bezier = "othalaOut", style = "slide" })
