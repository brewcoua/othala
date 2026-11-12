-- Autocommands.

local group = vim.api.nvim_create_augroup("othala", { clear = true })

-- Flash what was just yanked.
vim.api.nvim_create_autocmd("TextYankPost", {
    group = group,
    callback = function()
        vim.hl.on_yank({ timeout = 150 })
    end,
})

-- Reopen a file where it was left.
vim.api.nvim_create_autocmd("BufReadPost", {
    group = group,
    callback = function(args)
        local mark = vim.api.nvim_buf_get_mark(args.buf, '"')
        local lines = vim.api.nvim_buf_line_count(args.buf)
        if mark[1] > 0 and mark[1] <= lines then
            pcall(vim.api.nvim_win_set_cursor, 0, mark)
        end
    end,
})

-- Create missing parent directories when writing a new file.
vim.api.nvim_create_autocmd("BufWritePre", {
    group = group,
    callback = function(args)
        if args.match:match("^%w%w+://") then
            return
        end
        vim.fn.mkdir(vim.fn.fnamemodify(args.match, ":p:h"), "p")
    end,
})

-- Prose settings for the filetypes that are prose.
vim.api.nvim_create_autocmd("FileType", {
    group = group,
    pattern = { "markdown", "gitcommit", "text" },
    callback = function()
        vim.opt_local.wrap = true
        vim.opt_local.spell = true
    end,
})

-- Comment on a Pi plan (`/plan review`): the selected lines become a `>` quote with a
-- `>> ` line under them to type into. Pi sends each comment with the lines it quotes.
vim.api.nvim_create_autocmd("FileType", {
    group = group,
    pattern = "markdown",
    callback = function(args)
        if not vim.api.nvim_buf_get_name(args.buf):find("/.pi/plans/", 1, true) then
            return
        end
        vim.keymap.set("x", "<localleader>c", function()
            local from, to = vim.fn.line("v"), vim.fn.line(".")
            if from > to then
                from, to = to, from
            end
            local lines = vim.api.nvim_buf_get_lines(0, from - 1, to, false)
            for i, line in ipairs(lines) do
                lines[i] = (">" .. " " .. line):gsub("%s+$", "")
            end
            table.insert(lines, ">> ")
            vim.cmd("normal! \27")
            vim.api.nvim_buf_set_lines(0, from - 1, to, false, lines)
            vim.api.nvim_win_set_cursor(0, { to + 1, 3 })
            vim.cmd("startinsert!")
        end, { buffer = args.buf, desc = "Comment on the selected plan lines" })
    end,
})
