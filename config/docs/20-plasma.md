# Plasma

The `plasma` module configures KDE Plasma and adds nothing to it: stock Plasma 6.8 from the
official repositories, a handful of settings in KDE's own file formats, four Global Themes with the
shared panel layout, and the `othala-update.desktop` launcher. The look (colours, fonts, cursor) is
Plasma's: you choose it in System Settings, below. `othala module show plasma` lists the packages.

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

foot, btop and Neovim follow the colour scheme: the `theme` module links the matching
palette whenever Plasma saves its colour scheme. New foot windows take the new palette;
open ones switch only between dark and light. Its README has the details.

Change the wallpaper on its own from the desktop's wallpaper settings. The four themes' wallpapers
are installed with them.

After the packages change in the checkout, reinstall them:

```sh
othala setup --only themes
```

`othala update` does the same while the `plasma` module is enabled. Neither changes the theme in
use. The same step removes the `othala-preset-<name>.desktop` launchers an older Othala generated,
when their content is still exactly what it generated; `othala txn rollback` restores them.

## Secrets

KWallet stores the secrets of every application that uses the `org.freedesktop.secrets` D-Bus
service. `gnome-keyring` provides the same service and can be installed as a dependency
(`proton-vpn-cli` needs the package), so the module links three files that keep it from running:

- `~/.local/share/dbus-1/services/org.freedesktop.secrets.service` starts `ksecretd`, KWallet's
  implementation.
- Empty `gnome-keyring-daemon.socket` and `gnome-keyring-daemon.service` in
  `~/.config/systemd/user` mask the packaged units.

Secrets already in `~/.local/share/keyrings` are not moved; sign in to those applications again.

## The update launcher

`othala-update.desktop` is a static file the module links into `~/.local/share/applications/`. It
runs `othala update` in a terminal (`Exec=othala update`, `Terminal=true`), so the update is in
the application launcher. A machine that had the launcher from an older Othala has a regular file
there: the first `othala link` backs it up and replaces it, as for any conflict
([`02-stow.md`](02-stow.md)).

## Wallpapers

`assets/wallpapers.json` describes the whole collection, each entry a wallhaven id or another
image, with its checksum, its tags and `themes`, the Global Themes that use it (`aurora`,
`daybreak`, `ember`, `nocturne`). SPECS.md §5.1 has the format.

```sh
othala assets fetch          # download what is missing, verify every checksum
othala assets verify         # change nothing, report problems, non-zero exit
othala assets prune          # delete local files no manifest entry describes; asks first
```

`othala setup`'s `themes` step fetches only the four Global Themes' wallpapers; `othala assets
fetch` installs the whole library. Each lands as a KDE wallpaper package, so System Settings'
wallpaper page lists it: `~/.local/share/wallpapers/<id>/metadata.json` (the id, `name` or else the
first two tags title-cased as the title, `attribution` as the author) and
`contents/images/<W>x<H>.<ext>`. An optional `name` sets the title.

A download lands in a `.part` file and moves into place only once its checksum matches, so an
interrupted fetch leaves nothing that looks installed. A local file present but not matching is
never silently replaced: `fetch` stops and says so. A **checksum mismatch is a hard failure**:
the file at the other end is not the file the manifest describes, and deciding which is right
is a person's job.

`prune` deletes data that may exist nowhere else, so it lists every file and asks. With no
terminal to ask, it refuses; `--yes` is how a script means it.

```sh
othala wallpaper add https://wallhaven.cc/w/d8vg3g   # download, record, install; brings wallhaven's tags
othala wallpaper add https://example.com/dune.jpg    # any https image; the id is the file name, or --id
othala wallpaper rm wallhaven-d8vg3g                  # from the manifest and the machine
othala wallpaper tag                                  # wallhaven's tags for every wallhaven entry
othala wallpaper list orange dark                     # installed wallpapers, by id and tag
```

`add`, `rm` and `tag` edit `assets/wallpapers.json`; commit it to keep the change. `rm` refuses a
wallpaper a Global Theme names and one Plasma shows on the desktop or the lock screen. The image is
not analysed: there are no colour names to search by. A wallpaper the manifest describes but the
machine does not have is a warning from `othala doctor`.

Pick a wallpaper per monitor in the desktop's wallpaper settings. `othala display primary <output>`
sets the primary output through `kscreen-doctor` and does nothing else.

`assets/fonts.json` lists the fonts the configuration names, keyed by family name, with `used_for`
recording the slot. Fonts are installed as packages by the `theme` module (labelled "Fonts"), not
fetched.

`othala assets fetch`, `othala wallpaper add` and `othala wallpaper tag` are the only commands
in othala that reach the network.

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
