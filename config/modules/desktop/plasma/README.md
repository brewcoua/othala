# plasma

The KDE Plasma session: KWin settings, keybinds and window rules, four Global Themes with the shared panel layout, and the applications the session uses.

- [Plasma: the settings, binds and Global Themes](../../../docs/20-plasma.md)
- [The symlink layer: Module layout](../../../docs/02-stow.md#module-layout)

`othala module show plasma` lists what it installs and links. The module merges KConfig fragments into `~/.config`, installs the Global Themes from `look-and-feel/`, links the static `othala-update.desktop` launcher, and makes KWallet the secrets service instead of `gnome-keyring`.
