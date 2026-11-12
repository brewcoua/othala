-- Environment for every process Hyprland starts.

hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")

-- Wayland-native by preference, XWayland as the fallback.
hl.env("QT_QPA_PLATFORM", "wayland;xcb")

-- Qt takes its palette from the qt6ct platform theme, which othala generates
-- (SPECS.md §3.5). The variable names exactly one plugin, and a Qt 5
-- application cannot load a Qt 6 one, so Qt 5 keeps the system default unless
-- it is launched with QT_QPA_PLATFORMTHEME=qt5ct; its palette is written too.
hl.env("QT_QPA_PLATFORMTHEME", "qt6ct")
hl.env("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1")
hl.env("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
hl.env("MOZ_ENABLE_WAYLAND", "1")
hl.env("ELECTRON_OZONE_PLATFORM_HINT", "auto")

-- Java windows draw blank under a reparenting-less compositor without this.
hl.env("_JAVA_AWT_WM_NONREPARENTING", "1")
