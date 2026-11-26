# Applying a look

The look changes from the terminal: `othala preset use`, `othala theme set` and `othala scheme set`.
Each resolves the state into `~/.local/state/othala/theme.json`, renders every emitter and runs
the reload hooks, so the change reaches running applications without a restart where the
toolkit allows it. Plasma's own settings (keyboard, pointer, idle, displays, the panels' contents)
are System Settings' and are not covered here: see [20-plasma.md](20-plasma.md).

## Commands

| What | Runs |
|---|---|
| Switch the whole look | `othala preset use <name>` |
| Save the current look | `othala preset save <name>` |
| Delete a preset of yours | `othala preset rm <name>` |
| Pick a scheme | `othala theme set scheme <name>` |
| Copy a scheme to edit | `othala scheme copy <src> <new>` |
| Edit a role of a scheme of yours: a palette key or a `#rrggbb` | `othala scheme set <name> <role> <value>` |
| Delete a scheme of yours | `othala scheme rm <name>` |
| Wallpaper | `othala theme wallpaper <path> [--screen <monitor>]` |
| Wallpaper across screens | `othala theme set wallpaper_mode duplicate\|split` |
| Fonts | `othala theme set fonts.ui\|fonts.mono\|fonts.size <value>` |
| Shape | `othala theme set shape.radius\|gap\|border\|opacity\|blur <value>` |

A preset is a whole look; everything else is an *override* on top of it, written into the
`[overrides…]` sections of `~/.config/othala/local.toml`, so it survives a switch of scheme or
wallpaper until the preset changes. Choosing a shipped preset clears the overrides and takes its
own wallpaper; choosing one of yours brings back what it saved. Shipped presets and schemes are
read-only: save a preset of your own, or copy the scheme.

A scheme set with `othala theme set scheme` is an override too: it pins every preset to it until
a preset is chosen again.

## Where an apply lands, application by application

| Application | Reaches it | When |
|---|---|---|
| Plasma | `plasma-colorscheme` and `kwin-reconfigure` | immediately |
| Wallpaper | `plasma-wallpaper` | immediately |
| tmux | `tmux source-file` on every server | immediately |
| Neovim | `--remote-expr` to each listening instance | immediately |
| Qt applications | the Plasma colour scheme | immediately, where the toolkit listens |
| GTK applications | kde-gtk-config, following Plasma | immediately, where the toolkit listens |
| foot | nothing | next window |
| starship | nothing | next prompt |
| bat | `bat cache --build` | next invocation |
| btop | nothing | next start |
| LibreWolf | nothing | next start |

## Everything is local

A wallpaper appears only if its file is present under `~/.local/share/wallpapers`. No network
call, no install step, no spinner on switch: `othala assets fetch` is the one place that
downloads.
