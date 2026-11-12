# Neovim

The Neovim configuration is hand-written Lua on top of
[lazy.nvim](https://github.com/folke/lazy.nvim). No distribution — no LazyVim, no AstroNvim, no
kickstart fork. The reason is the same one that
drives the rest of othala: a distribution owns the structure, and every deviation from it becomes a
fight. Nine plugin specs and four core files are small enough to read end to end, which means a
surprising behaviour can always be traced to a line someone wrote on purpose.

The config is the `nvim` module's `home/` (`modules/tools/nvim/home/.config/nvim/`) in the *hybrid* category: everything is
hand-written except the colours, which arrive from the active theme through a generated Lua file.

## Layout

```
modules/tools/nvim/home/.config/nvim/
├── init.lua                  # leader keys, lazy.nvim bootstrap, plugin import, theme setup
├── lazy-lock.json            # committed: the exact plugin revisions a reset restores
└── lua/
    ├── core/
    │   ├── options.lua       # vim.opt
    │   ├── keymaps.lua       # mappings that need no plugin
    │   └── autocmds.lua      # the four autocommands worth having
    ├── theme.lua              # applies the generated othala theme
    └── plugins/
        ├── lsp.lua           # nvim-lspconfig + server list
        ├── completion.lua    # nvim-cmp + LuaSnip
        ├── treesitter.lua    # nvim-treesitter
        ├── ui.lua            # lualine, nvim-tree, colorizer
        ├── git.lua           # gitsigns
        └── editor.lua        # fzf-lua
```

`init.lua` runs in a fixed order, and the order matters:

1. `vim.g.mapleader = " "` and `vim.g.maplocalleader = ","` — **before** lazy.nvim, because plugin
   specs register `<leader>` mappings at load time and would otherwise capture the old leader.
2. Bootstrap lazy.nvim by cloning it into `vim.fn.stdpath("data")` when missing, with
   `--filter=blob:none --branch=stable` so a cold start downloads a shallow checkout of the
   release branch rather than the full history of the default branch.
3. `require("core.options")`, `require("core.keymaps")`, `require("core.autocmds")`.
4. `require("lazy").setup({ import = "plugins" }, …)`.
5. `require("theme").setup()` — **last**, so it runs after every plugin has had its say about
   highlight groups.

lazy.nvim is configured with `checker.enabled = false`: nothing phones home for updates on
startup. Plugins move when `lazy-lock.json` is deliberately updated and committed, never because a
morning `nvim` decided to. The lockfile is tracked precisely so a fresh machine reproduces the
plugin set that was last known to work.

The stock plugins `gzip`, `tarPlugin`, `tohtml`, `tutor`, `zipPlugin` and `netrwPlugin` are
disabled through `performance.rtp.disabled_plugins`. `netrwPlugin` is the load-bearing one — with
netrw still installed it races nvim-tree for the `:edit <directory>` handler.

## Options

`lua/core/options.lua` is the whole of `vim.opt`. The settings that are choices rather than
defaults-with-extra-steps:

| Option | Value | Why |
|---|---|---|
| `number`, `relativenumber` | both on | relative for `5j`-style motions, absolute on the cursor line so `:42` is still easy |
| `cursorline` | on | the theme draws it, so it costs nothing visually |
| `scrolloff` | `6` | keeps context under the cursor without the jumpiness of a larger value |
| `expandtab`, `shiftwidth`/`tabstop`/`softtabstop` | `4` | matches `shfmt -i 4` and the repo's shell style; per-language overrides come from the formatter, not from Neovim |
| `ignorecase` + `smartcase` | on | lowercase searches are case-insensitive, a capital makes the search exact |
| `splitright`, `splitbelow` | on | new splits appear where the eye already is |
| `termguicolors` | on | required: the theme's colours are 24-bit hex |
| `undofile` | on | undo survives closing the buffer; the history lives under `XDG_STATE_HOME` |
| `swapfile` | off | with `undofile` on and files under git, the swap prompts are pure noise |
| `updatetime` | `250` | gitsigns and diagnostics feel immediate instead of lagging |
| `timeoutlen` | `400` | short enough that `<leader>` chords do not feel sticky |
| `spelllang` | `en` | with spell itself off by default, toggled by `<F11>` |
| `clipboard` | `unnamedplus` | yank goes to the Wayland clipboard |
| `wrap` | off | code does not wrap; prose turns it back on per-filetype (see autocmds) |
| `mouse` | `a` | resizing splits by drag is worth more than purity |

## Keymaps

`lua/core/keymaps.lua` holds only mappings that work with no plugin loaded, so the file stays
meaningful even if every plugin is disabled.

| Keys | Mode | Action |
|---|---|---|
| `<C-h>` `<C-j>` `<C-k>` `<C-l>` | normal | move focus between windows — deliberately the same directions as the Hyprland binds in [20-hyprland.md](20-hyprland.md) |
| `<Esc>` | normal | `:nohlsearch` — clears the search highlight without a dedicated chord |
| `n` / `N` | normal | `nzzzv` / `Nzzzv` — recentre and reopen folds on every search hit |
| `J` / `K` | visual | move the selection down / up, re-indenting as it goes |
| `<C-c>` | visual | copy the selection to the `+` register |
| `<leader>bd` | normal | `:bdelete` |
| `[b` / `]b` | normal | previous / next buffer |
| `<leader>e` | normal | open the diagnostic for the line in a float |
| `<leader>q` | normal | send buffer diagnostics to the location list |
| `<F11>` | normal, insert | toggle `spell` — the same key in both modes, because the mistake that makes you want it is usually mid-sentence |

## Autocommands

Four, in `lua/core/autocmds.lua`. Each exists because its absence is annoying in a specific way:

- **Yank flash** — `TextYankPost` highlights the yanked region for 150 ms. The only feedback that a
  yank in a large visual selection actually took.
- **Restore cursor position** — `BufReadPost` jumps to the last position stored in the mark,
  guarded against a mark pointing past the end of a file that shrank since.
- **Create parent directories on write** — `BufWritePre` runs `mkdir -p` on the file's directory,
  so `:e src/new/thing.rs` followed by `:w` works instead of failing with `E212`.
- **Prose mode** — for `markdown`, `gitcommit` and `text`, turn on `wrap`, `linebreak` and `spell`.
  This is why `wrap` is off globally: it is wrong for code and right for the files where you are
  writing sentences.

## Plugins

Nine plugins plus their dependencies. Every one is either something Neovim has no answer for, or
replaces a thing whose default is genuinely worse.

| Plugin | Role |
|---|---|
| `nvim-lspconfig` | server configurations and the `LspAttach` keymaps |
| `nvim-cmp` | completion, with `cmp-nvim-lsp`, `cmp-buffer`, `cmp-path`, `cmp_luasnip` |
| `LuaSnip` | snippet expansion behind cmp |
| `nvim-treesitter` | syntax, indent and text objects |
| `lualine.nvim` | statusline, with `nvim-web-devicons` |
| `nvim-tree.lua` | file tree |
| `fzf-lua` | fuzzy finder over files, grep, buffers and helptags |
| `gitsigns.nvim` | signs, hunk navigation, staging, blame |
| `nvim-colorizer.lua` | renders colour literals inline |

`nvim-colorizer` is configured with `user_default_options = { names = false, css = true }`.
Disabling `names` matters when editing this repository: with names on, the word `base` in an
emitter or a scheme file gets painted as the X11 colour, and role names are exactly the vocabulary
othala uses everywhere.

## LSP

`lua/plugins/lsp.lua` configures eleven servers:

`bashls`, `clangd`, `gopls`, `jsonls`, `lua_ls`, `pyright`, `rust_analyzer`, `svelte`, `taplo`,
`ts_ls`, `yamlls`.

**Language servers are system packages, not something Neovim installs.** There is no Mason, no
`:LspInstall`, no second package manager living inside the editor. Servers come from `pacman`
through the `nvim` module's `install` recipe, for the same reason zsh plugins come from `pacman` rather than a
plugin manager: one upgrade path, one place to look when a version is wrong, and nothing that
needs network access on first launch.

The consequence, stated plainly because it looks like a bug the first time: **a server that is not
installed simply never attaches.** No error, no popup. If completion is dead in a Python file,
check `pyright` is installed before suspecting the config.

Two configuration layers:

- `vim.lsp.config("*", …)` attaches the cmp capabilities to every server, so completion works for
  a new server the moment its name is added to the list.
- `lua_ls` additionally gets LuaJIT runtime settings, so `vim` is a known global and the Neovim
  runtime is on its library path. Without it, every line of this config lights up with
  `undefined global vim`.

Diagnostics are configured with `severity_sort` (the worst problem on a line wins the sign),
rounded floats that show the source, a `●` virtual-text prefix, and the sign set `✘ ▲ » ⚑` for
error / warn / info / hint.

`LspAttach` maps, set per-buffer so they only exist where a server is actually running:

| Keys | Action |
|---|---|
| `gd` | go to definition |
| `gD` | go to declaration |
| `gi` | go to implementation |
| `gr` | references |
| `K` | hover |
| `<leader>rn` | rename |
| `<leader>ca` | code action |
| `<leader>cf` | format buffer |

## Finding things

`fzf-lua` rather than Telescope: it shells out to the `fzf` binary that is already installed for
the shell, which makes it fast on a cold start and means the matching behaves the same in the
editor as in `Ctrl-R`.

| Keys | Action |
|---|---|
| `;` | files — a single unshifted key, because it is the most-pressed mapping in the config |
| `<leader>/` | live grep across the project |
| `<leader>fb` | buffers |
| `<leader>fh` | helptags |
| `<leader>fr` | resume the last picker, with its query intact |
| `<C-n>` | toggle nvim-tree |

## Git

`gitsigns.nvim` only. Diffs and blame come from the terminal and from lazygit-free habit; what an
editor adds is per-hunk work while the cursor is already there.

| Keys | Action |
|---|---|
| `]h` / `[h` | next / previous hunk |
| `<leader>hp` | preview the hunk |
| `<leader>hs` | stage the hunk |
| `<leader>hr` | reset the hunk |
| `<leader>hb` | blame the line, full commit message |

## How the theme reaches Neovim

The `nvim` emitter writes a Lua file into `~/.local/state/othala/generated/`, containing the resolved
palette as a plain table — role names to hex strings, plus the sixteen terminal slots. It is data,
not code that sets highlights.

`lua/theme.lua` reads it and does the highlighting:

- `M.apply()` loads the generated table, defines the highlight groups from it, and sets
  `vim.g.terminal_color_0` through `terminal_color_15` so `:terminal` matches foot.
- `:OthalaTheme` re-reads it in a running Neovim and warns if no generated theme exists yet.
- A `ColorScheme` autocommand re-applies the theme whenever anything sets a colorscheme. This is
  the piece that took a debugging session to find: plugins that define highlights lazily — on
  their first load, well after startup — would otherwise overwrite the theme and leave one window
  in default colours. Re-applying on `ColorScheme` means the theme always wins.
- `M.setup()` registers the command and the autocommand, then calls `M.apply()` once.

Because the file is read at startup and on command, a running Neovim picks up a theme switch
without restarting: `othala preset use <name>` rewrites the generated file, and the reload hook in
The emitter sends `:OthalaTheme` to every listening instance through `--remote-expr`. A Neovim
that was not listening on a socket picks the new theme up the next time it starts.

No colorscheme plugin is installed. There is nothing for tokyonight or catppuccin to do here —
the theme *is* the colorscheme, and adding one would mean two sources of truth for every highlight
group.

## Adding a language

1. Install the server (`pacman -S <server>`), and add it to the `nvim` module's `install` recipe in `module.json` so a reset gets it.
2. Add its lspconfig name to the server list in `lua/plugins/lsp.lua`.
3. If it needs settings beyond the defaults, add a `vim.lsp.config("<name>", …)` block next to the
   `lua_ls` one.
4. Treesitter grammars install on demand; add the language to `ensure_installed` in
   `lua/plugins/treesitter.lua` only if you want it present after a cold reset.

Nothing in `theme.lua` or the emitters needs touching — a new filetype inherits the theme through
the same highlight groups as everything else.
