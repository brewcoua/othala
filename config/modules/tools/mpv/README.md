# mpv

mpv with the uosc interface.

`~/.config/mpv/mpv.conf` sets the default font and controls. Its colours come
from `~/.local/state/othala/theme/mpv.conf`, which the `theme` module points at
the palette of the Plasma colour scheme. To reuse an earlier appearance, copy
its `mpv.conf` fragment from `~/.local/state/othala/generated/` to
`~/.config/mpv/appearance.conf` and pass
`--include=~/.config/mpv/appearance.conf` when opening a file.

- [The symlink layer: Three categories](../../../docs/02-stow.md#three-categories)

`othala module show mpv` lists what it installs and links.
