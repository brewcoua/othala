-- Started with the session. The bar, launcher and notification daemon are
-- the shell backend's business (its profile.json, in the shell
-- repository), not this file's.

hl.on("hyprland.start", function()
    -- Portals and anything started by systemd --user need the Wayland
    -- display in their environment. Redundant under uwsm, harmless with it.
    hl.exec_cmd("dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP")

    -- Wallpaper. Its configuration is written by the theme engine, so this
    -- starts with whatever theme was applied last.
    hl.exec_cmd("hyprpaper")

    -- Idle and lock
    hl.exec_cmd("hypridle")

    -- Authentication prompts for anything asking polkit for privileges
    hl.exec_cmd("systemctl --user start hyprpolkitagent.service")

    -- Clipboard history, read by the shell's clipboard panel
    hl.exec_cmd("wl-paste --watch cliphist store")
end)
