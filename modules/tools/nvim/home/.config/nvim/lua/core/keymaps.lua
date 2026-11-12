-- Keymaps. The habits from the previous init.vim are kept deliberately:
-- `;` opens the file finder, <C-h/j/k/l> moves between windows, F11 toggles
-- spell checking.

local map = vim.keymap.set

-- Windows.
map("n", "<C-h>", "<C-w>h", { desc = "Window left" })
map("n", "<C-j>", "<C-w>j", { desc = "Window down" })
map("n", "<C-k>", "<C-w>k", { desc = "Window up" })
map("n", "<C-l>", "<C-w>l", { desc = "Window right" })

-- Spell checking.
map("n", "<F11>", "<cmd>set spell!<cr>", { desc = "Toggle spell" })
map("i", "<F11>", "<C-o><cmd>set spell!<cr>", { desc = "Toggle spell" })

-- Copy the visual selection to the system clipboard explicitly. clipboard is
-- already unnamedplus, so this is muscle memory rather than necessity.
map("v", "<C-c>", '"+y', { desc = "Copy to clipboard" })

-- Clear search highlight.
map("n", "<Esc>", "<cmd>nohlsearch<cr>", { desc = "Clear search highlight" })

-- Buffers.
map("n", "<leader>bd", "<cmd>bdelete<cr>", { desc = "Delete buffer" })
map("n", "[b", "<cmd>bprevious<cr>", { desc = "Previous buffer" })
map("n", "]b", "<cmd>bnext<cr>", { desc = "Next buffer" })

-- Keep the cursor centred when paging through search results.
map("n", "n", "nzzzv")
map("n", "N", "Nzzzv")

-- Move the selection.
map("v", "J", ":m '>+1<cr>gv=gv", { desc = "Move selection down" })
map("v", "K", ":m '<-2<cr>gv=gv", { desc = "Move selection up" })

-- Diagnostics.
map("n", "<leader>e", vim.diagnostic.open_float, { desc = "Line diagnostics" })
map("n", "<leader>q", vim.diagnostic.setloclist, { desc = "Diagnostics to loclist" })
