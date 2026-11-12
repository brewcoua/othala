-- Editor behaviour. Nothing here names a colour or a font.

local o = vim.opt

-- Numbers and the cursor line, as in the vim config this replaces.
o.number = true
o.relativenumber = true
o.cursorline = true
o.ruler = true
o.signcolumn = "yes"
o.scrolloff = 6
o.sidescrolloff = 8

-- Indentation.
o.expandtab = true
o.shiftwidth = 4
o.softtabstop = 4
o.tabstop = 4
o.smartindent = true

-- Search.
o.ignorecase = true
o.smartcase = true
o.hlsearch = true
o.incsearch = true

-- Splits open where the eye already is.
o.splitright = true
o.splitbelow = true

-- Truecolour, so the theme engine's highlights are exact.
o.termguicolors = true

-- Files and undo.
o.undofile = true
o.swapfile = false
o.backup = false
o.updatetime = 250
o.timeoutlen = 400

-- Spelling: checked on demand, toggled with F11.
o.spelllang = "en"
o.spell = false

-- The system clipboard is the unnamed register.
o.clipboard = "unnamedplus"

o.completeopt = { "menu", "menuone", "noselect" }
o.wrap = false
o.confirm = true
o.mouse = "a"
