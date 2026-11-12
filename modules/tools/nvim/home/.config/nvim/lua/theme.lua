-- Colour, supplied by the theme engine.
--
-- othala writes ~/.local/state/othala/generated/theme.lua when a theme is
-- applied (SPECS.md §3.5). That file returns:
--
--   return {
--     variant = "dark",              -- "dark" or "light"
--     roles = {                      -- every role in SPECS.md §3.2
--       base = "#101014", surface = "#16161c", ...,
--       ansi0 = "#101014", ..., ansi15 = "#f4f4f8",
--     },
--   }
--
-- Until it exists, Neovim keeps its built-in colours: this file applies
-- nothing and reports nothing. `:OthalaTheme` re-reads it, which is what the
-- reload hook sends to each listening instance.

local M = {}

local function fragment_path()
    local state = vim.env.XDG_STATE_HOME
    if not state or state == "" then
        state = vim.env.HOME .. "/.local/state"
    end
    return state .. "/othala/generated/theme.lua"
end

function M.read()
    local path = fragment_path()
    if vim.fn.filereadable(path) ~= 1 then
        return nil
    end
    local ok, theme = pcall(dofile, path)
    if not ok then
        vim.notify("othala: could not read " .. path .. ": " .. tostring(theme), vim.log.levels.WARN)
        return nil
    end
    if type(theme) ~= "table" or type(theme.roles) ~= "table" then
        vim.notify("othala: " .. path .. " did not return a theme table", vim.log.levels.WARN)
        return nil
    end
    return theme
end

-- Role to highlight group. Anything not listed keeps the colours of the
-- colourscheme underneath.
local function highlights(r)
    return {
        Normal = { fg = r.on_surface, bg = r.base },
        NormalFloat = { fg = r.on_surface, bg = r.surface },
        FloatBorder = { fg = r.border, bg = r.surface },
        FloatTitle = { fg = r.primary, bg = r.surface, bold = true },
        CursorLine = { bg = r.surface },
        CursorLineNr = { fg = r.primary, bold = true },
        LineNr = { fg = r.on_surface_dim },
        SignColumn = { bg = r.base },
        WinSeparator = { fg = r.border },
        Visual = { bg = r.overlay },
        Search = { fg = r.on_primary, bg = r.accent },
        IncSearch = { fg = r.on_primary, bg = r.primary },
        MatchParen = { fg = r.accent, bold = true },
        Comment = { fg = r.on_surface_dim, italic = true },
        Pmenu = { fg = r.on_surface, bg = r.surface },
        PmenuSel = { fg = r.on_primary, bg = r.primary },
        PmenuSbar = { bg = r.surface_alt },
        PmenuThumb = { bg = r.overlay },
        StatusLine = { fg = r.on_surface, bg = r.surface },
        StatusLineNC = { fg = r.on_surface_dim, bg = r.surface },
        TabLine = { fg = r.on_surface_dim, bg = r.surface },
        TabLineSel = { fg = r.on_primary, bg = r.primary },
        TabLineFill = { bg = r.base },
        Title = { fg = r.primary, bold = true },
        Directory = { fg = r.primary },
        Question = { fg = r.success },
        MoreMsg = { fg = r.success },
        ErrorMsg = { fg = r.error },
        WarningMsg = { fg = r.warning },

        DiagnosticError = { fg = r.error },
        DiagnosticWarn = { fg = r.warning },
        DiagnosticInfo = { fg = r.secondary },
        DiagnosticHint = { fg = r.tertiary },
        DiagnosticUnderlineError = { sp = r.error, undercurl = true },
        DiagnosticUnderlineWarn = { sp = r.warning, undercurl = true },
        DiagnosticUnderlineInfo = { sp = r.secondary, undercurl = true },
        DiagnosticUnderlineHint = { sp = r.tertiary, undercurl = true },

        DiffAdd = { fg = r.success },
        DiffChange = { fg = r.warning },
        DiffDelete = { fg = r.error },
        DiffText = { fg = r.accent, bold = true },

        ["@keyword"] = { fg = r.primary },
        ["@function"] = { fg = r.secondary },
        ["@string"] = { fg = r.success },
        ["@number"] = { fg = r.tertiary },
        ["@type"] = { fg = r.accent },
        ["@comment"] = { fg = r.on_surface_dim, italic = true },
        ["@variable"] = { fg = r.on_surface },
        ["@constant"] = { fg = r.tertiary },
    }
end

function M.apply(theme)
    theme = theme or M.read()
    if not theme then
        return false
    end

    local roles = theme.roles
    vim.o.background = theme.variant == "light" and "light" or "dark"

    for group, spec in pairs(highlights(roles)) do
        -- A role the scheme does not define leaves that attribute unset
        -- rather than erroring.
        vim.api.nvim_set_hl(0, group, spec)
    end

    for i = 0, 15 do
        local colour = roles["ansi" .. i]
        if colour then
            vim.g["terminal_color_" .. i] = colour
        end
    end

    return true
end

function M.setup()
    vim.api.nvim_create_user_command("OthalaTheme", function()
        if not M.apply() then
            vim.notify("othala: no generated theme to apply", vim.log.levels.WARN)
        end
    end, { desc = "Re-read the active othala theme" })

    -- Plugins that set highlights late must not win over the theme.
    vim.api.nvim_create_autocmd("ColorScheme", {
        group = vim.api.nvim_create_augroup("othala_theme", { clear = true }),
        callback = function()
            M.apply()
        end,
    })

    M.apply()
end

return M
