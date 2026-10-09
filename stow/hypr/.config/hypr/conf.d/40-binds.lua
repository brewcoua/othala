-- Keybinds, carried over from the Sway configuration this replaces: Mod4,
-- vim directions, workspaces 1 to 10, a scratchpad and a resize mode.
--
-- Programs come from the `othala` table in hyprland.lua so that a shell
-- backend can supply its own launcher without this file changing.

local mod = "SUPER"

-- Programs
hl.bind(mod .. " + SHIFT + Return", hl.dsp.exec_cmd(othala.terminal))
hl.bind(mod .. " + Return", hl.dsp.exec_cmd(othala.menu))
hl.bind(mod .. " + escape", hl.dsp.exec_cmd(othala.lock))
hl.bind(mod .. " + n", hl.dsp.exec_cmd(othala.screenshot))

-- Session. With a shell backend installed, SHIFT+e opens its menu, which can
-- still log out; without one it logs out directly.
hl.bind(mod .. " + q", hl.dsp.window.close())
hl.bind(mod .. " + SHIFT + c", hl.dsp.exec_cmd("hyprctl reload"))
if othala.session ~= "" then
    hl.bind(mod .. " + SHIFT + e", hl.dsp.exec_cmd(othala.session))
else
    hl.bind(mod .. " + SHIFT + e", hl.dsp.exit())
end
if othala.notifications ~= "" then
    hl.bind(mod .. " + SHIFT + n", hl.dsp.exec_cmd(othala.notifications))
end

-- The Settings app, ᛟ for othala. Only a shell backend has one: changing the
-- look from a terminal is `othala theme set` and `othala preset use`.
if othala.settings ~= "" then
    hl.bind(mod .. " + o", hl.dsp.exec_cmd(othala.settings))
end

-- Quick settings: networks, Bluetooth, audio devices, displays. A shell
-- backend's, like the Settings app. On a or on the key left of 1.
if othala.utilities ~= "" then
    hl.bind(mod .. " + a", hl.dsp.exec_cmd(othala.utilities))
    hl.bind(mod .. " + grave", hl.dsp.exec_cmd(othala.utilities))
end

-- Clipboard history, at the pointer. A shell backend's too.
if othala.clipboard ~= "" then
    hl.bind(mod .. " + v", hl.dsp.exec_cmd(othala.clipboard))
end

-- Screenshots and recordings, picked on screen; Print again stops a
-- recording. SUPER+n stays the quick region-to-clipboard shot that works
-- without a shell.
if othala.capture ~= "" then
    hl.bind("Print", hl.dsp.exec_cmd(othala.capture))
end

-- Focus and move, home row and arrows alike
local directions = {
    h = "left",
    j = "down",
    k = "up",
    l = "right",
    left = "left",
    down = "down",
    up = "up",
    right = "right",
}
for key, direction in pairs(directions) do
    hl.bind(mod .. " + " .. key, hl.dsp.focus({ direction = direction }))
    hl.bind(mod .. " + SHIFT + " .. key, hl.dsp.window.move({ direction = direction }))
end

-- Workspaces 1 to 10, with 10 on the 0 key
for i = 1, 10 do
    local key = i % 10
    hl.bind(mod .. " + " .. key, hl.dsp.focus({ workspace = i }))
    hl.bind(mod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = i }))
end
hl.bind(mod .. " + tab", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mod .. " + SHIFT + tab", hl.dsp.focus({ workspace = "e-1" }))

-- Layout
hl.bind(mod .. " + f", hl.dsp.window.fullscreen({ action = "toggle" }))
hl.bind(mod .. " + SHIFT + space", hl.dsp.window.float({ action = "toggle" }))
hl.bind(mod .. " + space", hl.dsp.window.cycle_next())
hl.bind(mod .. " + e", hl.dsp.layout("togglesplit"))
hl.bind(mod .. " + p", hl.dsp.window.pseudo({ action = "toggle" }))
hl.bind(mod .. " + c", hl.dsp.window.center())

-- Groups, which is what Sway called tabbed containers
hl.bind(mod .. " + w", hl.dsp.group.toggle())
hl.bind(mod .. " + bracketleft", hl.dsp.group.prev())
hl.bind(mod .. " + bracketright", hl.dsp.group.next())

-- Scratchpad
hl.bind(mod .. " + t", hl.dsp.workspace.toggle_special("scratch"))
hl.bind(mod .. " + SHIFT + t", hl.dsp.window.move({ workspace = "special:scratch" }))

-- Mouse
hl.bind(mod .. " + mouse:272", hl.dsp.window.drag(), { mouse = true })
hl.bind(mod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })
hl.bind(mod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mod .. " + mouse_up", hl.dsp.focus({ workspace = "e-1" }))

-- Resize mode, 40px a step as in Sway. escape or Return leaves it.
hl.bind(mod .. " + r", hl.dsp.submap("resize"))
hl.define_submap("resize", function()
    local step = 40
    local moves = {
        h = { -step, 0 },
        j = { 0, step },
        k = { 0, -step },
        l = { step, 0 },
        left = { -step, 0 },
        down = { 0, step },
        up = { 0, -step },
        right = { step, 0 },
    }
    for key, delta in pairs(moves) do
        hl.bind(key, hl.dsp.window.resize({ x = delta[1], y = delta[2], relative = true }), { repeating = true })
    end
    hl.bind("escape", hl.dsp.submap("reset"))
    hl.bind("Return", hl.dsp.submap("reset"))
end)

-- Audio, brightness and media, all of them usable while locked. The commands
-- come from the othala table so that a shell backend can route them through
-- its own on-screen display (`programs` in its profile.json).
hl.bind("XF86AudioRaiseVolume", hl.dsp.exec_cmd(othala.volume_up), { locked = true, repeating = true })
hl.bind("XF86AudioLowerVolume", hl.dsp.exec_cmd(othala.volume_down), { locked = true, repeating = true })
hl.bind("XF86AudioMute", hl.dsp.exec_cmd(othala.mute), { locked = true })
hl.bind("XF86AudioMicMute", hl.dsp.exec_cmd(othala.mic_mute), { locked = true })
hl.bind("XF86MonBrightnessUp", hl.dsp.exec_cmd(othala.brightness_up), { locked = true, repeating = true })
hl.bind("XF86MonBrightnessDown", hl.dsp.exec_cmd(othala.brightness_down), { locked = true, repeating = true })
hl.bind("XF86AudioPlay", hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPause", hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioNext", hl.dsp.exec_cmd("playerctl next"), { locked = true })
hl.bind("XF86AudioPrev", hl.dsp.exec_cmd("playerctl previous"), { locked = true })
