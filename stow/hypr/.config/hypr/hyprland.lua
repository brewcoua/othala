-- othala's Hyprland configuration.
--
-- Shape and behaviour are hand-written here; every colour, radius, gap and
-- font arrives from the look engine (SPECS.md §2.2). Hyprland configures in
-- Lua as of 0.56, and each require() runs in its own scope, so a mistake in
-- one file does not take the rest of the session down with it. Paths carry
-- the .lua suffix and wildcards do not, matching Hyprland's own require
-- tests (hyprtester/test.lua upstream).

-- Programs the keybinds launch. A shell backend may replace any of these, so
-- it is loaded before conf.d: hl.bind captures the command as it is
-- registered, and a later change would not reach a bind already made.
othala = {
    terminal = "foot",
    menu = "fuzzel",
    lock = "hyprlock",
    screenshot = [[grim -g "$(slurp -d)" - | wl-copy && notify-send -t 1500 "Screenshot copied"]],
}

local generated = (os.getenv("XDG_STATE_HOME") or (os.getenv("HOME") .. "/.local/state"))
    .. "/othala/generated/"

-- Bar, launcher, notifications: written by `othala shell use`. Absent until a
-- backend is installed, which pcall turns into a no-op rather than an error.
pcall(require, generated .. "hypr-shell.lua")

-- Environment, monitors, input, behaviour, binds, rules, autostart.
require("./conf.d/*")

-- This machine alone: monitor layout, keyboard layout, per-device tweaks.
-- ~/.config/hypr/local.lua is yours and othala never writes it.
pcall(require, "./local.lua")

-- Appearance: written by `othala look use`. Last, so it wins.
pcall(require, generated .. "hypr-look.lua")
