-- Interface. Replaces lightline; colours come from lua/theme.lua, so nothing
-- here names one.

return {
    {
        "nvim-lualine/lualine.nvim",
        event = "VeryLazy",
        dependencies = { "nvim-tree/nvim-web-devicons" },
        opts = {
            options = {
                theme = "auto",
                globalstatus = true,
                section_separators = "",
                component_separators = "|",
            },
            sections = {
                lualine_a = { "mode" },
                lualine_b = { "branch", "diff", "diagnostics" },
                lualine_c = { { "filename", path = 1 } },
                lualine_x = { "filetype" },
                lualine_y = { "progress" },
                lualine_z = { "location" },
            },
        },
    },
    {
        -- Shows #rrggbb and friends in the colour they name, which is useful
        -- when editing schemes.
        "catgoose/nvim-colorizer.lua",
        event = "BufReadPre",
        opts = { user_default_options = { names = false, css = true } },
    },
}
