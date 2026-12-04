# theme

Inter, JetBrains Mono Nerd Font, and Noto CJK fonts for desktop apps and terminals, and the foot, btop, mpv and Neovim palettes that follow the Plasma colour scheme.

`~/.local/share/othala-theme/` holds one palette per Othala colour scheme: `OthalaNocturne`
(Aurora and Nocturne), `OthalaEmber` and `OthalaDaybreak`. `othala-theme-sync.service` runs
`~/.local/libexec/othala-theme-sync` at login, and `othala-theme-sync.path` runs it again
whenever Plasma rewrites `~/.config/kdeglobals` or `~/.config/kdedefaults/kdeglobals`. It reads
`[General] ColorScheme` with `kreadconfig6` and links the matching palette:

| App | Link | Read |
|---|---|---|
| foot | `~/.local/state/othala/theme/foot.ini` | by `include=` in `foot.ini`, when a window opens |
| mpv | `~/.local/state/othala/theme/mpv.conf` | by `include=` in `mpv.conf`, at startup |
| Neovim | `~/.local/state/othala/theme/nvim.lua` | by `lua/theme.lua`, at startup or `:OthalaTheme` |
| btop | `~/.config/btop/themes/othala-current.theme` | when `othala-current` is the selected theme |

An open foot window switches between the dark and light palettes it loaded at start: changing to
or from Daybreak recolours it, while Ember to Nocturne shows in new windows. A running btop, mpv
or Neovim keeps its palette until restarted. A scheme that is not Othala's, or a machine without
Plasma, keeps the last palette and starts on Nocturne.

On a machine where the module was already enabled, link it again and start the service once:

```sh
othala link theme
othala module enable theme
othala module start theme
```

`othala module show theme` lists what it installs and links.
