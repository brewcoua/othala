-- Finding and moving around.

return {
    {
        "ibhagwan/fzf-lua",
        cmd = "FzfLua",
        keys = {
            -- `;` opened the finder in the vim config this replaces.
            { ";", "<cmd>FzfLua files<cr>", desc = "Find files" },
            { "<leader>/", "<cmd>FzfLua live_grep<cr>", desc = "Grep" },
            { "<leader>fb", "<cmd>FzfLua buffers<cr>", desc = "Buffers" },
            { "<leader>fh", "<cmd>FzfLua helptags<cr>", desc = "Help" },
            { "<leader>fr", "<cmd>FzfLua resume<cr>", desc = "Resume last search" },
        },
        opts = {
            winopts = { height = 0.85, width = 0.85, preview = { layout = "vertical" } },
        },
    },
    {
        "nvim-tree/nvim-tree.lua",
        cmd = { "NvimTreeToggle", "NvimTreeFindFile" },
        keys = {
            { "<C-n>", "<cmd>NvimTreeToggle<cr>", desc = "Toggle file tree" },
        },
        opts = {
            view = { width = 32 },
            renderer = { group_empty = true },
            filters = { dotfiles = false, custom = { "^.git$" } },
        },
    },
}
