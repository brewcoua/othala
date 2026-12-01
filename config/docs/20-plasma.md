# Plasma

The `plasma` module configures KDE Plasma and adds nothing to it: stock Plasma 6.8 from the
official repositories, a handful of settings in KDE's own file formats, and a layout package for the
panels. The look (colours, fonts, cursor) comes from the theme ([`10-themes.md`](10-themes.md)); the
`kde` emitter writes the colour schemes and merges the fonts, icon theme and cursor into
`kdeglobals` and `kcminputrc`. `othala module show plasma` lists the packages.

## What the module sets

`modules/desktop/plasma/merge/.config/` holds KConfig fragments. `othala link` merges each into the
file of the same name in `~/.config`: it sets the keys listed and keeps every other key, comment
and blank line.

| File | Sets |
|---|---|
| `kwinrc` | Five virtual desktops in one row, night light (5700 K by day, 3200 K at night), animation speed factor `0.5`, and the stock effect set pinned: blur, overview, slide, tile editor and window view on; fall apart, glide, magic lamp and wobbly windows off |
| `kglobalshortcutsrc` | The binds below |
| `kwinrulesrc` | Four window rules, all named `othala-*`: centre `pavucontrol`, centre authentication prompts, centre portal file pickers, and keep the screen-sharing indicator from taking focus |
| `ksmserverrc` | Start with an empty session instead of restoring the last one |
| `klipperrc` | Clipboard history of 100 items |
| `plasmanotifyrc` | Notification popups at the top right |
| `breezerc` | Rounded window corners |

Everything not listed is whatever System Settings says. Keyboard layout, pointer, touchpad,
idle and screen locking are per machine and belong to System Settings; othala has no command for
them.

## Binds

`Meta` is the Super key. Plasma binds the keys below.
`Meta+Q` in the stock set opens the activity switcher; it is moved off so it can close windows.

| Bind | Action |
|---|---|
| `Meta+Return` | KRunner (also `Alt+Space`) |
| `Meta+Shift+Return` | foot |
| `Meta+Q` | Close the window |
| `Meta+F` | Fullscreen |
| `Meta+C` | Centre the window |
| `Meta+H/J/K/L` | Focus the window to the left, below, above, to the right |
| `Meta+Shift+H/J/K/L` | Move the window to the next screen in that direction |
| `Meta+1` to `Meta+5` | Switch to desktop 1 to 5 |
| `Meta+Shift+1` to `Meta+Shift+5` | Move the window to desktop 1 to 5 |
| `Meta+Tab`, `Meta+Shift+Tab` | Next, previous desktop |
| `Alt+Tab`, `Alt+Shift+Tab` | Walk through windows |
| `Meta+Space` | Walk through windows, alternative |
| `Meta+Esc` | Lock the session |
| `Meta+Shift+E`, `Ctrl+Alt+Del` | Log out dialog |

`Meta+1` to `Meta+9` no longer activate task manager entries, since the desktops use them.

Left as Plasma's own: `Meta+arrows` (Quick Tile, below), `Meta+Alt+arrows` (focus), `Meta+V` (clipboard history) and `Print` (Spectacle).

An application's bind sits under its desktop file's id, `[services][foot.desktop]`, the way
System Settings writes one. Groups, the scratchpad and the resize mode have no stock equivalent and are dropped.

Edits to `kglobalshortcutsrc` apply at the next login. Log out and back in after a `link` that changed it.

## Floating and tiling

Windows float by default; nothing is configured for it. Tiling is per window, on demand, with
KWin's stock features:

- **Quick Tile:** `Meta+arrows` snaps the active window to a half or a quarter of the screen.
- **Custom Tiling:** `Meta+T` opens the tile editor to draw a layout for the screen. Hold `Shift`
  while dragging a window to drop it into a tile.

## Global Themes

`othala setup` installs four Global Themes: Aurora, Daybreak, Ember and Nocturne. Each pairs a
colour scheme with a wallpaper and carries the shared panel layout. Setup only installs them;
choose one in **System Settings → Global Theme**.

To take the colours and keep your panels, open **Choose what to apply**, tick **Colors** and leave
**Desktop layout** unticked. Ticking **Desktop layout** replaces the current panels and widgets,
including any added by hand, with Othala's: one floating panel, 32 px high, at the top of the
primary screen. From left to right: the application launcher, the system tray, the task manager,
the clock centred between two spacers, the pager, and lock, switch user and shut down.

Change the wallpaper on its own from the desktop's wallpaper settings. The four themes' wallpapers
are installed with them.

After the packages change in the checkout, reinstall them:

```sh
othala setup --only themes
```

`othala update` does the same while the `plasma` module is enabled. Neither changes the theme in
use.

## A merged key reverts

othala sets the keys it lists at every `othala link`. A key changed in System Settings that a
fragment also sets goes back to the fragment's value at the next link. `othala diff` shows the
pending merge, and `othala doctor` warns about it under links.

To keep your value, change it in the fragment under `modules/desktop/plasma/merge/.config/`, or
remove the key there. The next `othala link` then leaves it alone.

`kwinrulesrc` is stricter: othala owns its `[General] Order` key, so a window rule added in
System Settings is dropped from the list at the next link. Add the rule to the fragment instead,
named `othala-*`, and list it in `Order=`. KWin 6 converts the older `rules=` and `count=`
to `Order=` when it saves the file, so the fragment uses `Order=`.
