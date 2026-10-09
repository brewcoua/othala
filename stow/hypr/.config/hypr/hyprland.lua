-- othala's Hyprland configuration.
--
-- Shape and behaviour are hand-written here; every colour, radius, gap and
-- font arrives from the theme engine (SPECS.md §2.2). Hyprland configures in
-- Lua as of 0.56, and each require() runs in its own scope, so a mistake in
-- one file does not take the rest of the session down with it. Paths carry
-- the .lua suffix and wildcards do not, matching Hyprland's own require
-- tests (hyprtester/test.lua upstream).

-- Commands the keybinds run. A shell backend may replace any of these, so the
-- table is defined before conf.d and the backend's fragment is loaded in
-- between: hl.bind captures the command as it is registered, and a later
-- change would not reach a bind already made.
--
-- Anything empty here has no default and is bound only when a backend fills
-- it in: there is no standalone session menu or notification centre, so
-- without a shell those keys do something simpler or nothing at all.
othala = {
    terminal = "foot",
    menu = "fuzzel",
    lock = "hyprlock",
    screenshot = [[grim -g "$(slurp -d)" - | wl-copy && notify-send -t 1500 "Screenshot copied"]],

    session = "",
    notifications = "",
    settings = "",
    utilities = "",
    clipboard = "",
    capture = "",

    -- Media keys. A shell backend routes these through itself so that its
    -- on-screen display sees the change; on its own, Hyprland talks to
    -- wpctl and brightnessctl directly.
    volume_up = "wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+",
    volume_down = "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-",
    mute = "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle",
    mic_mute = "wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle",
    brightness_up = "brightnessctl -c backlight -e4 -n2 set 5%+",
    brightness_down = "brightnessctl -c backlight -e4 -n2 set 5%-",
}

local generated = (os.getenv("XDG_STATE_HOME") or (os.getenv("HOME") .. "/.local/state"))
    .. "/othala/generated/"

-- Bar, launcher, notifications: written by `othala shell use`. Absent until a
-- backend is installed, which pcall turns into a no-op rather than an error.
pcall(require, generated .. "hypr-shell.lua")

-- Environment, monitors, input, behaviour, binds, rules, autostart.
require("./conf.d/*")

-- What this machine's hardware needs: written by `othala hardware`, and
-- empty but for a comment on a machine whose GPU needs nothing said about it.
pcall(require, generated .. "hypr-hardware.lua")

-- The monitor layout last saved with `othala display save`, which beats the
-- fallback in conf.d and loses to local.lua.
pcall(require, generated .. "hypr-monitors.lua")

-- The layout nwg-displays saves. It applies nothing itself and waits for
-- Hyprland to reload on the file changing, which needs the file loaded here.
pcall(require, "./monitors.lua")

-- Keyboard, pointer and touchpad settings from the Settings app, written
-- by `othala desktop set`. Loaded after conf.d, so it beats the defaults in
-- 30-input.lua, and before local.lua, which beats it.
pcall(require, generated .. "hypr-input.lua")

-- This machine alone: monitor layout, keyboard layout, per-device tweaks.
-- ~/.config/hypr/local.lua is yours and othala never writes it.
pcall(require, "./local.lua")

-- Appearance: written by `othala preset use` and `othala theme set`. Last, so it wins.
pcall(require, generated .. "hypr-theme.lua")
