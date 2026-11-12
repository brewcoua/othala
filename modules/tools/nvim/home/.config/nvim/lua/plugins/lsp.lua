-- LSP. Servers are system packages, not managed from inside Neovim: a server
-- that is not installed simply never attaches.

return {
    {
        "neovim/nvim-lspconfig",
        event = { "BufReadPre", "BufNewFile" },
        dependencies = { "hrsh7th/cmp-nvim-lsp" },
        config = function()
            local servers = {
                "bashls",
                "clangd",
                "gopls",
                "jsonls",
                "lua_ls",
                "pyright",
                "rust_analyzer",
                "svelte",
                "taplo",
                "ts_ls",
                "yamlls",
            }

            local ok, cmp_lsp = pcall(require, "cmp_nvim_lsp")
            if ok then
                vim.lsp.config("*", { capabilities = cmp_lsp.default_capabilities() })
            end

            vim.lsp.config("lua_ls", {
                settings = {
                    Lua = {
                        runtime = { version = "LuaJIT" },
                        workspace = { checkThirdParty = false },
                        telemetry = { enable = false },
                    },
                },
            })

            vim.lsp.enable(servers)

            vim.diagnostic.config({
                severity_sort = true,
                float = { border = "rounded", source = true },
                virtual_text = { spacing = 2, prefix = "●" },
                signs = {
                    text = {
                        [vim.diagnostic.severity.ERROR] = "✘",
                        [vim.diagnostic.severity.WARN] = "▲",
                        [vim.diagnostic.severity.INFO] = "»",
                        [vim.diagnostic.severity.HINT] = "⚑",
                    },
                },
            })

            vim.api.nvim_create_autocmd("LspAttach", {
                group = vim.api.nvim_create_augroup("othala_lsp", { clear = true }),
                callback = function(args)
                    local function map(keys, fn, desc)
                        vim.keymap.set("n", keys, fn, { buffer = args.buf, desc = desc })
                    end

                    map("gd", vim.lsp.buf.definition, "Go to definition")
                    map("gD", vim.lsp.buf.declaration, "Go to declaration")
                    map("gi", vim.lsp.buf.implementation, "Go to implementation")
                    map("gr", vim.lsp.buf.references, "References")
                    map("K", vim.lsp.buf.hover, "Hover")
                    map("<leader>rn", vim.lsp.buf.rename, "Rename")
                    map("<leader>ca", vim.lsp.buf.code_action, "Code action")
                    map("<leader>cf", function()
                        vim.lsp.buf.format({ async = true })
                    end, "Format buffer")
                end,
            })
        end,
    },
}
