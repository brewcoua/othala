-- Fallback for any output othala has not been told about: use the preferred
-- mode, place it to the right of the last one, and let Hyprland pick a scale.
--
-- A real monitor layout is a fact about one machine, not about this
-- repository. Put hl.monitor() calls for this machine in
-- ~/.config/hypr/local.lua, which is untracked and loaded after this file.

hl.monitor({
    output = "",
    mode = "preferred",
    position = "auto",
    scale = "auto",
})
